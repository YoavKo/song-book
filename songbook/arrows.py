"""Read strumming arrows from a picture (the docx stores them as small PNG drawings).

A strum arrow is a tall, thin shape with a triangle head at one end: head at the
bottom = down strum (D), head at the top = up strum (U). Arrows are read left to
right; a gap much wider than the usual spacing starts a new group (",").

Everything else in the picture (rhythm brackets, curves, the big "V" chevron, text
such as "X2") is skipped, but counted, so the caller can flag the pattern for review.
Only Pillow is needed.
"""
from __future__ import annotations

import io
from collections import deque
from dataclasses import dataclass, field

from PIL import Image

DARK = 200            # grey level below which a pixel counts as ink
MIN_ARROW_SHARE = 0.3  # arrow height relative to the tallest shape in the picture


@dataclass
class Shape:
    x0: int
    y0: int
    x1: int
    y1: int
    pixels: list[tuple[int, int]]

    @property
    def w(self) -> int:
        return self.x1 - self.x0 + 1

    @property
    def h(self) -> int:
        return self.y1 - self.y0 + 1

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class ArrowResult:
    tokens: list[str] = field(default_factory=list)   # "D", "U", "," (group gap)
    skipped: int = 0                                   # shapes that are not arrows
    chevrons: int = 0                                  # big "V" marks

    @property
    def pattern(self) -> str:
        return " ".join(self.tokens)

    @property
    def arrows(self) -> int:
        return sum(1 for t in self.tokens if t in ("D", "U"))


def _mask(data: bytes) -> tuple[list[list[bool]], int, int]:
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    bg.alpha_composite(im)
    g = bg.convert("L")
    # downscale very large pictures, keeps the pure-Python scan fast
    if g.width > 1200:
        g = g.resize((1200, max(1, round(g.height * 1200 / g.width))))
    w, h = g.size
    px = g.load()
    return [[px[x, y] < DARK for x in range(w)] for y in range(h)], w, h


def _shapes(mask: list[list[bool]], w: int, h: int) -> list[Shape]:
    seen = [[False] * w for _ in range(h)]
    out = []
    for y in range(h):
        for x in range(w):
            if not mask[y][x] or seen[y][x]:
                continue
            q = deque([(x, y)])
            seen[y][x] = True
            pts = []
            while q:
                cx, cy = q.popleft()
                pts.append((cx, cy))
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < w and 0 <= ny < h and mask[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = True
                            q.append((nx, ny))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            out.append(Shape(min(xs), min(ys), max(xs), max(ys), pts))
    return out


def _arrow_kind(s: Shape) -> str | None:
    """D / U for an arrow shape, else None."""
    if s.h < 4 * s.w and not (s.h >= 12 and s.w <= 0.35 * s.h):
        return None
    rows: dict[int, list[int]] = {}
    for x, y in s.pixels:
        rows.setdefault(y, []).append(x)
    band = max(2, s.h // 5)

    def widest(y_from: int, y_to: int) -> int:
        return max((max(v) - min(v) + 1 for y, v in rows.items() if y_from <= y <= y_to), default=0)

    top = widest(s.y0, s.y0 + band)
    bottom = widest(s.y1 - band, s.y1)
    shaft = widest(s.y0 + band, s.y1 - band) or 1
    if max(top, bottom) < 2 * shaft:
        return None          # a plain line (bracket leg, bar line), no head
    return "D" if bottom > top else "U"


def _is_chevron(s: Shape) -> bool:
    """The big filled "V" mark: about as wide as tall, mostly in the upper part."""
    return 0.6 <= s.w / max(s.h, 1) <= 1.8 and len(s.pixels) > 0.25 * s.w * s.h and s.h >= 10


def group_cut(gaps: list[float], min_ratio: float = 1.4) -> float | None:
    """Smallest gap that starts a new group, or None if the arrows are evenly spaced.

    Sort the gaps and split at the biggest relative jump between neighbours; the
    split only counts when the larger gaps are clearly wider (min_ratio).
    """
    if len(gaps) < 2:
        return None
    g = sorted(gaps)
    best, ratio = None, 0.0
    for a, b in zip(g, g[1:]):
        r = b / max(a, 1e-9)
        if r > ratio:
            best, ratio = b, r
    return best if ratio >= min_ratio else None


def read_arrows(data: bytes) -> ArrowResult:
    mask, w, h = _mask(data)
    shapes = [s for s in _shapes(mask, w, h) if len(s.pixels) >= 4]
    res = ArrowResult()
    if not shapes:
        return res
    tallest = max(s.h for s in shapes)
    arrows: list[tuple[float, str]] = []
    for s in shapes:
        kind = _arrow_kind(s) if s.h >= MIN_ARROW_SHARE * tallest else None
        if kind:
            arrows.append((s.cx, kind))
        elif _is_chevron(s):
            res.chevrons += 1
        else:
            res.skipped += 1
    arrows.sort()
    if not arrows:
        return res
    gaps = [b[0] - a[0] for a, b in zip(arrows, arrows[1:])]
    cut = group_cut(gaps)
    res.tokens.append(arrows[0][1])
    for gap, (_, kind) in zip(gaps, arrows[1:]):
        if cut is not None and gap >= cut:
            res.tokens.append(",")
        res.tokens.append(kind)
    return res
