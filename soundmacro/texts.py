"""User-facing texts of the engine, actions and capture modules."""

TEXTS = {
    "src_window_label": "window \"{title}\"",
    "win_only_windows": "it only works on Windows",
    "win_unknown_version": "the Windows version could not be read",
    "win_too_old": "it needs Windows 10 version 2004 or newer (this PC is build {build})",
    "type_click": "Mouse click",
    "type_key": "Press a key",
    "type_hold": "Hold down",
    "type_wait": "Wait",
    "type_move": "Move the mouse",
    "type_scroll": "Scroll",
    "type_front": "Bring window to front",
    "btn_left": "left",
    "btn_right": "right",
    "btn_middle": "middle",
    "single_click": "Click",
    "double_click": "Double-click",
    "key_err_empty": "Enter a key, for example e, space or ctrl+c",
    "key_err_format": "Join keys with a plus sign, for example ctrl+c",
    "key_err_unknown": "Unknown key \"{key}\"",
    "key_err_combo": "A combination is Ctrl/Shift/Alt/Win plus one key, for example ctrl+shift+a",
    "key_err_hotkey": "F8 starts and stops listening. Choose another key.",
    "at_cursor": "at the cursor",
    "at_pos": "at {x}, {y}",
    "desc_click": "{count}: {button} button, {where}",
    "desc_key": "Press {keys}",
    "mouse_button": "the {button} mouse button",
    "keyboard_key": "{keys}",
    "desc_hold": "Hold {what} for {sec:g} s",
    "desc_wait": "Wait {sec:g} s",
    "desc_wait_jitter": " (+ random 0–{sec:g} s)",
    "desc_move": "Move the mouse to {x}, {y}",
    "desc_scroll_up": "Scroll up {n}",
    "desc_scroll_down": "Scroll down {n}",
    "desc_front": "Bring to front: {title} ({exe})",
    "err_front_closed": "{exe} is not open",
    "err_front_refused": ("Windows did not let {exe} come to the front. If it runs as administrator, "
                          "run SoundMacro as administrator too"),
    "err_wav_format": "this WAV format is not supported",
    "err_template_silent": "the recording is almost silent, record it again",
    "err_no_device": "No audio device was found.",
    "err_soundcard": "The audio library could not be loaded.",
    "err_window_capture": (
        "Could not capture the sound of \"{title}\": {msg}\n\n"
        "If the game runs as administrator, run SoundMacro as administrator too. "
        "You can also choose the whole computer's sound as the source."),
}


def T(_key, /, **kw):
    s = TEXTS[_key]
    return s.format(**kw) if kw else s
