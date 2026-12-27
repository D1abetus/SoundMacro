"""SoundMacro's main window (Tkinter)."""

import copy
import json
import os
import queue
import shutil
import sys
import threading
import time
import traceback
import uuid
from collections import deque

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import numpy as np

import updater

from . import __version__, online
from .actions import DEFAULT_STEPS, ActionRunner, describe
from .step_dialog import StepDialog
from .engine import (HOP, MAX_SAVE_LEN, SR, TRIM_DB, AudioService, FeatureStream, Matcher, list_inputs,
                     load_template, read_audio, similarity_track, trim_event, write_wav)
from .style import C, SERIES, FONT, dark_title_bar, setup_style
from .winaudio import (bring_to_front, friendly_error, list_windows, open_source, pid_alive,
                       window_capture_supported)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
GRAPH_FRAMES = 500          # 5 s
UPDATE_CHECK_MS = 5000
ONLINE_CHECK_S = 3600       # how often GitHub is asked for a new version
UPDATE_IDLE_S = 30          # an update waits until the window has not been used for this long
SOUND_DEFAULTS = dict(ext=".wav", enabled=True, threshold=0.75, cooldown=1.0, max_len=0.5)
# A profile is one game or program: its sounds with their macros, and what is listened to.
# device: input to listen to (name None = the system default), window: program to listen to
PROFILE_DEFAULTS = dict(mode="device", device=dict(name=None, loop=True), window=None, sounds=[])
# output: where Play is heard (None = the system default), profile: id of the profile in use
CFG_DEFAULTS = dict(profiles=[], profile=None, output=None, test_mode=False, topmost=False, record_seconds=5)


def new_profile(name, **values):
    return {**copy.deepcopy(PROFILE_DEFAULTS), **values, "id": uuid.uuid4().hex[:8], "name": name}


def label(s):
    """The sound's name with its file extension, as shown to the user."""
    return s["name"] + s["ext"]


def load_cfg(path):
    cfg = copy.deepcopy(CFG_DEFAULTS)
    if os.path.exists(path):
        try:
            cfg = _read_cfg(path)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            # keep the unreadable file so that the user's macros are not overwritten
            os.replace(path, path + ".broken")
    if not cfg["profiles"]:
        cfg["profiles"] = [new_profile("Default")]
    if cfg["profile"] not in [p["id"] for p in cfg["profiles"]]:
        cfg["profile"] = cfg["profiles"][0]["id"]
    return cfg


def _read_cfg(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    old = data.pop("source", None)          # version 0.1.0 had one list for everything
    if old:
        data["mode"] = old["kind"]
        data[old["kind"]] = {k: old[k] for k in ("name", "loop", "exe", "title") if k in old}
    if "profiles" not in data:              # versions before 0.7.0 had no profiles
        shutil.copyfile(path, os.path.join(os.path.dirname(path), "settings-before-profiles.json"))
        data["profiles"] = [new_profile("Default", **{k: data[k] for k in PROFILE_DEFAULTS if k in data})]
    cfg = {**copy.deepcopy(CFG_DEFAULTS), **{k: v for k, v in data.items() if k in CFG_DEFAULTS}}
    cfg["profiles"] = [{**new_profile("Default"), **p,
                        "sounds": [{**SOUND_DEFAULTS, **s} for s in p.get("sounds", [])]}
                       for p in cfg["profiles"]]
    return cfg


class App:
    def __init__(self, root, mouse_mod, keyboard_mod, data_dir=DATA_DIR):
        self.root = root
        self.keyboard_mod = keyboard_mod
        self.runner = ActionRunner(mouse_mod, keyboard_mod, bring_to_front)
        self.data_dir = data_dir
        self.snd_dir = os.path.join(data_dir, "sounds")
        self.cfg_path = os.path.join(data_dir, "settings.json")
        os.makedirs(self.snd_dir, exist_ok=True)
        self.cfg = load_cfg(self.cfg_path)
        self.ui_q = queue.Queue()
        self.audio = AudioService(self.ui_q.put)
        self.cancel = threading.Event()      # stops the current job, whatever it is
        self.busy = threading.Event()        # a macro is running
        self.lock = threading.Lock()
        self.rows = deque(maxlen=GRAPH_FRAMES)
        self.graph_ids = []
        self.hit_frames = deque(maxlen=60)   # (frame, sound id)
        self.show_track = True               # test mode: the recording's own track until Listen
        self.track_key = self.track = None
        self.frame_no = 0
        self.hits = {}
        self.checked = set()                 # ids of the sounds that Apply copies the macro to
        self.state = "idle"                  # idle / listening / stopping / recording / playing / trying
        self.devices = []
        self.windows = []
        self.outputs = []
        self.loading = False
        self.dialog = None
        self.update = None                   # version that waits to be installed
        self.restart_args = None
        self.last_use = time.time()
        self.win_ok, self.win_reason = window_capture_supported()

        setup_style(root)
        self._build()
        self._refresh_sounds(select=self.sounds[0]["id"] if self.sounds else None)
        self._update_controls()
        self.audio.start()
        self.refresh_sources()
        self._start_hotkey()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_job = root.after(40, self._poll)
        for ev in ("<Motion>", "<Button>", "<Key>", "<MouseWheel>"):
            root.bind_all(ev, self._on_use, add="+")
        self.update_job = root.after(UPDATE_CHECK_MS, self._check_update)
        # only the packaged app updates itself, never a copy of the source code
        if os.path.exists(os.path.join(updater.BASE, "SoundMacro.exe")) and sys.platform == "win32":
            threading.Thread(target=self._watch_releases, daemon=True).start()

    @property
    def profile(self):
        return next(p for p in self.cfg["profiles"] if p["id"] == self.cfg["profile"])

    @property
    def sounds(self):
        return self.profile["sounds"]

    # ------------------------------------------------------------ layout
    def _build(self):
        r = self.root
        r.title(f"SoundMacro {__version__}")
        r.configure(bg=C["bg"])
        r.attributes("-topmost", self.cfg["topmost"])
        r.columnconfigure(0, weight=5, uniform="c")
        r.columnconfigure(1, weight=6, uniform="c")
        r.rowconfigure(1, weight=1)

        head = ttk.Frame(r, padding=(16, 12, 16, 4))
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        head.columnconfigure(1, weight=1)
        self.btn_main = tk.Button(head, command=self.toggle, bd=0, padx=20, pady=9, cursor="hand2",
                                  font=(FONT[0], 12, "bold"), fg="white", activeforeground="white",
                                  width=16)
        self.btn_main.grid(row=0, column=0, rowspan=2)
        self.lbl_status = ttk.Label(head, text="", style="Big.TLabel")
        self.lbl_status.grid(row=0, column=1, sticky="w", padx=14)
        self.lbl_sub = ttk.Label(head, style="Hint.TLabel",
                                 text="F8 starts and stops, also from inside a game")
        self.lbl_sub.grid(row=1, column=1, sticky="w", padx=14)
        box = ttk.Frame(head)
        box.grid(row=0, column=2, rowspan=2, padx=(0, 16))
        ttk.Label(box, text="Profile", style="Hint.TLabel").pack(anchor="w")
        self.btn_prof = ttk.Menubutton(box, width=20)
        self.btn_prof.pack(pady=(2, 0))
        self.menu_prof = tk.Menu(self.btn_prof, tearoff=False, bg=C["field"], fg=C["text"], bd=0,
                                 activebackground=C["accent"], activeforeground="white",
                                 disabledforeground=C["dim"], selectcolor=C["text"])
        self.btn_prof.configure(menu=self.menu_prof)
        self.v_prof = tk.StringVar()
        self._show_profiles()
        self.btn_update = ttk.Button(head, style="Accent.TButton", command=self.install_update)
        self.btn_update.grid(row=0, column=3, rowspan=2, padx=(0, 16))
        self.btn_update.grid_remove()
        self.v_test = tk.BooleanVar(value=self.cfg["test_mode"])
        ttk.Checkbutton(head, text="Test mode: detect, but don't run macros", variable=self.v_test,
                        command=self._on_flags).grid(row=0, column=4, sticky="w")
        self.v_top = tk.BooleanVar(value=self.cfg["topmost"])
        ttk.Checkbutton(head, text="Keep this window on top", variable=self.v_top,
                        command=self._on_flags).grid(row=1, column=4, sticky="w")

        left = ttk.Frame(r, padding=(16, 6, 8, 16))
        left.grid(row=1, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        right = ttk.Frame(r, padding=(8, 6, 16, 16))
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=3)
        right.rowconfigure(1, weight=2)
        self._build_source(self._card(left, 0, "Audio source"))
        self._build_sounds(self._card(left, 1, "Sounds"))
        self._build_macro(self._card(right, 0, "Macro for the selected sound"))
        self._build_monitor(self._card(right, 1, "Monitor"))

    def _card(self, parent, row, title):
        f = ttk.Frame(parent, style="Card.TFrame", padding=12)
        f.grid(row=row, column=0, sticky="nsew", pady=(0 if row == 0 else 12, 0))
        f.columnconfigure(0, weight=1)
        ttk.Label(f, text=title, style="Title.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        return f

    def _build_source(self, f):
        g = ttk.Frame(f, style="Card.TFrame")
        g.grid(row=1, column=0, sticky="ew")
        g.columnconfigure(1, weight=1)
        self.v_mode = tk.StringVar(value=self.profile["mode"] if self.win_ok else "device")
        self.rb_mode = {}
        for i, (mode, text) in enumerate((("device", "Whole device"), ("window", "One window only"))):
            rb = ttk.Radiobutton(g, text=text, value=mode, variable=self.v_mode,
                                 style="Card.TRadiobutton", command=self._on_mode)
            rb.grid(row=i, column=0, sticky="w", pady=(0, 6))
            self.rb_mode[mode] = rb
        ttk.Label(g, text="Play recordings on", style="Card.TLabel").grid(row=2, column=0, sticky="w")
        self.cb_dev, self.cb_win, self.cb_out = (ttk.Combobox(g, state="readonly") for _ in range(3))
        for i, (cb, cmd) in enumerate(((self.cb_dev, self._on_device), (self.cb_win, self._on_window),
                                       (self.cb_out, self._on_output))):
            cb.grid(row=i, column=1, sticky="ew", padx=(10, 0), pady=(0, 6 if i < 2 else 0))
            cb.bind("<<ComboboxSelected>>", cmd)
        self.cb_win.configure(postcommand=self._list_windows)
        self.btn_refresh = ttk.Button(g, text="Refresh", command=self.refresh_sources)
        self.btn_refresh.grid(row=0, column=2, padx=(8, 0), pady=(0, 6))
        self.lbl_src = ttk.Label(f, style="CardHint.TLabel", wraplength=430)
        self.lbl_src.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self._show_mode()

    def _build_sounds(self, f):
        f.rowconfigure(1, weight=1)
        self.tv_snd = ttk.Treeview(f, columns=("pick", "name", "on", "thr", "hits"), show="headings",
                                   height=6, selectmode="browse")
        for col, text, w, stretch in (("pick", "☐", 36, False), ("name", "Name", 150, True),
                                      ("on", "Active", 56, False),
                                      ("thr", "Threshold", 80, False), ("hits", "Hits", 66, False)):
            self.tv_snd.heading(col, text=text, anchor="w" if col == "name" else "center")
            self.tv_snd.column(col, width=w, stretch=stretch, anchor="w" if col == "name" else "center")
        self.tv_snd.heading("pick", command=self._check_all)
        self.tv_snd.grid(row=1, column=0, sticky="nsew")
        self.tv_snd.bind("<<TreeviewSelect>>", self._on_select)
        self.tv_snd.bind("<Button-1>", self._on_snd_click)
        bar = ttk.Frame(f, style="Card.TFrame")
        bar.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        for i in range(3):
            bar.columnconfigure(i, weight=1, uniform="b")
        self.btn_rec = ttk.Button(bar, text="● Record", style="Accent.TButton", command=self.on_record)
        self.btn_add = ttk.Button(bar, text="Add file", command=self.on_add)
        self.btn_play = ttk.Button(bar, text="▶ Play", command=self.on_play)
        self.btn_ren = ttk.Button(bar, text="Rename", command=self.on_rename)
        self.btn_del = ttk.Button(bar, text="Delete", command=self.on_remove)
        self.btn_dir = ttk.Button(bar, text="Open folder", command=self.on_open_dir)
        for i, b in enumerate((self.btn_rec, self.btn_add, self.btn_play,
                               self.btn_ren, self.btn_del, self.btn_dir)):
            b.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0 if i % 3 == 0 else 6, 0),
                   pady=(0 if i < 3 else 6, 0))
        line = ttk.Frame(f, style="Card.TFrame")
        line.grid(row=3, column=0, sticky="w", pady=(8, 0))
        ttk.Label(line, text="Recording length", style="Card.TLabel").pack(side="left")
        self.v_rec = tk.StringVar(value=str(self.cfg["record_seconds"]))
        ttk.Spinbox(line, from_=1, to=20, width=4, textvariable=self.v_rec).pack(side="left", padx=6)
        ttk.Label(line, text="s", style="Card.TLabel").pack(side="left")
        self.lbl_rec = ttk.Label(f, style="CardHint.TLabel", wraplength=430,
                                 text="Press Record and play the sound once when the countdown ends. "
                                      "Silence is trimmed off.")
        self.lbl_rec.grid(row=4, column=0, sticky="w", pady=(6, 0))

    def _build_macro(self, f):
        f.rowconfigure(2, weight=1)
        g = ttk.Frame(f, style="Card.TFrame")
        g.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        g.columnconfigure(1, weight=1)
        ttk.Label(g, text="Threshold", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.v_thr = tk.DoubleVar(value=0.75)
        self.sc_thr = ttk.Scale(g, from_=0.4, to=0.99, variable=self.v_thr, command=self._on_threshold)
        self.sc_thr.grid(row=0, column=1, sticky="ew", padx=10)
        self.lbl_thr = ttk.Label(g, text="0.75", style="Card.TLabel", width=5)
        self.lbl_thr.grid(row=0, column=2)
        line = ttk.Frame(g, style="Card.TFrame")
        line.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.v_cool, self.v_len = tk.StringVar(), tk.StringVar()
        self.spins = []
        for text, var, lo, hi, inc in (("Cooldown", self.v_cool, 0, 600, 0.5),
                                       ("Match length", self.v_len, 0.1, 3, 0.1)):
            ttk.Label(line, text=text, style="Card.TLabel").pack(side="left")
            sp = ttk.Spinbox(line, from_=lo, to=hi, increment=inc, width=5, textvariable=var)
            sp.pack(side="left", padx=6)
            ttk.Label(line, text="s", style="Card.TLabel").pack(side="left", padx=(0, 18))
            var.trace_add("write", self._on_numbers)
            self.spins.append(sp)
        self.tv_act = ttk.Treeview(f, columns=("n", "what"), show="headings", height=5,
                                   selectmode="browse")
        self.tv_act.heading("n", text="#")
        self.tv_act.heading("what", text="When the sound is heard, do this in order", anchor="w")
        self.tv_act.column("n", width=36, stretch=False, anchor="center")
        self.tv_act.column("what", width=320, anchor="w")
        self.tv_act.grid(row=2, column=0, sticky="nsew")
        self.tv_act.bind("<Double-1>", lambda e: self.on_edit_step())
        self.tv_act.bind("<<TreeviewSelect>>", lambda e: self._update_controls())
        bar = ttk.Frame(f, style="Card.TFrame")
        bar.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        for i in range(6):
            bar.columnconfigure(i, weight=1)
        self.btn_sadd = ttk.Button(bar, text="+ Add", command=self.on_add_step)
        self.btn_sedit = ttk.Button(bar, text="Edit", command=self.on_edit_step)
        self.btn_sdel = ttk.Button(bar, text="Delete", command=self.on_del_step)
        self.btn_sup = ttk.Button(bar, text="▲", width=3, command=lambda: self.on_move_step(-1))
        self.btn_sdown = ttk.Button(bar, text="▼", width=3, command=lambda: self.on_move_step(1))
        self.btn_try = ttk.Button(bar, text="▶ Try it", command=self.on_try)
        for i, b in enumerate((self.btn_sadd, self.btn_sedit, self.btn_sdel, self.btn_sup,
                               self.btn_sdown, self.btn_try)):
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
        self.btn_apply = ttk.Button(bar, command=self.on_apply)
        self.btn_apply.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(6, 0))

    def _build_monitor(self, f):
        f.rowconfigure(1, weight=1)
        f.rowconfigure(2, weight=1)
        self.graph = tk.Canvas(f, height=130, bg=C["graph"], highlightthickness=0)
        self.graph.grid(row=1, column=0, sticky="nsew")
        for w, events in ((self.graph, ("<Button-1>", "<B1-Motion>")), (self.sc_thr, ())):
            for ev in events:
                w.bind(ev, self._on_graph_drag)
            w.bind("<ButtonRelease-1>", lambda e: self.save(), add="+")
        self.log = tk.Text(f, height=6, bg=C["graph"], fg=C["text"], bd=0, padx=8, pady=6,
                           font=(FONT[0], 9), state="disabled", wrap="word", highlightthickness=0)
        self.log.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        for tag in ("ok", "warn", "dim"):
            self.log.tag_configure(tag, foreground=C[tag])

    # ------------------------------------------------------------ helpers
    def current(self):
        sel = self.tv_snd.selection()
        return next((s for s in self.sounds if sel and s["id"] == sel[0]), None)

    def sound(self, sid):
        return next((s for s in self.sounds if s["id"] == sid), None)

    def path(self, s):
        return os.path.join(self.snd_dir, s["file"])

    def save(self):
        self.cfg["test_mode"], self.cfg["topmost"] = self.v_test.get(), self.v_top.get()
        try:
            self.cfg["record_seconds"] = min(20.0, max(1.0, float(self.v_rec.get().replace(",", "."))))
        except ValueError:
            pass
        tmp = self.cfg_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.cfg_path)

    def write_log(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S  "), "dim")
        self.log.insert("end", text + "\n", tag or ())
        if int(self.log.index("end-1c").split(".")[0]) > 400:
            self.log.delete("1.0", "100.0")
        self.log.configure(state="disabled")
        self.log.see("end")

    def set_state(self, state):
        self.state = state
        self._update_controls()

    def _update_controls(self):
        idle, listening = self.state == "idle", self.state == "listening"
        s = self.current()

        def en(w, ok):
            w.state(["!disabled" if ok else "disabled"])
        for w in (self.btn_add, self.btn_refresh, self.btn_prof):
            en(w, idle)
        mode = self.v_mode.get()
        for cb, ok in ((self.cb_dev, mode == "device"), (self.cb_win, mode == "window"),
                       (self.cb_out, True)):
            cb.configure(state="readonly" if idle and ok else "disabled")
        en(self.rb_mode["device"], idle)
        en(self.rb_mode["window"], idle and self.win_ok)
        for w in (self.btn_play, self.btn_del):
            en(w, idle and s)
        en(self.btn_ren, s)
        en(self.btn_rec, idle or self.state == "recording")
        self.btn_rec.configure(text="■ Cancel" if self.state == "recording" else "● Record")
        en(self.btn_try, s and (idle or self.state == "trying"))
        self.btn_try.configure(text="■ Cancel" if self.state == "trying" else "▶ Try it")
        en(self.sc_thr, s)
        en(self.spins[0], s)
        en(self.spins[1], s and idle)
        edit = bool(s) and (idle or listening)
        step = edit and bool(self.tv_act.selection())
        en(self.btn_sadd, edit)
        for w in (self.btn_sedit, self.btn_sdel, self.btn_sup, self.btn_sdown):
            en(w, step)
        n = len(self._targets())
        en(self.btn_apply, edit and n)
        self.btn_apply.configure(text=f"Apply this macro to {n} checked sound{'s' if n > 1 else ''}" if n
                                 else "Apply this macro to checked sounds")
        stop = self.state in ("listening", "stopping")
        color = C["stop"] if stop else C["start"]
        self.btn_main.configure(text="■ Stop (F8)" if stop else "▶ Listen (F8)", bg=color,
                                activebackground=color,
                                state="normal" if idle or listening else "disabled")
        if idle:
            self.lbl_status.configure(text="Ready" if self.sounds else "Start by recording a sound")

    def _on_flags(self):
        self.root.attributes("-topmost", self.v_top.get())
        self.show_track = True
        self.save()

    # ------------------------------------------------------------ profiles
    def _show_profiles(self):
        name = self.profile["name"]
        self.btn_prof.configure(text=name if len(name) <= 20 else name[:19] + "…")
        self.v_prof.set(self.profile["id"])
        m = self.menu_prof
        m.delete(0, "end")
        for p in self.cfg["profiles"]:
            m.add_radiobutton(label=p["name"], value=p["id"], variable=self.v_prof,
                              command=lambda pid=p["id"]: self.use_profile(pid))
        m.add_separator()
        m.add_command(label="New profile…", command=self.on_new_profile)
        m.add_command(label="Duplicate…", command=self.on_copy_profile)
        m.add_command(label="Rename…", command=self.on_rename_profile)
        m.add_command(label="Delete", command=self.on_del_profile,
                      state="normal" if len(self.cfg["profiles"]) > 1 else "disabled")

    def use_profile(self, pid):
        """Shows another profile: its sounds, macros and audio source."""
        self.cfg["profile"] = pid
        self.hits.clear()
        self.checked.clear()
        with self.lock:
            self.rows.clear()
            self.hit_frames.clear()
            self.graph_ids = []
        self.track_key = self.track = None
        self.v_mode.set(self.profile["mode"] if self.win_ok else "device")
        self._show_profiles()
        self._show_mode()
        self._show_device()
        self._list_windows()
        self._refresh_sounds(select=self.sounds[0]["id"] if self.sounds else None)
        self.save()
        self.write_log(f"Profile: {self.profile['name']}")

    def _ask_profile_name(self, title, initial=""):
        """A name that no other profile has, or None."""
        name = simpledialog.askstring(title, "Name, for example a game or an app:", initialvalue=initial,
                                      parent=self.root)
        name = (name or "").strip()
        if name and name.lower() != initial.lower() and name.lower() in [
                p["name"].lower() for p in self.cfg["profiles"]]:
            messagebox.showinfo(title, f"There is already a profile called {name}.")
            return None
        return name or None

    def _add_profile(self, p):
        self.cfg["profiles"].append(p)
        self.use_profile(p["id"])

    def on_new_profile(self):
        name = self._ask_profile_name("New profile")
        if name:
            self._add_profile(new_profile(name, device=dict(self.profile["device"])))

    def on_copy_profile(self):
        src = self.profile
        name = self._ask_profile_name("Duplicate profile")
        if not name:
            return
        p = new_profile(name, **{k: copy.deepcopy(src[k]) for k in PROFILE_DEFAULTS})
        try:
            for s in p["sounds"]:           # own files, so that deleting a sound leaves the other profile alone
                old = self.path(s)
                s.update(id=uuid.uuid4().hex[:8], file=self._new_file())
                if os.path.exists(old):
                    shutil.copyfile(old, self.path(s))
        except OSError as e:
            messagebox.showerror("The profile could not be duplicated", str(e))
            return
        self._add_profile(p)

    def on_rename_profile(self):
        name = self._ask_profile_name("Rename profile", self.profile["name"])
        if name:
            self.profile["name"] = name
            self._show_profiles()
            self.save()

    def on_del_profile(self):
        p, n = self.profile, len(self.sounds)
        what = f" and its {n} sound{'s' if n > 1 else ''} with their macros" if n else ""
        if len(self.cfg["profiles"]) < 2 or not messagebox.askyesno(
                "Delete profile", f"Delete the profile {p['name']}{what}?"):
            return
        i = self.cfg["profiles"].index(p)
        self.cfg["profiles"].remove(p)
        self.use_profile(self.cfg["profiles"][max(0, i - 1)]["id"])
        for s in p["sounds"]:
            if os.path.exists(self.path(s)):
                os.remove(self.path(s))

    # ------------------------------------------------------------ source
    def refresh_sources(self):
        self._list_windows()

        def task(sc):
            self.ui_q.put(("devices", list_inputs(sc), [s.name for s in sc.all_speakers()]))
        self.audio.submit(task)

    def _set_devices(self, inputs, outputs):
        self.devices, self.outputs = inputs, [None] + outputs
        self.cb_dev.configure(values=[
            f"{'Computer sound' if d['loop'] else 'Microphone / line in'}: {d['name']}" for d in inputs])
        self._show_device()
        self.cb_out.configure(values=["System default"] + outputs)
        out = self.cfg["output"]
        if out not in self.outputs:
            self.write_log(f"{out} was not found, so recordings play on the system default.", "warn")
            out = None
        self._show(self.cb_out, self.outputs.index(out))

    def _show_device(self):
        want = self.profile["device"]
        # no saved name = first start: the default output comes first in the list
        i = next((i for i, d in enumerate(self.devices) if d["loop"] == want["loop"]
                  and want["name"] in (None, d["name"])), None)
        self._show(self.cb_dev, i)
        if i is None and self.v_mode.get() == "device":
            self.write_log("The chosen input was not found. Pick another one.", "warn")

    @staticmethod
    def _show(cb, i):
        if i is None:
            cb.set("")
        else:
            cb.current(i)

    def _list_windows(self):
        """Reads the open windows and finds the chosen one again. It is recognised by its program,
        because titles and process numbers change."""
        if not self.win_ok:
            return
        try:
            self.windows = list_windows()
        except Exception as e:  # noqa: BLE001
            self.write_log(f"Windows could not be listed: {e}", "warn")
            return
        self.cb_win.configure(values=[f"{w['title']} ({w['exe']})" for w in self.windows])
        want = self.profile["window"] or {}
        same = [i for i, w in enumerate(self.windows) if w["exe"] == want.get("exe")]
        exact = [i for i in same if self.windows[i]["title"] == want.get("title")]
        self._show(self.cb_win, (exact or same or [None])[0])

    def _show_mode(self):
        if not self.win_ok:
            text = f"Listening to one window is off: {self.win_reason}."
        elif self.v_mode.get() == "window":
            text = "Only this program is heard, so music and Discord can't trigger a macro."
        else:
            text = "Everything that plays on this device, or comes into this microphone, is heard."
        self.lbl_src.configure(text=text)

    def _on_mode(self):
        self.profile["mode"] = self.v_mode.get()
        self._show_mode()
        if self.profile["mode"] == "window":
            self._list_windows()
        self._update_controls()
        self.save()

    def _on_device(self, _e=None):
        d = self.devices[self.cb_dev.current()]
        self.profile["device"] = dict(name=d["name"], loop=d["loop"])
        self.cb_dev.selection_clear()
        self.save()

    def _on_window(self, _e=None):
        w = self.windows[self.cb_win.current()]
        self.profile["window"] = dict(exe=w["exe"], title=w["title"])
        self.cb_win.selection_clear()
        self.save()

    def _on_output(self, _e=None):
        self.cfg["output"] = self.outputs[self.cb_out.current()]
        self.cb_out.selection_clear()
        self.save()

    def _source(self):
        if self.v_mode.get() == "window":
            self._list_windows()            # the program may have been restarted
            i = self.cb_win.current()
            if i >= 0:
                return dict(self.windows[i], kind="window")
            exe = (self.profile["window"] or {}).get("exe")
            messagebox.showinfo("No window", f"{exe} is not open. Open it or pick another window."
                                if exe else "First pick the window to listen to.")
            return None
        i = self.cb_dev.current()
        if i < 0:
            messagebox.showinfo("No input", "First pick the device to listen to.")
            return None
        return dict(self.devices[i], kind="device")

    # ------------------------------------------------------------ sounds
    def _refresh_sounds(self, select=None):
        select = select or (self.tv_snd.selection() or (None,))[0]
        self.tv_snd.delete(*self.tv_snd.get_children())
        for s in self.sounds:
            self.tv_snd.insert("", "end", iid=s["id"], values=self._snd_values(s))
        if select and self.tv_snd.exists(select):
            self.tv_snd.selection_set(select)
        self._on_select()
        self._show_checks()

    def _snd_values(self, s):
        return ("☑" if s["id"] in self.checked else "☐", label(s), "Yes" if s["enabled"] else "No", f"{s['threshold']:.2f}",
                self.hits.get(s["id"], 0))

    def _on_select(self, _e=None):
        s = self.current()
        self.loading = True
        if s:
            self.v_thr.set(s["threshold"])
            self.lbl_thr.configure(text=f"{s['threshold']:.2f}")
            self.v_cool.set(f"{s['cooldown']:g}")
            self.v_len.set(f"{s['max_len']:g}")
        self.loading = False
        if self.state != "listening":
            self.show_track = True
        self._refresh_steps()

    def _on_snd_click(self, e):
        s = self.sound(self.tv_snd.identify_row(e.y))
        col = self.tv_snd.column(self.tv_snd.identify_column(e.x), "id") if s else None
        if col == "pick":
            self.checked ^= {s["id"]}
            self._show_checks()
        elif col == "on" and self.state in ("idle", "listening"):
            s["enabled"] = not s["enabled"]
            self.tv_snd.item(s["id"], values=self._snd_values(s))
            self.save()
        else:
            return None
        return "break"              # the selected sound, whose macro is shown, stays selected

    def _check_all(self):
        every = {s["id"] for s in self.sounds}
        self.checked = set() if self.checked == every else every
        self._show_checks()

    def _show_checks(self):
        for s in self.sounds:
            self.tv_snd.item(s["id"], values=self._snd_values(s))
        full = self.sounds and len(self.checked) == len(self.sounds)
        self.tv_snd.heading("pick", text="☑" if full else "☐")
        self._update_controls()

    def _targets(self):
        """The checked sounds, without the one whose macro is being copied."""
        cur = self.current()
        return [s for s in self.sounds if s["id"] in self.checked and s is not cur]

    def on_apply(self):
        cur, targets = self.current(), self._targets()
        names = "\n".join(label(s) for s in targets[:10]) + ("\n…" if len(targets) > 10 else "")
        if not messagebox.askyesno(
                "Apply macro", f"Replace the macro of these sounds with the macro of {label(cur)}?\n\n{names}"):
            return
        for s in targets:
            s["steps"] = copy.deepcopy(cur["steps"])
        self.save()
        self.write_log(f"The macro of {label(cur)} was copied to {len(targets)} "
                       f"sound{'s' if len(targets) > 1 else ''}.", "ok")

    def _on_threshold(self, _v=None):
        s = self.current()
        if s and not self.loading:
            s["threshold"] = round(self.v_thr.get(), 2)
            self.lbl_thr.configure(text=f"{s['threshold']:.2f}")
            self.tv_snd.item(s["id"], values=self._snd_values(s))

    def _on_numbers(self, *_):
        s = self.current()
        if not s or self.loading:
            return
        for var, key, lo, hi in ((self.v_cool, "cooldown", 0, 600), (self.v_len, "max_len", 0.1, 3)):
            try:
                v = float(var.get().replace(",", "."))
            except ValueError:
                continue
            if lo <= v <= hi:
                s[key] = v

    def _new_file(self):
        return uuid.uuid4().hex[:8] + ".wav"

    def _add_sound(self, file, name, ext=".wav"):
        s = dict(SOUND_DEFAULTS, id=uuid.uuid4().hex[:8], file=file, name=name, ext=ext,
                 steps=copy.deepcopy(DEFAULT_STEPS))
        self.sounds.append(s)
        self.save()
        self._refresh_sounds(select=s["id"])
        self._update_controls()
        return s

    def on_add(self):
        for p in filedialog.askopenfilenames(
                title="Choose a sound file",
                filetypes=[("Sounds", "*.wav *.mp3 *.ogg *.flac"), ("All files", "*.*")]):
            file = self._new_file()
            out = os.path.join(self.snd_dir, file)
            try:
                write_wav(out, trim_event(read_audio(p), TRIM_DB, MAX_SAVE_LEN))
                load_template(out, SOUND_DEFAULTS["max_len"])      # refuses silent files
            except Exception as e:  # noqa: BLE001
                if os.path.exists(out):
                    os.remove(out)
                messagebox.showerror("The file could not be added", f"{os.path.basename(p)}: {e}")
                continue
            self._add_sound(file, *os.path.splitext(os.path.basename(p)))

    def on_rename(self):
        s = self.current()
        if not s:
            return
        name = simpledialog.askstring("Rename sound", "Name:", initialvalue=s["name"],
                                      parent=self.root)
        name = (name or "").strip()
        if name.lower().endswith(s["ext"].lower()):
            name = name[:-len(s["ext"])].strip() if s["ext"] else name
        if name:
            s["name"] = name
            self.tv_snd.item(s["id"], values=self._snd_values(s))
            self.save()

    def on_remove(self):
        s = self.current()
        if not s or not messagebox.askyesno("Delete sound", f"Delete {label(s)} and its macro?"):
            return
        self.sounds.remove(s)
        self.checked.discard(s["id"])
        self.save()
        if os.path.exists(self.path(s)):
            os.remove(self.path(s))
        self._refresh_sounds(select=self.sounds[0]["id"] if self.sounds else None)

    def on_open_dir(self):
        if sys.platform == "win32":
            os.startfile(self.snd_dir)

    def on_play(self):
        s = self.current()
        path, out = self.path(s), self.cfg["output"]
        self.set_state("playing")

        def task(sc):
            try:
                speaker = next((d for d in sc.all_speakers() if d.name == out), None)
                (speaker or sc.default_speaker()).play(read_audio(path), samplerate=SR)
            finally:
                self.ui_q.put(("idle",))
        self.audio.submit(task)

    def on_record(self):
        if self.state == "recording":
            self.cancel.set()
            return
        src = self._source()
        if not src:
            return
        self.save()
        seconds, file = self.cfg["record_seconds"], self._new_file()
        self.cancel = cancel = threading.Event()
        self.set_state("recording")
        self.audio.submit(lambda sc: self._record_task(sc, src, seconds, file, cancel))

    def _record_task(self, sc, src, seconds, file, cancel):
        post = self.ui_q.put
        try:
            for i in (3, 2, 1):
                post(("rec", f"Recording starts in {i}"))
                if cancel.wait(1.0):
                    return post(("rec_done", None, "Recording cancelled."))
            rec_cm, _, _ = open_source(sc, src)
            total, got, chunks = int(seconds * SR), 0, []
            with rec_cm as rec:
                while got < total and not cancel.is_set():
                    d = rec.record(numframes=min(4800, total - got))
                    chunks.append(d.mean(axis=1))
                    got += len(d)
                    post(("rec", f"Play the sound now! {max(0, total - got) / SR:.1f} s left"))
            if cancel.is_set():
                return post(("rec_done", None, "Recording cancelled."))
            x = np.concatenate(chunks).astype(np.float32)
            if np.max(np.abs(x)) < 10 ** (-50 / 20):
                return post(("rec_done", None, "No sound was heard. Check the source and play the sound "
                                               "after the countdown."))
            seg = trim_event(x, TRIM_DB, MAX_SAVE_LEN)
            write_wav(os.path.join(self.snd_dir, file), seg)
            post(("rec_done", file, f"Saved ({len(seg) / SR:.2f} s). Press Play to check it."))
        except Exception as e:  # noqa: BLE001
            post(("rec_done", None, "Recording failed: " + friendly_error(e, src)))

    # ------------------------------------------------------------ macro
    def _refresh_steps(self, select=None):
        self.tv_act.delete(*self.tv_act.get_children())
        s = self.current()
        for i, st in enumerate(s["steps"] if s else []):
            self.tv_act.insert("", "end", iid=str(i), values=(i + 1, describe(st)))
        if select is not None and self.tv_act.exists(str(select)):
            self.tv_act.selection_set(str(select))
        self._update_controls()

    def _step_index(self):
        sel = self.tv_act.selection()
        return int(sel[0]) if sel else None

    def _set_steps(self, s, steps, select=None):
        s["steps"] = steps          # always a new list: a running macro keeps the old one
        self.save()
        self._refresh_steps(select)

    def _ask_step(self, step):
        self.dialog = StepDialog(self.root, self.runner.mouse, step)
        try:
            return self.dialog.show()
        finally:
            self.dialog = None

    def on_add_step(self):
        s, i = self.current(), self._step_index()
        st = self._ask_step(None)
        if st:
            at = len(s["steps"]) if i is None else i + 1
            self._set_steps(s, s["steps"][:at] + [st] + s["steps"][at:], at)

    def on_edit_step(self):
        s, i = self.current(), self._step_index()
        if s is None or i is None or self.state not in ("idle", "listening"):
            return
        st = self._ask_step(s["steps"][i])
        if st:
            self._set_steps(s, s["steps"][:i] + [st] + s["steps"][i + 1:], i)

    def on_del_step(self):
        s, i = self.current(), self._step_index()
        steps = s["steps"][:i] + s["steps"][i + 1:]
        self._set_steps(s, steps, min(i, len(steps) - 1))

    def on_move_step(self, d):
        s, i = self.current(), self._step_index()
        j = i + d
        if 0 <= j < len(s["steps"]):
            steps = list(s["steps"])
            steps[i], steps[j] = steps[j], steps[i]
            self._set_steps(s, steps, j)

    def on_try(self):
        if self.state == "trying":
            self.cancel.set()
            return
        steps = self.current()["steps"]
        self.cancel = cancel = threading.Event()
        self.set_state("trying")

        def run():
            for i in (3, 2, 1):
                self.ui_q.put(("status", f"Macro starts in {i}. Switch to the game."))
                if cancel.wait(1.0):
                    break
            self._run_steps(steps, cancel)
            self.ui_q.put(("idle",))
        threading.Thread(target=run, daemon=True).start()

    def _run_steps(self, steps, cancel):
        try:
            ok = self.runner.run(steps, cancel)
            self.ui_q.put(("log", "Macro done." if ok else "Macro cancelled.", "dim"))
        except Exception as e:  # noqa: BLE001
            self.ui_q.put(("log", f"Macro failed: {e}", "warn"))

    # ------------------------------------------------------------ listening
    def toggle(self):
        if self.dialog:
            return
        if self.state in ("trying", "recording"):
            self.cancel.set()
        elif self.state == "listening":
            self.stop()
        elif self.state == "idle":
            self.start()

    def start(self):
        if not self.sounds:
            messagebox.showinfo("No sounds", "Record or add a sound first.")
            return
        src = self._source()
        if not src:
            return
        self.save()
        self.hits.clear()
        self._refresh_sounds()
        with self.lock:
            self.rows.clear()
            self.hit_frames.clear()
            self.frame_no = 0
            self.graph_ids = []
        sounds = [(s["id"], label(s), self.path(s), s["max_len"]) for s in self.sounds]
        self.cancel = cancel = threading.Event()
        self.show_track = False             # keep the last live curve on screen after Stop
        self.set_state("listening")
        self.lbl_status.configure(text="Starting…")
        self.audio.submit(lambda sc: self._listen_task(sc, src, sounds, cancel))

    def stop(self):
        self.cancel.set()           # also stops a running macro and releases held keys
        self.set_state("stopping")

    def _limits(self, sid):
        s = self.sound(sid)
        return (s["threshold"], s["cooldown"]) if s["enabled"] else (9.0, 0.0)

    def _listen_task(self, sc, src, sounds, cancel):
        post = self.ui_q.put
        try:
            tpls = []
            for sid, name, path, max_len in sounds:
                try:
                    tpls.append(dict(load_template(path, max_len), id=sid))
                except Exception as e:  # noqa: BLE001
                    post(("log", f"{name} was skipped: {e}", "warn"))
            if not tpls:
                raise RuntimeError("None of the sounds could be loaded.")
            with self.lock:
                self.graph_ids = [t["id"] for t in tpls]
            matcher, feats = Matcher(tpls, self._limits), FeatureStream()
            rec_cm, source, fell_back = open_source(sc, src)
            next_check = time.time() + 2.0
            with rec_cm as rec:
                post(("listening", source, fell_back))
                while not cancel.is_set():
                    if src["kind"] == "window" and time.time() > next_check:
                        next_check = time.time() + 2.0
                        if not pid_alive(src["pid"]):
                            post(("log", f"{src['title']} was closed, so listening ended.", "warn"))
                            break
                    x = rec.record(numframes=SR // 50).mean(axis=1)
                    rows, hits = matcher.push(feats.push(x))
                    with self.lock:
                        self.rows.extend(rows)
                        self.frame_no = matcher.frame_no
                        self.hit_frames.extend((h[0], h[2]) for h in hits)
                    for _, score, sid in hits:
                        self._on_hit(sid, score, cancel)
        except Exception as e:  # noqa: BLE001
            post(("error", friendly_error(e, src)))
        finally:
            cancel.set()
            post(("stopped",))

    def _on_hit(self, sid, score, cancel):
        s = self.sound(sid)
        steps, test = s["steps"], self.cfg["test_mode"]
        if test:
            note = "test mode, macro not run"
        elif not steps:
            note = "the macro is empty"
        elif self.busy.is_set():
            note = "skipped, the previous macro is still running"
        else:
            note = "running macro"
            self.busy.set()

            def run():
                try:
                    self._run_steps(steps, cancel)
                finally:
                    self.busy.clear()
            threading.Thread(target=run, daemon=True).start()
        self.ui_q.put(("hit", sid, f"{label(s)} ({score:.2f}): {note}"))

    def _start_hotkey(self):
        kb = self.keyboard_mod

        down = threading.Event()        # a held key repeats its press event

        def on_press(key):
            if key == kb.Key.f8 and not down.is_set():
                down.set()
                self.ui_q.put(("toggle",))

        def on_release(key):
            if key == kb.Key.f8:
                down.clear()
        try:
            self.listener = kb.Listener(on_press=on_press, on_release=on_release)
            self.listener.daemon = True
            self.listener.start()
        except Exception:  # noqa: BLE001
            self.listener = None
            self.root.bind("<F8>", lambda e: self.toggle())
            self.lbl_sub.configure(text="F8 only works in this window")

    # ------------------------------------------------------------ messages from worker threads
    def _poll(self):
        self.poll_job = self.root.after(40, self._poll)
        while True:
            try:
                msg = self.ui_q.get_nowait()
            except queue.Empty:
                break
            self._handle(*msg)
        self._draw_graph()

    def _handle(self, kind, *a):
        if kind == "devices":
            self._set_devices(*a)
        elif kind == "track":
            if a[0] == self.track_key:
                self.track = a[1]
        elif kind == "toggle":
            self.toggle()
        elif kind == "status":
            self.lbl_status.configure(text=a[0])
        elif kind == "idle":
            self.set_state("idle")
        elif kind == "log":
            self.write_log(*a)
        elif kind == "rec":
            self.lbl_rec.configure(text=a[0], style="CardStrong.TLabel")
        elif kind == "rec_done":
            self.lbl_rec.configure(text=a[1], style="CardHint.TLabel")
            self.set_state("idle")
            if a[0]:
                names = {s["name"] for s in self.sounds}
                n = 1
                while f"Sound {n}" in names:
                    n += 1
                self._add_sound(a[0], f"Sound {n}")
        elif kind == "listening":
            if self.state == "listening":
                self.lbl_status.configure(text="Listening")
            self.write_log(f"Listening to: {a[0]}")
            if a[1]:
                self.write_log("The chosen device was not found, so the default device is used.", "warn")
        elif kind == "hit":
            self.hits[a[0]] = self.hits.get(a[0], 0) + 1
            self.tv_snd.item(a[0], values=self._snd_values(self.sound(a[0])))
            self.write_log(a[1], "ok")
        elif kind == "stopped":
            self.set_state("idle")
            self.write_log("Listening stopped.", "dim")
        elif kind in ("error", "fatal"):
            self.write_log(a[0], "warn")
            messagebox.showerror("Error", a[0])

    def _wanted_track(self, s):
        """The recording's own track for the monitor, or None while it is being calculated."""
        key = (s["id"], s["max_len"], tuple(o["id"] for o in self.sounds))
        if key != self.track_key:
            self.track_key, self.track = key, None
            others = [(label(o), self.path(o)) for o in self.sounds if o is not s]
            args = key, self.path(s), s["max_len"], others
            threading.Thread(target=self._track_job, args=args, daemon=True).start()
        return self.track

    def _track_job(self, key, path, max_len, others):
        try:
            tpl, x = load_template(path, max_len), read_audio(path)
            scores, lead = similarity_track(tpl, x)
            n = len(x) // HOP
            wave = np.abs(x[:n * HOP]).reshape(n, HOP).max(axis=1)
            closest = None
            for name, other in others:
                if key != self.track_key:       # another sound was selected meanwhile
                    return
                try:
                    best = max(similarity_track(tpl, read_audio(other))[0])
                except Exception:  # noqa: BLE001 - a broken recording is reported when listening starts
                    continue
                if closest is None or best > closest[0]:
                    closest = (best, name)
            track = dict(scores=scores, lead=lead, wave=(wave / max(wave.max(), 1e-9)).tolist(),
                         closest=closest)
        except Exception as e:  # noqa: BLE001
            track = dict(error=str(e))
        self.ui_q.put(("track", key, track))

    def _graph_box(self):
        w, h = self.graph.winfo_width(), self.graph.winfo_height()
        return 34, 10, w - 44, h - 20

    def _on_graph_drag(self, e):
        """Click or drag in the monitor to move the threshold line."""
        s = self.current()
        _, y0, _, ph = self._graph_box()
        if s and ph > 0:
            self.v_thr.set(min(0.99, max(0.4, 1 - (e.y - y0) / ph)))
            self._on_threshold()

    # ------------------------------------------------------------ updates
    def _on_use(self, _e=None):
        self.last_use = time.time()

    @staticmethod
    def _watch_releases():
        """Fetches new versions from GitHub. _check_update then finds them in the update folder."""
        last = None
        while True:
            try:
                version = online.download()
                note = f"Downloaded {version} from GitHub." if version else None
            except Exception as e:  # noqa: BLE001 - no connection, for example. Tried again later.
                note = f"GitHub could not be checked for updates: {e}"
            if note and note != last:
                updater.log(note)
            last = note
            time.sleep(ONLINE_CHECK_S)

    def _check_update(self):
        self.update_job = self.root.after(UPDATE_CHECK_MS, self._check_update)
        found = updater.pending()
        version = found[0] if found else None
        if version != self.update:
            self.update = version
            if version:
                self.btn_update.configure(text=f"Update to {version}")
                self.btn_update.grid()
                self.write_log(f"Version {version} is ready. It installs by itself when you are not "
                               "using SoundMacro, or press Update.")
            else:
                self.btn_update.grid_remove()
        if version and self._can_restart() and time.time() - self.last_use > UPDATE_IDLE_S:
            self.install_update()

    def _can_restart(self):
        if self.state != "idle" or self.dialog or self.root.grab_current():
            return False
        if sys.platform == "win32":         # an open message box or file window disables this one
            import ctypes
            return bool(ctypes.windll.user32.IsWindowEnabled(int(self.root.frame(), 16)))
        return True

    def install_update(self):
        """Closes the app. SoundMacro.pyw then starts it again, and that installs the update."""
        if not self._can_restart():
            self.write_log("Stop listening and close open windows first, then press Update.", "warn")
            return
        self.restart_args = ["--geometry", self.root.geometry()]
        self.on_close()

    def _draw_graph(self):
        g = self.graph
        g.delete("all")
        x0, y0, pw, ph = self._graph_box()
        if pw < 50:
            return
        s = self.current()

        def y(v):
            return y0 + ph * (1 - v)
        for v in (0, 0.5, 1):
            g.create_line(x0, y(v), x0 + pw, y(v), fill=C["line"])
            g.create_text(x0 - 6, y(v), text=f"{v:g}", anchor="e", fill=C["dim"], font=(FONT[0], 8))
        test = self.v_test.get()
        if s and test and self.show_track and self.state != "listening":
            self._draw_track(s, y)
        else:
            self._draw_live(s, y, only_selected=bool(s) and test)
        if s:
            t = y(s["threshold"])
            g.create_line(x0, t, x0 + pw, t, fill=C["warn"], dash=(5, 3), width=2)
            g.create_text(x0 + 4, t - 9, anchor="w", fill=C["warn"], font=(FONT[0], 8),
                          text=f"threshold {s['threshold']:.2f}")

    def _draw_track(self, s, y):
        """The recording itself: its waveform, its similarity curve and the closest other sound."""
        g, (x0, y0, pw, ph) = self.graph, self._graph_box()

        def note(text, line=0):
            g.create_text(x0 + 4, y0 + ph - 10 - 15 * line, anchor="w", fill=C["text"],
                          font=(FONT[0], 9), text=text)
        track = self._wanted_track(s)
        if track is None:
            return note("Reading the recording…")
        if "error" in track:
            return note(track["error"])
        scores, lead, wave = track["scores"], track["lead"], track["wave"]

        def x(i):
            return x0 + pw * i / max(1, len(scores) - 1)
        for i, a in enumerate(wave):
            g.create_line(x(lead + i), y(a * 0.9), x(lead + i), y(0), fill=C["wave"],
                          width=max(1, pw / len(scores)))
        if track["closest"]:
            c = y(track["closest"][0])
            g.create_line(x0, c, x0 + pw, c, fill=C["other"], dash=(2, 3))
        g.create_line(*[p for i, v in enumerate(scores) for p in (x(i), y(v))], fill=SERIES, width=2)
        hit = next((i for i, v in enumerate(scores) if v >= s["threshold"]), None)
        if hit is None:
            note(f"{label(s)}: never reaches this threshold")
        else:
            g.create_line(x(hit), y0, x(hit), y0 + ph, fill=C["ok"])
            note(f"{label(s)}: triggers {max(0, hit + 1 - lead) * HOP / SR:.2f} s after the sound starts")
        if track["closest"]:
            note(f"closest other sound: {track['closest'][1]} {track['closest'][0]:.2f}", 1)

    def _draw_live(self, s, y, only_selected):
        g, (x0, y0, pw, ph) = self.graph, self._graph_box()
        with self.lock:
            rows, ids, no = list(self.rows), list(self.graph_ids), self.frame_no
            hits = list(self.hit_frames)
        if not rows:
            g.create_text(x0 + pw / 2, y(0.25), fill=C["dim"], font=(FONT[0], 9),
                          text="Press Listen to see how closely the sound matches your recordings")
            return
        first = no - len(rows)
        off = GRAPH_FRAMES - len(rows)

        def x(i):
            return x0 + pw * (off + i) / GRAPH_FRAMES
        for f, sid in hits:
            if f > first and (not only_selected or sid == s["id"]):
                g.create_line(x(f - first), y0, x(f - first), y0 + ph, fill=C["ok"])
        for k, sid in enumerate(ids):
            sel = bool(s) and sid == s["id"]
            pts = [c for i in range(0, len(rows), 2) for c in (x(i), y(rows[i][k]))]
            if len(pts) >= 4 and (sel or not only_selected):
                g.create_line(*pts, fill=SERIES if sel else C["other"], width=2 if sel else 1)
        if s and s["id"] in ids:
            k = ids.index(s["id"])
            g.create_text(x0 + pw - 4, y0 + ph - 10, anchor="e", fill=C["text"], font=(FONT[0], 9),
                          text=f"{label(s)}: peak {max(r[k] for r in rows[-300:]):.2f}")

    def on_close(self):
        self.cancel.set()
        end = time.time() + 1.0
        while self.busy.is_set() and time.time() < end:     # let the macro release held keys
            time.sleep(0.02)
        self.save()
        if self.listener:
            self.listener.stop()
        self.root.after_cancel(self.poll_job)
        self.root.after_cancel(self.update_job)
        self.root.destroy()


def _report_error(exc, val, tb):
    msg = "".join(traceback.format_exception(exc, val, tb))
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "error_log.txt"), "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + msg + "\n")
    messagebox.showerror("Unexpected error", msg[-1500:])


def main(args=(), updated=None):
    """Runs the app. Returns None, or a list of arguments when it should be started again."""
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass
    from pynput import keyboard, mouse
    root = tk.Tk()
    root.report_callback_exception = _report_error
    try:
        app = App(root, mouse, keyboard)
        if sys.platform == "win32":
            root.iconbitmap(default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico"))
        root.update_idletasks()
        dark_title_bar(root)                # before the window is shown, so that it never flashes white
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
        if len(args) == 2 and args[0] == "--geometry":
            root.geometry(args[1])
    except Exception:
        root.destroy()
        raise
    if updated:
        app.write_log(f"Updated to version {updated}.", "ok")
    root.mainloop()
    return app.restart_args
