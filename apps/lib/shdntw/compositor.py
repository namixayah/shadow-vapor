"""Settings → niri, for Shadow Vapor.

Your ~/.config/niri/config.kdl stays yours: Settings writes only its own choices (keyboard, touchpad,
screens, hotkeys) into ~/.config/niri/shadow-vapor-settings.kdl, which config.kdl includes at the end
(`include optional=true "shadow-vapor-settings.kdl"`). niri lets a later file override what came before,
so a value set here wins, and taking this file away puts everything back.
"""
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable, List, Mapping, Optional

from . import binds, niri, paths, screens, session, settings
from .binds import kdl_str, key_id

INCLUDE_NAME = "shadow-vapor-settings.kdl"
INCLUDE_LINE = f'include optional=true "{INCLUDE_NAME}"'
MARK = "// Written by Shadow Vapor's Settings (Mod+S). Changes here are overwritten."


@dataclass
class Result:
    ok: bool
    message: str

    def line(self) -> str:
        return ("■ " if self.ok else "▲ ") + self.message


def niri_dir() -> str:
    return os.path.join(paths.config_home(), "niri")


def niri_main() -> str:
    return os.path.join(niri_dir(), "config.kdl")


def niri_out() -> str:
    """The file Settings writes."""
    return os.path.join(niri_dir(), INCLUDE_NAME)


def niri_extra() -> str:
    """Settings' "edit by hand" button: here that is your own niri config."""
    return niri_main()


def clamp_num(v: object, lo: float, hi: float, cast: Callable = int):
    try:
        v = cast(v)
    except (TypeError, ValueError):
        v = lo
    return max(lo, min(hi, v))


def xkb_value(v: object, fallback: str = "") -> str:
    s = str(v or "").strip()
    return s if re.fullmatch(r"[A-Za-z0-9_,:()+-]*", s) else fallback


def render_outputs(s: Mapping) -> str:
    blocks = []
    for name, o in screens.configured(s).items():
        lines = [f"output {kdl_str(name)} {{"]
        if o.off:
            lines.append("    off")
        if o.mode:
            lines.append(f"    mode {kdl_str(o.mode)}")
        if o.scale:
            lines.append(f"    scale {o.scale:g}")
        if o.transform != "normal":
            lines.append(f"    transform {kdl_str(o.transform)}")
        if o.vrr:
            lines.append("    variable-refresh-rate")
        if o.primary and not o.off:
            lines.append("    focus-at-startup")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n".join(blocks)


def render_input(s: Mapping) -> str:
    kb, tp = s["keyboard"], s["touchpad"]
    xkb = [f"layout {kdl_str(xkb_value(kb.get('layout'), 'us') or 'us')}"]
    if xkb_value(kb.get("variant")):
        xkb.append(f"variant {kdl_str(xkb_value(kb['variant']))}")
    if xkb_value(kb.get("options")):
        xkb.append(f"options {kdl_str(xkb_value(kb['options']))}")
    # niri flags have no "off" spelling, so config.kdl's own tap / natural-scroll lines are handed over to
    # this file (ensure_include) and a switched-off flag is simply left out
    pad = [name for name, on in (("tap", tp.get("tap")), ("natural-scroll", tp.get("natural_scroll"))) if on]
    lines = ["input {", "    keyboard {", "        xkb {"]
    lines += [f"            {x}" for x in xkb]
    lines += ["        }",
              f"        repeat-delay {clamp_num(kb.get('repeat_delay'), 100, 2000)}",
              f"        repeat-rate {clamp_num(kb.get('repeat_rate'), 1, 100)}",
              "    }"]
    if pad:
        lines += ["    touchpad {"] + [f"        {x}" for x in pad] + ["    }"]
    if s.get("focus_follows_mouse"):
        lines.append('    focus-follows-mouse max-scroll-amount="0%"')
    lines.append("}")
    return "\n".join(lines)


def _main_binds_body() -> List[str]:
    try:
        with open(binds.TEMPLATE, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    start = next((i for i, ln in enumerate(lines) if re.match(r"^binds\s*\{", ln)), None)
    if start is None:
        return []
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\}", lines[i])), len(lines))
    return lines[start + 1:end]


def render_binds(b: Mapping) -> str:
    """Only what differs from config.kdl's own binds: your hotkeys, built-ins moved to a new key, and
    built-ins turned off (bound to nothing here: an included file can override a bind, not delete it)."""
    out: List[str] = []
    noop = '{ spawn "true"; }'
    disabled = {key_id(k) for k in b.get("disabled", [])}
    remap = {key_id(k): v for k, v in (b.get("remap") or {}).items() if binds.valid_key(v)}
    for ln in _main_binds_body():
        m = re.match(r"^(\s+)([A-Za-z0-9_+]+)((\s.*)?\{.*\}\s*)$", ln)
        if not m:
            continue
        kid = key_id(m.group(2))
        if kid in remap:
            out.append(f"    {binds.norm_key(remap[kid])}{m.group(3)}")
            out.append(f"    {m.group(2)} hotkey-overlay-title=null {noop}")
        elif kid in disabled:
            out.append(f"    {m.group(2)} hotkey-overlay-title=null {noop}")
    out += [ln for ln in (binds.bind_line(c) for c in b.get("custom", [])) if ln]
    return "binds {\n" + "\n".join(out) + "\n}" if out else ""


def render_niri(s: Mapping) -> str:
    parts = [MARK, render_input(s)]
    for block in (render_outputs(s), render_binds(s.get("binds") or {})):
        if block:
            parts.append(block)
    return "\n\n".join(parts) + "\n"


HANDED_OVER = "// set in Settings (shadow-vapor-settings.kdl): "


def ensure_include() -> None:
    """config.kdl includes our file (added at the end once), and its touchpad's tap / natural-scroll lines
    are commented out so Settings can switch them off. Everything else in it stays yours."""
    with open(niri_main(), encoding="utf-8") as f:
        text = f.read()
    new, inside = [], False
    for ln in text.splitlines():
        if re.match(r"^\s*touchpad\s*\{", ln):
            inside = True
        elif inside and re.match(r"^\s*\}", ln):
            inside = False
        m = inside and re.match(r"^(\s*)(tap|natural-scroll)\s*$", ln)
        new.append(f"{m.group(1)}{HANDED_OVER}{m.group(2)}" if m else ln)
    out = "\n".join(new) + "\n"
    if not re.search(r"^\s*include\b[^\n]*" + re.escape(INCLUDE_NAME), out, re.M):
        out += f"\n// Settings (Mod+S) writes its choices into this file\n{INCLUDE_LINE}\n"
    if out != text:
        with open(niri_main(), "w", encoding="utf-8") as f:
            f.write(out)


def _validate() -> "tuple[bool, str]":
    exe = shutil.which("niri")
    if not exe:
        return True, ""
    r = subprocess.run([exe, "validate", "-c", niri_main()], capture_output=True, text=True, timeout=20)
    text = re.sub(r"\x1b\[[0-9;]*m", "", (r.stderr or "") + (r.stdout or ""))
    lines = [ln for ln in text.splitlines() if ln.strip() and not re.search(r"\b(INFO|WARN|DEBUG)\b", ln)]
    return r.returncode == 0, "\n".join(lines[:14])


def apply_niri(s: Optional[Mapping] = None) -> Result:
    """Write shadow-vapor-settings.kdl and have niri check the whole config; when niri says no, the old
    file comes back. niri reloads its config by itself when a file changes."""
    s = s or settings.load()
    out = niri_out()
    if not os.path.isfile(niri_main()):
        return Result(False, f"{niri_main()} is missing — run: shadow-vapor update")
    try:
        ensure_include()
        old = open(out, encoding="utf-8").read() if os.path.exists(out) else None
        with open(out, "w", encoding="utf-8") as f:
            f.write(render_niri(s))
        ok, err = _validate()
        if not ok:
            if old is None:
                os.unlink(out)
            else:
                with open(out, "w", encoding="utf-8") as f:
                    f.write(old)
            return Result(False, "niri didn't accept the change, so nothing changed:\n" + err)
    except (OSError, subprocess.SubprocessError) as e:
        return Result(False, f"niri settings not written: {e}")
    if session.in_niri():
        niri.try_action("load-config-file")
    return Result(True, "niri settings updated")


def apply_wayfire(s: Optional[Mapping] = None) -> Result:
    """Shadow Vapor runs niri only: nothing to do."""
    return Result(True, "")


def apply_all(s: Optional[Mapping] = None) -> Result:
    return apply_niri(s)
