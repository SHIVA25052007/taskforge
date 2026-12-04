"""Procedural scene generator for the Visual Task Factory.

Every scene is fully determined by (seed, qtype, difficulty), so the ground-truth answer is
*constructed*, not annotated: the answer is computed from the same object layout that is drawn.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

COLORS = {
    "red": (214, 48, 49), "green": (46, 160, 90), "blue": (41, 98, 214),
    "yellow": (240, 196, 25), "purple": (133, 72, 185), "orange": (240, 128, 34),
}
SHAPES = ("circle", "square", "triangle")
QTYPES = ("count", "chart_argmax", "chart_value", "spatial")
DIFFICULTIES = ("easy", "medium", "hard")
W, H = 512, 384
BG = (247, 246, 242)
# chart geometry (shared with the classical-CV baseline on purpose: it is "template aware")
PLOT_TOP, PLOT_BOTTOM, PLOT_LEFT, PLOT_RIGHT = 56, 334, 70, W - 30
UNITS = 100.0
PX_PER_UNIT = (PLOT_BOTTOM - PLOT_TOP) / UNITS


@dataclass
class Scene:
    qtype: str
    difficulty: str
    seed: int
    image: Image.Image
    question: str
    answer: str
    answer_type: str            # "int" | "text"
    layout: dict = field(default_factory=dict)


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def draw_shape(d: ImageDraw.ImageDraw, shape: str, color, cx: float, cy: float, r: float) -> None:
    if shape == "circle":
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    elif shape == "square":
        s = r * 0.9
        d.rectangle([cx - s, cy - s, cx + s, cy + s], fill=color)
    else:
        d.polygon([(cx, cy - r), (cx - r, cy + r * 0.85), (cx + r, cy + r * 0.85)], fill=color)


def _noise(img: Image.Image, rng: random.Random, amount: float) -> Image.Image:
    if amount <= 0:
        return img
    layer = Image.frombytes("L", img.size, rng.randbytes(img.size[0] * img.size[1])).convert("RGB")
    return Image.blend(img, layer, amount)


def _dots(d: ImageDraw.ImageDraw, rng: random.Random, n: int) -> None:
    for _ in range(n):
        x, y = rng.randint(0, W - 3), rng.randint(0, H - 3)
        d.rectangle([x, y, x + 1, y + 1], fill=rng.choice(list(COLORS.values())))


def _finish(img: Image.Image, rng: random.Random, diff: str) -> Image.Image:
    d = ImageDraw.Draw(img)
    _dots(d, rng, {"easy": 0, "medium": 25, "hard": 70}[diff])
    return _noise(img, rng, {"easy": 0.0, "medium": 0.04, "hard": 0.08}[diff])


# ---------------------------------------------------------------- count
def _count(rng: random.Random, diff: str) -> Scene:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    tcolor, tshape = rng.choice(list(COLORS)), rng.choice(SHAPES)
    n_target = rng.randint(1, 8)
    n_dis = {"easy": rng.randint(3, 5), "medium": rng.randint(5, 8), "hard": rng.randint(8, 12)}[diff]
    combos = [(c, s) for c in COLORS for s in SHAPES if (c, s) != (tcolor, tshape)]
    if diff == "easy":
        combos = [(c, s) for c, s in combos if c != tcolor and s != tshape]
    margin = {"easy": 10, "medium": 4, "hard": -4}[diff]   # hard: shapes may touch / overlap slightly
    objs: list[dict] = []

    def place(color, shape) -> None:
        for _ in range(500):
            r = rng.randint(20, 30)
            x, y = rng.randint(r + 8, W - r - 8), rng.randint(r + 8, H - r - 8)
            if all((x - o["x"]) ** 2 + (y - o["y"]) ** 2 >= (r + o["r"] + margin) ** 2 for o in objs):
                objs.append(dict(color=color, shape=shape, x=x, y=y, r=r))
                return

    for _ in range(n_target):
        place(tcolor, tshape)
    for _ in range(n_dis):
        place(*rng.choice(combos))
    rng.shuffle(objs)
    for o in objs:
        draw_shape(d, o["shape"], COLORS[o["color"]], o["x"], o["y"], o["r"])
    answer = sum(1 for o in objs if (o["color"], o["shape"]) == (tcolor, tshape))
    q = (f"How many {tcolor} {tshape}s are in the image? "
         "Answer with a single integer and nothing else.")
    return Scene("count", diff, 0, _finish(img, rng, diff), q, str(answer), "int",
                 {"objects": objs, "target": [tcolor, tshape]})


# ---------------------------------------------------------------- charts
def _chart(rng: random.Random, diff: str, qtype: str) -> Scene:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    n = rng.randint(4, 6)
    cats = list("ABCDEFGH")[:n]
    vals = [v * 10 for v in rng.sample(range(1, 11), n)]            # distinct multiples of 10
    palette = list(COLORS.values())
    single = COLORS["blue"]
    show_values = diff == "easy"
    font, small = _font(16), _font(13)
    d.text((PLOT_LEFT, 16), rng.choice(["Units sold", "Weekly signups", "Tickets closed", "Servers online"]),
           fill=(30, 30, 30), font=_font(18))
    for g in range(0, 101, 20):                                       # gridlines + tick labels
        y = PLOT_BOTTOM - g * PX_PER_UNIT
        d.line([(PLOT_LEFT, y), (PLOT_RIGHT, y)], fill=(215, 215, 210), width=1)
        d.text((PLOT_LEFT - 34, y - 8), f"{g:>3}", fill=(80, 80, 80), font=small)
    slot = (PLOT_RIGHT - PLOT_LEFT) / n
    bars = []
    for i, (c, v) in enumerate(zip(cats, vals)):
        x0, x1 = PLOT_LEFT + slot * i + slot * 0.2, PLOT_LEFT + slot * (i + 1) - slot * 0.2
        top = PLOT_BOTTOM - v * PX_PER_UNIT
        color = single if diff == "easy" else palette[i % len(palette)]
        d.rectangle([x0, top, x1, PLOT_BOTTOM], fill=color)
        d.text(((x0 + x1) / 2 - 5, PLOT_BOTTOM + 8), c, fill=(30, 30, 30), font=font)
        if show_values:
            d.text(((x0 + x1) / 2 - 10, top - 18), str(v), fill=(30, 30, 30), font=small)
        bars.append(dict(label=c, value=v, x0=round(x0), x1=round(x1), top=round(top)))
    if qtype == "chart_argmax":
        best = max(bars, key=lambda b: b["value"])
        q = "Which category has the tallest bar? Answer with the single category letter and nothing else."
        ans, atype = best["label"], "text"
    else:
        tgt = rng.choice(bars)
        q = (f"Using the axis on the left, what is the value of bar {tgt['label']}? "
             "Answer with a single integer and nothing else.")
        ans, atype = str(tgt["value"]), "int"
    return Scene(qtype, diff, 0, _finish(img, rng, diff), q, ans, atype, {"bars": bars})


# ---------------------------------------------------------------- spatial
def _spatial(rng: random.Random, diff: str) -> Scene:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    k = 5
    colors = rng.sample(list(COLORS), k)
    items = [dict(color=c, shape=rng.choice(SHAPES)) for c in colors]
    jitter = {"easy": 0, "medium": 15, "hard": 45}[diff]
    for i, it in enumerate(items):
        it["x"] = round(70 + i * (W - 140) / (k - 1))
        it["y"] = H // 2 + rng.randint(-jitter, jitter)
        it["r"] = rng.randint(22, 30)
        draw_shape(d, it["shape"], COLORS[it["color"]], it["x"], it["y"], it["r"])
    direction = rng.choice(["left", "right"])
    idx = rng.randint(1, k - 1) if direction == "left" else rng.randint(0, k - 2)
    tgt = items[idx]
    nb = items[idx - 1] if direction == "left" else items[idx + 1]
    q = (f"Which object is immediately to the {direction} of the {tgt['color']} {tgt['shape']}? "
         "Answer in the form '<color> <shape>' (for example: red circle) and nothing else.")
    return Scene("spatial", diff, 0, _finish(img, rng, diff), q, f"{nb['color']} {nb['shape']}", "text",
                 {"objects": items, "direction": direction, "target": [tgt["color"], tgt["shape"]]})


def make_scene(seed: int, qtype: str, difficulty: str) -> Scene:
    if qtype not in QTYPES or difficulty not in DIFFICULTIES:
        raise ValueError(f"bad qtype/difficulty: {qtype}/{difficulty}")
    rng = random.Random(f"taskforge:{seed}:{qtype}:{difficulty}")
    if qtype == "count":
        s = _count(rng, difficulty)
    elif qtype in ("chart_argmax", "chart_value"):
        s = _chart(rng, difficulty, qtype)
    else:
        s = _spatial(rng, difficulty)
    s.seed = seed
    return s
