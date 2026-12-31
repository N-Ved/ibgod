"""Draws the icon of IB God, a Greek column made of light, and writes it in every size.

usage: python3 scripts/icons.py   (needs Pillow, numpy and scipy)

The large pictures are drawn as light: each line shines, and the glow around it is that light, blurred.
icon.svg is the same column with fewer and thicker lines, for browser tabs and the top of the page.
Everything is measured in a square of 512 units.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

ICONS = Path(__file__).resolve().parents[1] / "web/icons"
TEAL = np.array([.1334, 1, .8974])  # the accent of the dark theme in web/tokens.css, as light at full strength
WHITE = TEAL * .22 + .78


def straight(a, b, n=900):
    return np.linspace(a, b, n)


def scroll(side, x, y, size, turns, tighter):
    """One of the two rolled-up ends of the capital; [side] is -1 on the left and 1 on the right."""
    a = np.linspace(0, 2 * np.pi * turns, 1500)
    r = size * np.exp(-tighter * a)
    return np.stack([x + side * r * np.sin(a), y - r * np.cos(a)], -1)


def sag(x, y, deep, n=600):
    u = np.linspace(-1, 1, n)
    return np.stack([256 + u * x, y + deep * (1 - u**2)], -1)


# Each line: its points, then width, brightness and share of teal at its start and at its end.
def column():
    for side in (-1, 1):
        yield scroll(side, 256 + side * 100, 180, 62, 2.35, .155), (13, 5), (2.4, 1.6), (0, 1)
    yield straight((156, 118), (356, 118)), (13, 13), (2.4, 2.4), (0, 0)
    yield sag(66, 180, 16), (7, 7), (1.5, 1.5), (.7, .7)
    for u in np.linspace(-1, 1, 7):
        w = 8 if abs(u) == 1 else 5
        yield straight((256 + u * 62, 216 - abs(u) * 8), (256 + u * 74, 376)), (w, w), (2.2, .7), (0, 1)
    yield straight((160, 394), (352, 394)), (12, 12), (1.7, 1.7), (.7, .7)


def draw(px, scale=1.0):
    """The column on its dark ground. At [scale] 1 it fills two thirds of the picture."""
    big = px * 2
    k = big / 512 * scale
    y, x = (np.mgrid[:big, :big] + .5 - big / 2) / k + 256
    here, light = np.stack([x, y], -1).reshape(-1, 2), np.zeros((big * big, 3))
    for points, width, bright, teal in column():
        d, i = cKDTree(points).query(here, workers=-1, distance_upper_bound=12)
        near = np.isfinite(d)
        t = i[near, None] / (len(points) - 1)
        at = lambda pair: pair[0] + (pair[1] - pair[0]) * t
        shape = np.clip((at(width) / 2 - d[near, None]) * k + .5, 0, 1)
        light[near] = np.maximum(light[near], shape * at(bright) * (WHITE * (1 - at(teal)) + TEAL * at(teal)))
    light = light.reshape(big, big, 3)
    glow = light + sum(s * gaussian_filter(light, (b * k, b * k, 0), mode="constant") for b, s in ((2, .35), (7, .26), (22, .16), (64, .13)))
    down = np.linspace(0, 1, big)[:, None, None]
    glow += .0088 - .0033 * down
    seen = 1 - np.exp(-glow * 1.3)
    seen += (1 - seen) * .8 * (np.clip(glow.max(-1, keepdims=True) - 1.3, 0, 6) / 6) ** .8  # strong light turns white
    srgb = np.where(seen <= .0031308, 12.92 * seen, 1.055 * np.maximum(seen, 1e-6) ** (1 / 2.4) - .055)
    return Image.fromarray((srgb * 255 + .5).astype("uint8")).resize((px, px), Image.LANCZOS)


def rounded(img):
    """The round corners of icon.svg, for systems that show the picture as it is."""
    side = img.width * 4
    corners = Image.new("L", (side, side))
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, side - 1, side - 1), side * 112 / 512, fill=255)
    img.putalpha(corners.resize(img.size, Image.LANCZOS))
    return img


def svg():
    path = lambda p, step: "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in np.vstack([p[:-1:step], p[-1:]]))
    top = "".join(path(scroll(s, 256 + s * 104, 176, 70, 1.3, .13), 30) for s in (-1, 1)) + "M152 106H360"
    shaft = "".join(f"M{256 + u * 66:.0f} 222L{256 + u * 80:.0f} 376" for u in (-1, -1 / 3, 1 / 3, 1))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs>'
        '<linearGradient id="t" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="222" y2="376"><stop offset="0" stop-color="#f2fffd"/><stop offset="1" stop-color="#4fc9c0"/></linearGradient>'
        '<filter id="b" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="16"/></filter>'
        f'<g id="c" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{shaft}" stroke="url(#t)" stroke-width="20"/><path d="{top}" stroke="#f2fffd" stroke-width="24"/><path d="M146 408H366" stroke="#8fe3dc" stroke-width="24"/></g></defs>'
        '<rect width="512" height="512" rx="112" fill="#161616"/><use href="#c" filter="url(#b)" opacity=".5"/><use href="#c"/></svg>\n'
    )


if __name__ == "__main__":
    for px in (192, 512):
        rounded(draw(px)).save(ICONS / f"icon-{px}.png", optimize=True)
        draw(px, .86).save(ICONS / f"maskable-{px}.png", optimize=True)
    draw(180).save(ICONS / "icon-180.png", optimize=True)  # iPhones cut the corners themselves
    (ICONS / "icon.svg").write_text(svg())
    print("icons written")
