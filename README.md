# SoundMacro

A Windows app that listens to the computer's sound and runs a macro when it hears a sound you have recorded: clicks, keys, waits, mouse moves, or bringing a window to the front.

- Listen to a whole device, a microphone, or just one window (Windows 10 version 2004 or newer)
- Record sounds in the app or add wav, mp3, ogg and flac files
- A separate threshold, cooldown and macro for each sound
- Profiles for different games and apps
- Test mode with a monitor for finding the right threshold
- F8 starts and stops everything, also from inside a game
- Portable: nothing to install, and updates install themselves from the `update` folder

[README.txt](README.txt) is the user guide that ships with the app.

## Run from source

Needs 64-bit Python 3.12 on Windows.

```
pip install -r requirements.txt
python SoundMacro.pyw
```

Sounds, macros and settings go to a `data` folder next to the app. Git ignores that folder.

## Build

`bash build/build.sh` makes the portable app with `SoundMacro.exe` on Linux and writes it to `dist`. It also makes the small update zip, which an installed app picks up from its `update` folder. Raise `__version__` in `soundmacro/__init__.py` first.

## Test

```
pip install pytest
python -m pytest tests
```

`tests/gui_profiles.py` clicks through the profile menu with fake audio devices (Linux: `xvfb-run python tests/gui_profiles.py`).

## Files

| Path | What it does |
| --- | --- |
| `SoundMacro.pyw` | Starts the app, installs updates, goes back to the old version if a new one fails |
| `updater.py` | Finds, installs and rolls back updates |
| `soundmacro/app.py` | Main window |
| `soundmacro/engine.py` | Sound detection |
| `soundmacro/actions.py` | Macro steps |
| `soundmacro/step_dialog.py` | Window for editing a step |
| `soundmacro/winaudio.py` | Audio sources and window handling on Windows |
| `launcher/` | `SoundMacro.exe` and its icon |

## Credits

The detection and the one-window capture are based on [SoundClicker](https://github.com/remon2208/SoundClicker) by remon2208 (MIT licence, see [LICENSE-SoundClicker.txt](LICENSE-SoundClicker.txt)).
