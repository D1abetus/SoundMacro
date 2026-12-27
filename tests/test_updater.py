import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater  # noqa: E402


@pytest.fixture
def base(tmp_path):
    (tmp_path / "soundmacro").mkdir()
    (tmp_path / "soundmacro" / "__init__.py").write_text('__version__ = "0.9.0"\n')
    (tmp_path / "soundmacro" / "gone.py").write_text("")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text("mine")
    (tmp_path / "update").mkdir()
    return tmp_path


def put(base, version, extra=None, name=None):
    path = base / "update" / (name or f"SoundMacro-{version}.zip")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("soundmacro/__init__.py", f'__version__ = "{version}"\n')
        for n, text in (extra or {}).items():
            z.writestr(n, text)
    return path


def test_newest_version_wins_and_data_stays(base):
    put(base, "0.8.0")
    put(base, "0.9.5")
    new = put(base, "0.10.0", {"soundmacro/sub/a.py": "x = 1", "README.txt": "hi", "data/settings.json": "theirs",
                               "../evil.py": "", "SoundMacro.pyw": "no"})
    assert updater.install(str(base)) == "0.10.0"
    assert updater.installed(str(base)) == "0.10.0" and not new.exists()
    assert (base / "soundmacro/sub/a.py").exists() and not (base / "soundmacro/gone.py").exists()
    assert (base / "data/settings.json").read_text() == "mine" and (base / "README.txt").read_text() == "hi"
    assert not (base.parent / "evil.py").exists() and not (base / "SoundMacro.pyw").exists()
    assert updater.install(str(base)) is None


def test_half_copied_or_foreign_zips_are_ignored(base):
    path = put(base, "1.0.0")
    path.write_bytes(path.read_bytes()[:-30])
    with zipfile.ZipFile(base / "update" / "SoundMacro-x.zip", "w") as z:
        z.writestr("other.txt", "")
    assert updater.pending(str(base)) is None


def test_broken_code_leaves_the_old_version(base):
    put(base, "1.0.0", {"soundmacro/app.py": "def broken(:"})
    with pytest.raises(SyntaxError):
        updater.install(str(base))
    assert updater.installed(str(base)) == "0.9.0"


def test_rollback_and_no_second_try(base):
    put(base, "1.0.0")
    updater.install(str(base))
    assert updater.rollback(str(base)) and updater.installed(str(base)) == "0.9.0"
    put(base, "1.0.0")
    assert updater.pending(str(base)) is None
    put(base, "1.0.1")
    assert updater.pending(str(base))[0] == "1.0.1"


def test_interrupted_install_is_repaired(base):
    (base / "soundmacro").rename(base / "soundmacro.old")
    updater.recover(str(base))
    assert updater.installed(str(base)) == "0.9.0"
