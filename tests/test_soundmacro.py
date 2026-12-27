"""Tests, no sound card needed: python -m pytest"""

import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from soundmacro import engine  # noqa: E402
from soundmacro.actions import ActionRunner, describe, format_keys, parse_keys  # noqa: E402
from soundmacro.engine import HOP, SR, FeatureStream, Matcher, load_template, similarity_track, write_wav  # noqa: E402
from soundmacro.winaudio import pick_window  # noqa: E402


def ding(f0, dur=0.5, decay=0.15):
    t = np.arange(int(dur * SR)) / SR
    y = np.sin(2 * np.pi * f0 * t) + 0.5 * np.sin(2 * np.pi * 2.01 * f0 * t)
    return (y * np.minimum(1, t / 0.005) * np.exp(-t / decay) * 0.5).astype(np.float32)


def template(tmp_path, sid, f0):
    path = tmp_path / f"{sid}.wav"
    write_wav(str(path), ding(f0))
    return dict(load_template(str(path), 0.5), id=sid)


def scene(events, seconds, noise=0.003, music=0.0):
    rng = np.random.default_rng(1)
    x = rng.standard_normal(SR * seconds) * noise
    t = np.arange(len(x)) / SR
    for f in (220, 277, 330):
        x += music * np.sin(2 * np.pi * f * t) * (1 + np.sin(2 * np.pi * 2 * t)) / 2
    for at, f0, gain in events:
        c = ding(f0) * gain
        x[int(at * SR):int(at * SR) + len(c)] += c
    return x.astype(np.float32)


def scan(x, tpls, limits):
    m, fs, hits = Matcher(tpls, limits.get), FeatureStream(), []
    for i in range(0, len(x), SR // 50):
        hits += m.push(fs.push(x[i:i + SR // 50]))[1]
    return [(round(f * HOP / SR, 2), sid) for f, _, sid in hits]


def test_each_sound_is_recognised_as_itself(tmp_path):
    tpls = [template(tmp_path, "a", 1046), template(tmp_path, "b", 622)]
    x = scene([(1, 1046, 0.4), (3, 622, 0.1), (5, 1480, 0.4), (7, 1046, 0.05)], 9)
    hits = scan(x, tpls, dict(a=(0.75, 1.0), b=(0.75, 1.0)))
    assert [h[1] for h in hits] == ["a", "b", "a"]
    for (t, _), at in zip(hits, (1, 3, 7)):
        assert at < t < at + 0.7


def test_works_over_music(tmp_path):
    x = scene([(2, 1046, 0.4), (5, 1046, 0.4)], 8, music=0.03)
    assert len(scan(x, [template(tmp_path, "a", 1046)], dict(a=(0.75, 1.0)))) == 2


def test_cooldown_and_disabled_are_per_sound(tmp_path):
    tpls = [template(tmp_path, "a", 1046), template(tmp_path, "b", 622)]
    x = scene([(1, 1046, 0.4), (2, 622, 0.4), (3, 1046, 0.4), (4, 622, 0.4)], 6)
    assert [s for _, s in scan(x, tpls, dict(a=(0.75, 10), b=(0.75, 1)))] == ["a", "b", "b"]
    assert [s for _, s in scan(x, tpls, dict(a=(9.0, 0), b=(0.75, 1)))] == ["b", "b"]


def test_silence_and_noise_never_trigger(tmp_path):
    tpls = [template(tmp_path, "a", 1046)]
    assert scan(np.zeros(SR * 3, np.float32), tpls, dict(a=(0.5, 0))) == []
    assert scan(scene([], 5, noise=0.1), tpls, dict(a=(0.75, 0))) == []


def test_track_shows_own_sound_high_and_others_lower(tmp_path):
    a = template(tmp_path, "a", 1046)
    own, lead = similarity_track(a, ding(1046))
    other, _ = similarity_track(a, ding(622))
    assert max(own) > 0.95 and max(other) < 0.6
    assert max(own[:lead - 5]) == 0 and lead < own.index(max(own)) < lead + 60


def test_silent_recording_is_refused(tmp_path):
    write_wav(str(tmp_path / "x.wav"), np.zeros(SR, np.float32))
    with pytest.raises(ValueError):
        load_template(str(tmp_path / "x.wav"), 0.5)


@pytest.mark.parametrize("text,want", [("Ctrl + E", "ctrl+e"), ("F1", "f1"), ("ö", "ö"),
                                       ("ctrl+shift+a", "ctrl+shift+a")])
def test_parse_keys(text, want):
    assert parse_keys(text) == want
    assert parse_keys(format_keys(want)) == want


@pytest.mark.parametrize("bad", ["", "ctrl+", "abc", "a+ctrl", "f8", "ctrl+f8"])
def test_parse_keys_rejects(bad):
    with pytest.raises(ValueError):
        parse_keys(bad)


def fake_inputs(log):
    class Mouse:
        position = (0, 0)
        click = lambda self, b, n=1: log.append(("click", b, n))      # noqa: E731
        press = lambda self, b: log.append(("mdown", b))              # noqa: E731
        release = lambda self, b: log.append(("mup", b))              # noqa: E731
        scroll = lambda self, dx, dy: log.append(("scroll", dy))      # noqa: E731

    class Kb:
        press = lambda self, k: log.append(("down", k))               # noqa: E731
        release = lambda self, k: log.append(("up", k))               # noqa: E731
    return (types.SimpleNamespace(Controller=Mouse,
                                  Button=types.SimpleNamespace(left="L", right="R", middle="M")),
            types.SimpleNamespace(Controller=Kb, Key=types.SimpleNamespace(ctrl="CTRL", space="SPACE"),
                                  KeyCode=types.SimpleNamespace(from_char=lambda c: c)))


def test_runner_order():
    log = []
    steps = [dict(type="click", button="left", count=2, pos=None), dict(type="key", keys="ctrl+e"),
             dict(type="wait", seconds=0.1, jitter=0),
             dict(type="hold", button=None, keys="space", seconds=0.1), dict(type="scroll", amount=2)]
    assert ActionRunner(*fake_inputs(log)).run(steps, threading.Event())
    assert log == [("click", "L", 2), ("down", "CTRL"), ("down", "e"), ("up", "e"), ("up", "CTRL"),
                   ("down", "SPACE"), ("up", "SPACE"), ("scroll", 2)]
    assert len({describe(s) for s in steps}) == len(steps)


def test_window_step_runs_in_order_and_a_failure_stops_the_macro():
    log = []
    front = dict(type="front", exe="game.exe", title="Game")
    steps = [front, dict(type="click", button="left", count=1, pos=None)]
    ActionRunner(*fake_inputs(log), lambda *a: log.append(a)).run(steps, threading.Event())
    assert log == [("game.exe", "Game"), ("click", "L", 1)]

    def closed(exe, title):
        raise RuntimeError
    log.clear()
    with pytest.raises(RuntimeError):
        ActionRunner(*fake_inputs(log), closed).run(steps, threading.Event())
    assert log == [] and "game.exe" in describe(front)


def test_window_is_found_by_program_when_its_title_changed():
    wins = [dict(exe="b.exe", title="B"), dict(exe="Game.exe", title="Level 2"),
            dict(exe="Game.exe", title="Menu")]
    assert pick_window(wins, "game.exe", "Menu") is wins[2]
    assert pick_window(wins, "game.exe", "Level 1") is wins[1]
    assert pick_window(wins, "x.exe", "Menu") is None


def test_stop_releases_a_held_key():
    log, cancel = [], threading.Event()
    threading.Timer(0.1, cancel.set).start()
    t0 = time.time()
    r = ActionRunner(*fake_inputs(log))
    assert r.run([dict(type="hold", button=None, keys="space", seconds=5)], cancel) is False
    assert time.time() - t0 < 1 and log == [("down", "SPACE"), ("up", "SPACE")]


def test_frame_length():
    assert engine.SR % engine.HOP == 0
