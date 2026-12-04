"""Classical computer-vision baseline solver (no ML). Used as a non-trivial reference agent:
colour segmentation + connected components + bbox fill-ratio shape classification."""
from __future__ import annotations

import re
from collections import deque

from PIL import Image

from .scenes import COLORS, PLOT_BOTTOM, PX_PER_UNIT

STEP = 2          # sample every 2nd pixel
MIN_AREA = 60     # in sampled pixels (~240 real px) - filters speckle noise


def _saturated(px) -> bool:
    return max(px) - min(px) > 70


def components(img: Image.Image):
    """4-connected components of saturated (coloured) pixels on a STEP grid."""
    img = img.convert("RGB")
    w, h = img.size
    px = img.load()
    mask = {}
    for y in range(0, h, STEP):
        for x in range(0, w, STEP):
            p = px[x, y]
            if _saturated(p):
                mask[(x, y)] = p
    seen, comps = set(), []
    for start in mask:
        if start in seen:
            continue
        q, pts = deque([start]), []
        seen.add(start)
        while q:
            x, y = q.popleft()
            pts.append((x, y))
            for nb in ((x + STEP, y), (x - STEP, y), (x, y + STEP), (x, y - STEP)):
                if nb in mask and nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        if len(pts) < MIN_AREA:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bw, bh = max(xs) - min(xs) + STEP, max(ys) - min(ys) + STEP
        cols = [mask[p] for p in pts]
        mean = tuple(sum(c[i] for c in cols) / len(cols) for i in range(3))
        comps.append(dict(area=len(pts) * STEP * STEP, x0=min(xs), x1=max(xs), y0=min(ys), y1=max(ys),
                          cx=sum(xs) / len(xs), cy=sum(ys) / len(ys), fill=len(pts) * STEP * STEP / (bw * bh),
                          color=mean))
    return comps


def nearest_color(rgb) -> str:
    return min(COLORS, key=lambda n: sum((a - b) ** 2 for a, b in zip(COLORS[n], rgb)))


def classify_shape(fill: float) -> str:
    return "triangle" if fill < 0.65 else "circle" if fill < 0.90 else "square"


def solve(image_path: str, question: str) -> str:
    img = Image.open(image_path)
    comps = components(img)
    q = question.lower()
    if q.startswith("how many"):
        m = re.search(r"how many (\w+) (\w+?)s ", q)
        color, shape = m.group(1), m.group(2)
        return str(sum(1 for c in comps if nearest_color(c["color"]) == color and classify_shape(c["fill"]) == shape))
    if "tallest bar" in q or "value of bar" in q:
        bars = sorted(comps, key=lambda c: c["cx"])
        letters = [chr(ord("A") + i) for i in range(len(bars))]
        vals = [round(((PLOT_BOTTOM - b["y0"]) / PX_PER_UNIT) / 10) * 10 for b in bars]
        if "tallest" in q:
            return letters[max(range(len(bars)), key=lambda i: vals[i])]
        letter = re.search(r"bar ([a-h])\?", q).group(1).upper()
        return str(vals[letters.index(letter)])
    if "immediately to the" in q:
        m = re.search(r"to the (left|right) of the (\w+) (\w+)\?", q)
        direction, color, shape = m.groups()
        row = sorted(comps, key=lambda c: c["cx"])
        names = [(nearest_color(c["color"]), classify_shape(c["fill"])) for c in row]
        if (color, shape) in names:
            i = names.index((color, shape)) + (-1 if direction == "left" else 1)
            if 0 <= i < len(names):
                return f"{names[i][0]} {names[i][1]}"
    return "red circle"
