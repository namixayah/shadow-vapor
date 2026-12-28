"""Draws the wallpaper of the niri desktop.

Needs: rsvg-convert (librsvg2-bin) and convert (imagemagick).
"""
import math, os, random, subprocess, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
os.chdir(ROOT)
PINK, INK, W, H = '#F4B9CB', '#120C10', 1920, 1080


def sh(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout


def png(svg, out, width):
    with tempfile.NamedTemporaryFile('w', suffix='.svg') as f:
        f.write(svg)
        f.flush()
        sh('rsvg-convert', '-w', str(width), '-o', out, f.name)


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


def flower():
    return f'<g transform="{BIG}">' + ''.join(petal_fill(i) + petal_line(i) for i in reversed(ORDER)) + heart() + '</g>'


# ---- wallpaper
wall = doc(ground() + falling() + flower())
open('wallpaper/shadow-sakura.svg', 'w').write(wall)
png(wall, 'wallpaper/shadow-sakura.png', 3840)
sh('convert', 'wallpaper/shadow-sakura.png', '-strip', '-define', 'png:compression-level=9', 'wallpaper/shadow-sakura.png')
