"""Colours, fonts and ttk styles."""

import sys
from tkinter import font as tkfont, ttk

C = dict(bg="#14161b", card="#1e2128", field="#2a2e37", hover="#363b46", line="#2c313b",
         graph="#101216", text="#e8eaed", dim="#949cab", other="#56606f", wave="#2b3444",
         ok="#6fcf7c", warn="#ffb454", accent="#2f6fdb", start="#23804a", stop="#c0392b")
SERIES = "#5cb8ff"
FONT = ["Segoe UI" if sys.platform == "win32" else "DejaVu Sans"]


def dark_title_bar(window):
    """Gives a window's title bar the app's own colours. Windows draws it white otherwise."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    def colour(name):                       # "#rrggbb" to 0x00bbggrr
        return int.from_bytes(bytes.fromhex(C[name][1:]), "little")
    hwnd = wintypes.HWND(int(window.frame(), 16))
    # 20: dark mode (19 before Windows 10 version 2004), 35 and 36: bar and text colour (Windows 11).
    # A Windows version that doesn't know one of these ignores it.
    for attribute, value in ((19, 1), (20, 1), (35, colour("bg")), (36, colour("text"))):
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(ctypes.c_int(value)), 4)
        except OSError:
            return


def setup_style(root):
    # every window: the main window, the step window and the name questions
    for kind in ("Tk", "Toplevel"):
        root.bind_class(kind, "<Map>", lambda e: dark_title_bar(e.widget), add="+")
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(family=FONT[0], size=10)
    scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
    root.option_add("*TCombobox*Listbox.background", C["field"])
    root.option_add("*TCombobox*Listbox.foreground", C["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", C["accent"])
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=C["bg"], foreground=C["text"], fieldbackground=C["field"],
                 bordercolor=C["line"], lightcolor=C["line"], darkcolor=C["line"],
                 troughcolor=C["field"], insertcolor=C["text"], arrowcolor=C["text"],
                 selectbackground=C["accent"], selectforeground="white", focuscolor=C["accent"])
    st.configure("Card.TFrame", background=C["card"])
    st.configure("Card.TLabel", background=C["card"])
    st.configure("CardHint.TLabel", background=C["card"], foreground=C["dim"], font=(FONT[0], 9))
    st.configure("CardStrong.TLabel", background=C["card"], foreground=C["warn"],
                 font=(FONT[0], 11, "bold"))
    st.configure("Title.TLabel", background=C["card"], font=(FONT[0], 11, "bold"))
    st.configure("Hint.TLabel", foreground=C["dim"], font=(FONT[0], 9))
    st.configure("Big.TLabel", font=(FONT[0], 13, "bold"))
    st.configure("TButton", background=C["field"], padding=(8, 5), borderwidth=0)
    st.map("TButton", background=[("disabled", C["card"]), ("active", C["hover"])],
           foreground=[("disabled", "#5d6573")])
    st.configure("TMenubutton", background=C["field"], padding=(8, 5), borderwidth=0)
    st.map("TMenubutton", background=[("disabled", C["card"]), ("active", C["hover"])],
           foreground=[("disabled", "#5d6573")])
    st.configure("Accent.TButton", background=C["accent"], foreground="white")
    st.map("Accent.TButton", background=[("disabled", C["card"]), ("active", "#3b7dee")])
    for w in ("TCheckbutton", "TRadiobutton", "Card.TCheckbutton", "Card.TRadiobutton"):
        bg = C["card"] if w.startswith("Card") else C["bg"]
        st.configure(w, background=bg, indicatorbackground=C["field"], indicatorforeground="white")
        st.map(w, background=[("active", bg)], indicatorbackground=[("selected", C["accent"])])
    for w in ("TCombobox", "TSpinbox", "TEntry"):
        st.configure(w, padding=4)
        st.map(w, fieldbackground=[("disabled", C["card"]), ("readonly", C["field"])],
               foreground=[("disabled", "#5d6573")], background=[("disabled", C["card"])])
    st.configure("TCombobox", background=C["field"])
    st.configure("TSpinbox", background=C["field"])
    st.configure("Horizontal.TScale", background=C["accent"], lightcolor=C["accent"],
                 darkcolor=C["accent"], bordercolor=C["field"], gripcount=0)
    st.configure("Treeview", background=C["graph"], fieldbackground=C["graph"],
                 rowheight=int(26 * scale), borderwidth=0)
    st.map("Treeview", background=[("selected", "#27446f")], foreground=[("selected", "white")])
    st.configure("Treeview.Heading", background=C["card"], foreground=C["dim"], font=(FONT[0], 9),
                 borderwidth=0)
    st.map("Treeview.Heading", background=[("active", C["card"])])
