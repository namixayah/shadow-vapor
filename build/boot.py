"""Draws the GRUB and Plymouth themes from Vapor's city picture and typeface.

Needs: grub-mkfont (grub-common) and pip install pillow fonttools.
"""
import subprocess
import tempfile
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
GRUB, PLYMOUTH = ROOT / "grub/shadow-vapor", ROOT / "plymouth/shadow-vapor"
FONT = ROOT / "vapor/shell/art/MPLUS1Code.ttf"
ICE, MIST, TIDE, EMBER = "#e6f7ff", "#9cc3d6", "#6cd3ff", "#8ff5d0"
DETAIL = 2  # Plymouth pictures are drawn this much larger, so they stay sharp on fine screens


def save(picture, path):
    picture.save(path, optimize=True)


def words(text, size, color, weight, name):
    font = ImageFont.truetype(str(FONT), size * DETAIL)
    font.set_variation_by_axes([weight])
    width, height = int(font.getlength(text)) + 2, size * DETAIL * 3 // 2
    picture = Image.new("RGBA", (width, height))
    ImageDraw.Draw(picture).text((0, height // 2), text, color, font, anchor="lm")
    save(picture, PLYMOUTH / f"{name}.png")


city = Image.open(ROOT / "vapor/shell/art/city.jpg").convert("RGB").resize((1920, 1200), Image.Resampling.LANCZOS)
save(city, PLYMOUTH / "city.png")
save(Image.eval(city, lambda level: level * 7 // 10), GRUB / "background.png")

# The chosen row has a see-through bar behind it. The left piece keeps the text off its edge.
chosen = (*bytes.fromhex(TIDE[1:]), 41)
save(Image.new("RGBA", (16, 8), chosen), GRUB / "selected_w.png")
save(Image.new("RGBA", (8, 8), chosen), GRUB / "selected_c.png")
save(Image.new("RGBA", (16, 8)), GRUB / "item_w.png")
save(Image.new("RGBA", (8, 8)), GRUB / "item_c.png")

with tempfile.TemporaryDirectory() as folder:
    for size, weight in ((16, 400), (28, 400), (48, 300)):
        still = Path(folder) / "font.ttf"
        instantiateVariableFont(TTFont(FONT), {"wght": weight}).save(still)
        subprocess.run(["grub-mkfont", "-s", str(size), "-n", "Vapor", "-o", GRUB / f"vapor-{size}.pf2", still], check=True)

words("Starting", 30, ICE, 300, "starting")
words("Shutting down", 30, ICE, 300, "stopping")
words("Restarting", 30, ICE, 300, "restarting")
words("Installing updates. Keep the computer on.", 30, ICE, 300, "updating")
words("Password for your disk", 30, ICE, 300, "password")
words("Enter unlocks", 18, MIST, 400, "hint")
words("\u2022", 30, EMBER, 400, "dot")
save(Image.new("RGB", (4, 4), ICE), PLYMOUTH / "bar-full.png")
save(Image.new("RGBA", (4, 4), (*bytes.fromhex(TIDE[1:]), 51)), PLYMOUTH / "bar-rest.png")
