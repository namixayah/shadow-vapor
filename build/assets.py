"""Draws the wallpaper, the GRUB theme and the Plymouth theme from one flower.

Needs: rsvg-convert (librsvg2-bin), convert (imagemagick), grub-mkfont (grub-common)
and pip install fonttools. Run build/fonts.py first if the fonts changed.
"""
import math, os, random, subprocess, tempfile
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
os.chdir(ROOT)
PINK, INK, W, H = '#F4B9CB', '#120C10', 1920, 1080
FONT = TTFont('fonts/Kagezakura-Cut.ttf')


def sh(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout


def png(svg, out, width=None, trim=False):
    """Render svg to out. With trim, cut away the empty edges and return the offset."""
    with tempfile.NamedTemporaryFile('w', suffix='.svg') as f:
        f.write(svg)
        f.flush()
        sh('rsvg-convert', *(['-w', str(width)] if width else []), '-o', out, f.name)
    if not trim:
        return None
    x, y = sh('convert', out, '-format', '%@', 'info:').split('+')[1:]
    sh('convert', out, '-trim', '+repage', out)
    return int(x), int(y)


def doc(body, w=W, h=H):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">{body}</svg>'


# ---- the flower
PETAL = 'M0 -52L-92 -168C-196 -262 -190 -402 -104 -494L-46 -520 0 -462 46 -520 104 -494C190 -402 196 -262 92 -168Z'
SHADES = [('#F4B9CB', '#B96E88'), ('#4A3541', '#2C1F28'), ('#2E2129', '#1C1319'), ('#251A21', '#170F14'), ('#8E566A', '#573443')]
CUTS = ['M-220 -250L-60 -250 60 -458 60 -560', 'M-220 -330L0 -330 116 -130 220 -130', 'M-220 -400L-70 -400 30 -227 220 -227',
        'M-220 -210L-40 -210 80 -418 220 -418', 'M-130 -560L-130 -420 0 -195 0 0']
ORDER = [0, 4, 1, 2, 3]  # the order the petals open in while starting up
CLIP = f'<defs><clipPath id="pc"><path d="{PETAL}"/></clipPath></defs>'


def petal_fill(i, dark=False):
    lit = SHADES[2 + i % 2 if dark else i]
    line = '#170F14' if i in (0, 4) else '#0C080B'
    return (f'<g transform="rotate({14 + 72 * i})"><g clip-path="url(#pc)"><path d="{PETAL}" fill="{lit[0]}"/><path d="M0 0V-600H260V0Z" fill="{lit[1]}"/>'
            f'<path d="{CUTS[i]}" fill="none" stroke="{line}" stroke-width="13"/></g></g>')


def petal_line(i, dark=False):
    o = 1 if i in (0, 4) and not dark else .55
    return f'<path transform="rotate({14 + 72 * i})" d="{PETAL}" fill="none" stroke="{PINK}" stroke-width="2" opacity="{o}"/>'


def heart():
    s = ''
    for k in range(10):
        a, r = math.radians(k * 36 + 14), 150 if k % 2 else 205
        x, y = math.sin(a) * r, -math.cos(a) * r
        s += f'<path d="M0 0L{x:.0f} {y:.0f}" stroke="#F4D7E0" stroke-width="2.5"/><path d="M{x:.0f} {y - 13:.0f}l9 13-9 13-9-13z" fill="#fff"/>'
    return s + f'<path d="M0 -44L38 -22V22L0 44-38 22V-22Z" fill="#0C080B" stroke="{PINK}" stroke-width="3"/>'


BIG = 'translate(1270 610) scale(.9)'


def ticks(r, n, l):
    return ''.join(f'M{1270 + math.cos(t) * r:.1f} {610 + math.sin(t) * r:.1f}L{1270 + math.cos(t) * (r + l):.1f} {610 + math.sin(t) * (r + l):.1f}'
                   for t in (2 * math.pi * k / n for k in range(n)))


def ground():
    cross = ''.join(f'M{x - 14} {y}h28M{x} {y - 14}v28' for x in range(120, 1900, 280) for y in (120, 400, 680, 960))
    branch = 'M-40 880L340 830 600 850 790 750 960 760 1230 640M600 850L740 1010 1010 1070M340 830L250 960'
    small = ''.join(petal_fill(i, True) + petal_line(i, True) for i in range(5)) + heart()
    return (CLIP + '<defs><radialGradient id="sky" cx=".66" cy=".46" r=".8"><stop offset="0" stop-color="#4A2F3B"/><stop offset=".42" stop-color="#21161C"/><stop offset="1" stop-color="#0A0709"/></radialGradient></defs>'
            f'<rect width="{W}" height="{H}" fill="url(#sky)"/><path d="{cross}" stroke="#fff" opacity=".16"/>'
            f'<g fill="none" stroke="{PINK}" opacity=".34"><circle cx="1270" cy="610" r="490"/><circle cx="1270" cy="610" r="190"/><path d="{ticks(490, 120, 12)}{ticks(510, 10, 40)}M0 610H1920M1270 0V1080"/></g>'
            f'<path d="{branch}" fill="none" stroke="#050304" stroke-width="38" stroke-linejoin="bevel"/><path d="{branch}" fill="none" stroke="#6E4354" stroke-width="2" stroke-linejoin="bevel" transform="translate(-6 -17)"/>'
            f'<g transform="translate(600 770) scale(.2) rotate(-24)">{small}</g>')


def falling():
    random.seed(11)
    s = ''
    for _ in range(38):
        x, y, z, r = random.randint(40, 1880), random.randint(170, 900), random.uniform(.07, .2), random.randint(0, 359)
        c = random.choice([PINK, '#8E566A', '#573443'] if x > 900 else ['#573443', '#3A2530'])
        cut = random.choice(['M-120 -60L120 -199', 'M-120 -199L120 -60'])
        if math.dist((x, y), (1270, 610)) < 530:
            continue  # keep the big flower clear
        s += (f'<g transform="translate({x} {y}) rotate({r}) scale({z:.2f})"><path d="M0 0C-120 -90 -110 -200 -45 -250L0 -205 45 -250C110 -200 120 -90 0 0Z" fill="{c}"/>'
              f'<path d="{cut}" stroke="{INK}" stroke-width="20"/></g>')
    return s


def flower(filled):
    return f'<g transform="{BIG}">' + ''.join((petal_fill(i) if filled else '') + petal_line(i) for i in reversed(ORDER)) + heart() + '</g>'


# ---- letters of the typeface as pictures
def letter(ch, height, filled, color):
    """One tile exactly `height` px tall, with 1px of room for the outline."""
    name = FONT.getBestCmap()[ord(ch)]
    pen = SVGPathPen(FONT.getGlyphSet())
    FONT.getGlyphSet()[name].draw(pen)
    s = (height - 2) / 700
    w = round((FONT['hmtx'][name][0] - 120) * s + 2)
    look = f'fill="{color}"' if filled else f'fill="none" stroke="{color}" stroke-width="{1.5 / s}"'
    return doc(f'<path transform="translate({1 - 60 * s} {height - 1}) scale({s} {-s})" d="{pen.getCommands()}" {look}/>', w, height), w


# ---- wallpaper
os.makedirs('quickshell/assets', exist_ok=True)
wall = doc(ground() + falling() + flower(True))
open('wallpaper/shadow-sakura.svg', 'w').write(wall)
png(wall, 'wallpaper/shadow-sakura.png', 3840)
sh('convert', 'wallpaper/shadow-sakura.png', '-strip', '-define', 'png:compression-level=9', 'wallpaper/shadow-sakura.png')
asleep = doc(ground() + flower(False))

# ---- GRUB
G = 'grub/shadow-vapor/'
png(asleep, G + 'background.png')
sh('convert', G + 'background.png', '-alpha', 'off', '-define', 'png:color-type=2', G + 'background.png')
svg, _ = letter('S', 90, False, PINK)
png(svg, G + 'badge.png')
iw, ih, cx, cy = 660, 60, 9, 15  # menu row, then the cut corner


def row(fill, line, rule):
    p = f'M1 {cy}L{cx} 1H{iw - 1}V{ih - cy}L{iw - cx} {ih - 1}H1Z'
    d = ih * .577
    return doc(f'<path d="{p}" fill="{fill}" stroke="{line}" stroke-width="1.5"/><path d="M{iw - 60} 0l{-d:.1f} {ih}" stroke="{rule}" stroke-width="1.7"/>', iw, ih)


for name, args in (('item', ('none', '#fff', '#fff')), ('selected', (PINK, PINK, INK))):
    with tempfile.NamedTemporaryFile(suffix='.png') as f:
        png(row(*args), f.name)
        xs, ys = [(0, 24), (24, iw - 144), (iw - 120, 120)], [(0, 16), (16, ih - 32), (ih - 16, 16)]
        for (y, hh), v in zip(ys, 'n-s'):
            for (x, ww), u in zip(xs, 'w-e'):
                part = (v + u).replace('-', '') or 'c'
                sh('convert', f.name, '-crop', f'{ww}x{hh}+{x}+{y}', '+repage', f'PNG32:{G}{name}_{part}.png')
for size in (16, 22, 40):
    sh('grub-mkfont', '-s', str(size), '-n', 'Kagezakura Mono', '-o', f'{G}kagezakura-{size}.pf2', 'fonts/Kagezakura-Mono.ttf')

# ---- Plymouth
P = 'plymouth/shadow-vapor/'
png(asleep, P + 'background.png')
sh('convert', P + 'background.png', '-alpha', 'off', '-define', 'png:color-type=2', P + 'background.png')
spots = []
for n, i in enumerate(ORDER):
    # the stamens and the outline sit on top of each petal
    spots.append(png(doc(CLIP + f'<g transform="{BIG}">{petal_fill(i)}{petal_line(i)}</g>'), f'{P}petal{n}.png', trim=True))
heart_at = png(doc(f'<g transform="{BIG}">{heart()}</g>'), P + 'heart.png', trim=True)
x = 43
marks = []
for n, ch in enumerate('SakUrA'):
    for kind in ('line', 'full'):
        svg, w = letter(ch, 84, kind == 'full', PINK if kind == 'full' else '#fff')
        png(svg, f'{P}letter{n}-{kind}.png')
    marks.append(x)
    x += w + 12
png(doc(f'<rect width="4" height="4" fill="{PINK}"/>', 4, 4), P + 'bar-full.png')
png(doc('<rect width="4" height="4" fill="#54434B"/>', 4, 4), P + 'bar-rest.png')
field = 'M1 22L13 1H659V38L647 59H1Z'
png(doc(f'<path d="{field}" fill="{INK}" stroke="#fff" stroke-width="1.5"/>', 660, 60), P + 'field.png')
png(doc(f'<path d="M0 0C-120 -90 -110 -200 -45 -250L0 -205 45 -250C110 -200 120 -90 0 0Z" transform="translate(12 24) scale(.09)" fill="{PINK}"/>', 24, 26), P + 'bullet.png')
sh('convert', '-background', 'none', '-fill', 'white', '-font', 'fonts/Kagezakura-Mono.ttf', '-pointsize', '26', 'label:Type the password for your disk', P + 'prompt.png')
script = open('build/plymouth.script.in').read()
script = script.replace('@PETALS@', '\n'.join(f'petal[{n}].x = {a}; petal[{n}].y = {b};' for n, (a, b) in enumerate(spots)))
script = script.replace('@HEART@', f'heart.x = {heart_at[0]}; heart.y = {heart_at[1]};')
script = script.replace('@LETTERS@', '\n'.join(f'letter[{n}].x = {a};' for n, a in enumerate(marks)))
script = script.replace('@BAR@', str(x - 12 - 43))
open(P + 'shadow-vapor.script', 'w').write(script)
os.rmdir('quickshell/assets')
