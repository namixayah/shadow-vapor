"""Shadow Vapor's look for the GTK apps (drawer, Settings): dark plum, white lines, one cherry-pink mark.
Ported from shdntw//sakura, whose styles are written in the prism tokens below; both modes are the same here.

Every style in the repo is written once, in the prism tokens it always used (#141414 void, #ECECE8 fg,
#E8491D signal, …). paint() turns those into the chosen Paper mode, so the GTK tools (gtkboot.apply_css),
the bar, notifications, the terminal, Wayfire and niri (shadow-theme / compositor) and the boot screens
(boot/install-boot.sh, always night) all come from this one table.

    mode()                  "paper" or "night" (設定 SETTINGS → APPEARANCE → THEME, settings appearance.theme)
    palette(mode)           role → #RRGGBB
    paint(text, mode)       every prism colour in text → that mode's colour (#RRGGBB and #RRGGBBAA,
                            Wayfire's \\#RRGGBBAA too), @role@ tokens → the role's colour, and the UI font
    seal(mode)              the accent: the user's own if they chose one, else the mode's seal red
"""
import re
from typing import Dict, Optional

from . import settings

MODES = ("paper", "night")

# role: (prism colour it replaces, paper day, night)
ROLES: Dict[str, "tuple[tuple[str, ...], str, str]"] = {
    "deep": (("#0A0A0A", "#0C0C0C", "#0E0E0E", "#0F0F0F", "#000000"), "#0A0709", "#0A0709"),
    "void": (("#141414",), "#120C10", "#120C10"),
    "sheet": (("#171717", "#1A1A1A", "#1C1C1C"), "#1A1217", "#1A1217"),
    "raised": (("#222222", "#242424", "#2A1A14", "#3A2A22"), "#241A20", "#241A20"),
    "line": (("#2C2C2C", "#2A2A2A"), "#33262D", "#33262D"),
    "edge": (("#3D3D3D", "#3A3A3A"), "#4A3942", "#4A3942"),
    "mid": (("#6E6E6A",), "#7D6A73", "#7D6A73"),
    "dim": (("#8E8E8A", "#B8B8B4"), "#C2B2BA", "#C2B2BA"),
    "fg": (("#ECECE8",), "#FFFFFF", "#FFFFFF"),
    "signal": (("#E8491D", "#FF7A4D"), "#F4B9CB", "#F4B9CB"),
    "alert": (("#FF2E88", "#FF7AB8"), "#CC120C", "#CC120C"),
    "gold": (("#FFB31A", "#FFD06B"), "#F2C879", "#F2C879"),
    "green": (("#2EE86B", "#7DF5A3"), "#9BD6A8", "#9BD6A8"),
    "cyan": (("#22E5F0", "#8AF3F8"), "#9CCFE0", "#9CCFE0"),
    "blue": (("#5B8CFF", "#9DB8FF", "#7AB8FF"), "#A9B8F0", "#A9B8F0"),
    "violet": (("#B69CFF",), "#C9A9F0", "#C9A9F0"),
}
# 'strong': the focused frame and the selected row (the cherry pink); 'on_strong': text on it
EXTRA = {"strong": ("#F4B9CB", "#F4B9CB"), "on_strong": ("#120C10", "#120C10"),
         "soft": ("#A3919A", "#A3919A"),
         "ansi_black": ("#120C10", "#120C10"), "ansi_bblack": ("#7D6A73", "#7D6A73"),
         "ansi_white": ("#C2B2BA", "#C2B2BA"), "ansi_bwhite": ("#FFFFFF", "#FFFFFF")}

UI_FONT = '"Kagezakura Mono", "Noto Sans CJK JP"'
HEAD_FONT = '"Kagezakura Cut", "Kagezakura Mono", "Noto Sans CJK JP"'
_FONT_SWAPS = (('"shdntw sakura", "JetBrains Mono", "Noto Sans CJK JP"', HEAD_FONT),
               ('"shdntw sakura", "JetBrains Mono"', HEAD_FONT),
               ('"JetBrains Mono", "Noto Sans CJK JP", "JetBrainsMono Nerd Font"', UI_FONT),
               ('"JetBrains Mono", "Noto Sans CJK JP"', UI_FONT))


def mode() -> str:
    m = str(settings.get("appearance.theme", "paper")).lower()
    return m if m in MODES else "paper"


def _col(day_night: "tuple[str, str]", m: str) -> str:
    return day_night[0] if m == "paper" else day_night[1]


def palette(m: Optional[str] = None) -> Dict[str, str]:
    m = m or mode()
    out = {role: _col((day, night), m) for role, (_, day, night) in ROLES.items()}
    out.update({role: _col(v, m) for role, v in EXTRA.items()})
    return out


def _prism_map(m: str) -> Dict[str, str]:
    pal = palette(m)
    return {old.upper(): pal[role] for role, (olds, _, _) in ROLES.items() for old in olds}


# #RRGGBB, alone or with an alpha pair (#RRGGBBAA): never part of a longer hex run
_HEX = re.compile(r"#([0-9A-Fa-f]{6})(?=[0-9A-Fa-f]{2}(?![0-9A-Fa-f])|(?![0-9A-Fa-f]))")
_BARE = re.compile(r"(?:(?<=\._)|(?<=rgb\()|(?<=rgba\())([0-9A-Fa-f]{6})(?=[0-9A-Fa-f]{2}\)|\)|\b)")
_TOKEN = re.compile(r"@([a-z_]+)@")


def paint(text: str, m: Optional[str] = None, fonts: bool = True) -> str:
    """text with every prism colour and @role@ token in mode m's colours (alpha suffixes are kept)."""
    m = m or mode()
    table = _prism_map(m)
    pal = palette(m)

    def hexsub(mt: "re.Match[str]") -> str:
        new = table.get("#" + mt.group(1).upper())
        return new if new else mt.group(0)

    out = _HEX.sub(hexsub, text)
    # the same colours written without '#': kitty's {fmt.fg._RRGGBB}, hyprlock's rgb(rrggbb) / rgba(rrggbbaa)
    def baresub(mt: "re.Match[str]") -> str:
        new = table.get("#" + mt.group(1).upper())
        if not new:
            return mt.group(0)
        return new[1:].lower() if mt.group(1).islower() else new[1:]
    out = _BARE.sub(baresub, out)
    out = _TOKEN.sub(lambda t: pal.get(t.group(1), t.group(0)), out)
    if fonts:
        for old, new in _FONT_SWAPS:
            out = out.replace(old, new)
    return out


def seal(m: Optional[str] = None) -> str:
    """The accent: the user's chosen colour, or the mode's seal red when it is still a default."""
    m = m or mode()
    a = str(settings.get("appearance.accent", "") or "").upper()
    if not re.fullmatch(r"#[0-9A-F]{6}", a) or a in settings.DEFAULT_ACCENTS:
        return palette(m)["signal"]
    return a


def rgb_float(hexcol: str) -> "tuple[float, float, float]":
    h = hexcol.lstrip("#")
    return tuple(round(int(h[i:i + 2], 16) / 255, 3) for i in (0, 2, 4))  # type: ignore[return-value]
