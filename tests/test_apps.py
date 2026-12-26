"""The app drawer's and Settings' niri side. Run with: python3 -m pytest tests"""
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps", "lib"))
REPO_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "niri", "config.kdl")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("NIRI_SOCKET", raising=False)
    (tmp_path / "niri").mkdir()
    shutil.copy(REPO_CONFIG, tmp_path / "niri" / "config.kdl")
    import importlib
    from shdntw import binds, compositor, paths, settings
    for m in (paths, settings, binds, compositor):
        importlib.reload(m)
    return tmp_path, compositor, settings


def test_writes_only_its_own_file(home):
    tmp, compositor, settings = home
    before = (tmp / "niri" / "config.kdl").read_text()
    s = settings.load()
    s["touchpad"]["tap"] = False
    s["outputs"] = {"DP-2": {"scale": 1.5}}
    s["binds"]["remap"] = {"Mod+T": "Mod+Return"}
    s["binds"]["custom"] = [{"key": "Mod+Y", "type": "command", "command": "firefox"}]
    assert compositor.apply_niri(s).ok
    out = (tmp / "niri" / "shadow-vapor-settings.kdl").read_text()
    assert "tap\n" not in out and "natural-scroll" in out
    assert 'output "DP-2"' in out and "scale 1.5" in out
    assert 'Mod+Return hotkey-overlay-title="Open a terminal" { spawn "foot"; }' in out
    assert 'Mod+T hotkey-overlay-title=null { spawn "true"; }' in out
    assert '"firefox"' in out
    assert (tmp / "niri" / "config.kdl").read_text() == before      # the repo config already includes it


def test_old_config_gets_the_include_and_hands_over_tap(home):
    tmp, compositor, settings = home
    cfg = tmp / "niri" / "config.kdl"
    old = cfg.read_text().replace("// set in Settings (shadow-vapor-settings.kdl): ", "")
    old = "\n".join(ln for ln in old.splitlines() if "shadow-vapor-settings" not in ln) + "\n"
    cfg.write_text(old)
    assert compositor.apply_niri(settings.load()).ok
    new = cfg.read_text()
    assert new.count('include optional=true "shadow-vapor-settings.kdl"') == 1
    assert "// set in Settings (shadow-vapor-settings.kdl): tap" in new
    compositor.apply_niri(settings.load())
    assert cfg.read_text() == new                                     # only once


@pytest.mark.skipif(not shutil.which("niri"), reason="niri isn't installed")
def test_niri_accepts_it(home):
    tmp, compositor, settings = home
    s = settings.load()
    s["binds"]["disabled"] = ["Mod+B"]
    assert compositor.apply_niri(s).ok
    r = subprocess.run(["niri", "validate", "-c", str(tmp / "niri" / "config.kdl")], capture_output=True)
    assert r.returncode == 0


def test_drawer_and_settings_compile():
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps", "bin")
    for name in ("shadow-apps", "shadow-settings"):
        with open(os.path.join(root, name), encoding="utf-8") as f:
            compile(f.read(), name, "exec")
