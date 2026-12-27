"""The window that adds or edits one step of a macro."""

import time
import tkinter as tk
from tkinter import ttk

from .actions import (MODIFIERS, MOUSE_BUTTONS, STEP_TYPES, button_name, event_mods, format_keys,
                      key_token, parse_keys, type_name)
from .style import C
from .winaudio import list_windows


class StepDialog:
    def __init__(self, root, mouse, step):
        self.mouse, self.result = mouse, None
        self.capturing, self.pending_mod, self.pos_job = False, None, None
        st = dict(step or dict(type="key", keys="e"))
        self.win = w = tk.Toplevel(root, bg=C["card"], padx=18, pady=16)
        w.title("Edit step" if step else "Add step")
        w.transient(root)
        w.resizable(False, False)
        pos = st.get("pos") or ("", "")
        self.v = dict(
            type=tk.StringVar(value=type_name(st["type"])),
            button=tk.StringVar(value=button_name(st.get("button") or "left")),
            double=tk.BooleanVar(value=int(st.get("count", 1)) == 2),
            fixed=tk.BooleanVar(value=bool(st.get("pos"))),
            x=tk.StringVar(value=str(pos[0])), y=tk.StringVar(value=str(pos[1])),
            keys=tk.StringVar(value=format_keys(st["keys"]) if st.get("keys") else ""),
            use_mouse=tk.BooleanVar(value=bool(st["type"] == "hold" and st.get("button"))),
            seconds=tk.StringVar(value=f"{float(st.get('seconds', 1)):g}"),
            jitter=tk.StringVar(value=f"{float(st.get('jitter') or 0):g}"),
            amount=tk.StringVar(value=str(st.get("amount", -3))),
            window=tk.StringVar(value=self._window_label(st) if st["type"] == "front" else ""))
        self.windows = [st] if st["type"] == "front" else []
        cb = ttk.Combobox(w, state="readonly", textvariable=self.v["type"], width=26,
                          values=[type_name(t) for t in STEP_TYPES])
        cb.grid(row=0, column=0, sticky="ew")
        cb.bind("<<ComboboxSelected>>", lambda e: self._render())
        self.body = ttk.Frame(w, style="Card.TFrame", padding=(0, 14))
        self.body.grid(row=1, column=0, sticky="nsew")
        self.lbl_err = ttk.Label(w, style="CardHint.TLabel", foreground=C["warn"], wraplength=340)
        self.lbl_err.grid(row=2, column=0, sticky="w")
        bar = ttk.Frame(w, style="Card.TFrame")
        bar.grid(row=3, column=0, sticky="e", pady=(10, 0))
        ttk.Button(bar, text="Cancel", command=self.close).pack(side="left", padx=6)
        ttk.Button(bar, text="Save", style="Accent.TButton", command=self.ok).pack(side="left")
        w.bind("<KeyPress>", self._on_key)
        w.bind("<KeyRelease>", self._on_key_release)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self._render()
        w.geometry(f"+{root.winfo_rootx() + 220}+{root.winfo_rooty() + 160}")

    def show(self):
        self.win.wait_visibility()
        self.win.grab_set()
        self.win.focus_force()
        self.win.wait_window()
        return self.result

    @property
    def kind(self):
        return next(t for t in STEP_TYPES if type_name(t) == self.v["type"].get())

    # ------------------------------------------------------------ fields
    def _row(self):
        f = ttk.Frame(self.body, style="Card.TFrame")
        f.pack(anchor="w", pady=3)
        return f

    def _number(self, label, key, lo, hi, inc, unit=""):
        f = self._row()
        ttk.Label(f, text=label, style="Card.TLabel").pack(side="left")
        ttk.Spinbox(f, from_=lo, to=hi, increment=inc, width=7, textvariable=self.v[key]).pack(
            side="left", padx=6)
        ttk.Label(f, text=unit, style="Card.TLabel").pack(side="left")

    def _button_row(self):
        f = self._row()
        ttk.Label(f, text="Button", style="Card.TLabel").pack(side="left", padx=(0, 6))
        ttk.Combobox(f, state="readonly", width=14, textvariable=self.v["button"],
                     values=[button_name(b) for b in MOUSE_BUTTONS]).pack(side="left")

    def _keys_row(self):
        f = self._row()
        ttk.Entry(f, textvariable=self.v["keys"], width=20).pack(side="left", padx=(0, 6))
        self.btn_cap = ttk.Button(f, text="Read a key", command=self._start_capture)
        self.btn_cap.pack(side="left")

    def _pos_row(self):
        f = self._row()
        for k in ("x", "y"):
            ttk.Label(f, text=k.upper(), style="Card.TLabel").pack(side="left")
            ttk.Entry(f, textvariable=self.v[k], width=6).pack(side="left", padx=6)
        self.btn_pos = ttk.Button(f, text="Read position in 3 s", command=self._capture_pos)
        self.btn_pos.pack(side="left")

    @staticmethod
    def _window_label(w):
        return f"{w['title']} ({w['exe']})"

    def _window_row(self):
        cb = ttk.Combobox(self._row(), state="readonly", width=44, textvariable=self.v["window"])
        cb.pack()

        def fill():
            try:
                found = list_windows(one_per_process=False)
            except Exception as e:  # noqa: BLE001
                self.lbl_err.configure(text=f"Windows could not be listed: {e}")
                return
            # keep the current choice even if its program is closed right now
            now = self.v["window"].get()
            keep = [w for w in self.windows if self._window_label(w) == now]
            self.windows = found + [w for w in keep if now not in map(self._window_label, found)]
            cb.configure(values=[self._window_label(w) for w in self.windows])
        cb.configure(postcommand=fill)
        ttk.Label(self.body, style="CardHint.TLabel", wraplength=340,
                  text="Pick an open window. The macro stops if the program is not open.").pack(anchor="w")

    def _check(self, text, key, redraw=False):
        ttk.Checkbutton(self._row(), text=text, variable=self.v[key], style="Card.TCheckbutton",
                        command=self._render if redraw else None).pack()

    def _render(self):
        self._stop_jobs()
        self.lbl_err.configure(text="")
        for c in self.body.winfo_children():
            c.destroy()
        t = self.kind
        if t == "click":
            self._button_row()
            self._check("Double-click", "double")
            self._check("Always click the same spot on the screen", "fixed", redraw=True)
            if self.v["fixed"].get():
                self._pos_row()
        elif t == "key":
            self._keys_row()
        elif t == "hold":
            self._check("A mouse button instead of a key", "use_mouse", redraw=True)
            if self.v["use_mouse"].get():
                self._button_row()
            else:
                self._keys_row()
            self._number("Duration", "seconds", 0.05, 600, 0.1, "s")
        elif t == "wait":
            self._number("Wait", "seconds", 0, 3600, 0.1, "s")
            self._number("Random extra, up to", "jitter", 0, 600, 0.1, "s")
        elif t == "move":
            self._pos_row()
        elif t == "scroll":
            self._number("Amount (minus scrolls down)", "amount", -50, 50, 1)
        elif t == "front":
            self._window_row()

    # ------------------------------------------------------------ reading a position or a key
    def _stop_jobs(self):
        self.capturing, self.pending_mod = False, None
        if self.pos_job:
            self.win.after_cancel(self.pos_job)
            self.pos_job = None

    def _capture_pos(self):
        self._stop_jobs()
        end = time.time() + 3.0

        def tick():
            x, y = (int(v) for v in self.mouse.position)
            left = end - time.time()
            self.v["x"].set(str(x))
            self.v["y"].set(str(y))
            if left > 0:
                self.btn_pos.configure(text=f"Point with the mouse… {left:.1f}")
                self.pos_job = self.win.after(100, tick)
            else:
                self.pos_job = None
                self.btn_pos.configure(text="Read position in 3 s")
        tick()

    def _start_capture(self):
        self.capturing, self.pending_mod = True, None
        self.btn_cap.configure(text="Press the key…")
        self.lbl_err.configure(text="")
        self.win.focus_force()

    def _finish_capture(self, combo):
        self.capturing, self.pending_mod = False, None
        self.btn_cap.configure(text="Read a key")
        try:
            self.v["keys"].set(format_keys(parse_keys(combo)))
        except ValueError as e:
            self.lbl_err.configure(text=str(e))

    def _on_key(self, e):
        if not self.capturing:
            if e.keysym == "Escape":
                self.close()
            elif e.keysym == "Return":
                self.ok()
            return None
        tok, is_mod = key_token(e)
        if is_mod:
            self.pending_mod = tok
        elif tok:
            mods = set(event_mods(e)) | ({self.pending_mod} if self.pending_mod else set())
            self._finish_capture("+".join([m for m in MODIFIERS if m in mods] + [tok]))
        return "break"

    def _on_key_release(self, e):
        if self.capturing and self.pending_mod and key_token(e) == (self.pending_mod, True):
            self._finish_capture(self.pending_mod)

    # ------------------------------------------------------------ result
    def _num(self, key, lo, hi, cast=float):
        try:
            v = cast(self.v[key].get().strip().replace(",", "."))
        except ValueError:
            raise ValueError("Check the numbers.") from None
        if not lo <= v <= hi:
            raise ValueError(f"The number must be between {lo:g} and {hi:g}.")
        return v

    def _pos(self):
        return [self._num("x", -20000, 20000, int), self._num("y", -20000, 20000, int)]

    def _button(self):
        return next(b for b in MOUSE_BUTTONS if button_name(b) == self.v["button"].get())

    def _collect(self):
        t = self.kind
        if t == "click":
            return dict(type=t, button=self._button(), count=2 if self.v["double"].get() else 1,
                        pos=self._pos() if self.v["fixed"].get() else None)
        if t == "key":
            return dict(type=t, keys=parse_keys(self.v["keys"].get()))
        if t == "hold":
            st = dict(type=t, seconds=self._num("seconds", 0.05, 600))
            if self.v["use_mouse"].get():
                return dict(st, button=self._button())
            return dict(st, button=None, keys=parse_keys(self.v["keys"].get()))
        if t == "wait":
            return dict(type=t, seconds=self._num("seconds", 0, 3600), jitter=self._num("jitter", 0, 600))
        if t == "move":
            return dict(type=t, pos=self._pos())
        if t == "front":
            w = next((w for w in self.windows if self._window_label(w) == self.v["window"].get()), None)
            if w is None:
                raise ValueError("Pick a window.")
            return dict(type=t, exe=w["exe"], title=w["title"])
        n = self._num("amount", -50, 50, int)
        if n == 0:
            raise ValueError("The amount cannot be zero.")
        return dict(type=t, amount=n)

    def ok(self):
        try:
            self.result = self._collect()
        except ValueError as e:
            self.lbl_err.configure(text=str(e))
            return
        self.close()

    def close(self):
        self._stop_jobs()
        self.win.destroy()
