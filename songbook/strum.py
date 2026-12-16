"""Strumming patterns: text notation -> TikZ arrow diagram.

Notation (tokens separated by spaces; case-insensitive):
    D   down strum   (arrow pointing down)
    U   up strum     (arrow pointing up)
    X   muted strum / chuck (an X mark)
    -   rest / skip  (empty slot, the hand still moves)
    |   bar line     (not a time slot; counts restart after it)
    ,   group gap    (extra space between groups of strokes, e.g. read from a picture;
                      patterns with groups are drawn without the 1 & 2 & counts)

Example: "D - D U - U D U"  ->  ↓ · ↓ ↑ · ↑ ↓ ↑  with counts 1 & 2 & 3 & 4 &

The diagram is always left-to-right (time order), also inside Hebrew songs.
"""
from __future__ import annotations

TOKENS = {"D", "U", "X", "-", "|", ","}


def parse(pattern: str) -> list[str]:
    """Split a pattern into tokens. Raises ValueError on unknown tokens."""
    out = []
    for tok in pattern.replace(",", " , ").split():
        t = tok.upper()
        if t not in TOKENS:
            raise ValueError(f"unknown strum token {tok!r} in {pattern!r} (use D U X - | ,)")
        out.append(t)
    return out


def _count_label(i: int) -> str:
    """Count under slot i (0-based eighth notes): 1 & 2 & 3 & ..."""
    return str(i // 2 + 1) if i % 2 == 0 else "\\&"


def strum_tex(pattern: str, counts: bool = True) -> str:
    """TikZ picture for a pattern, wrapped so it stays LTR inside RTL text."""
    toks = parse(pattern)
    counts = counts and "," not in toks   # grouped patterns have no fixed eighth-note grid
    step = 0.55  # cm between slots
    h = 0.75     # arrow height (cm)
    parts = [r"\begin{tikzpicture}[baseline=0pt, line width=0.9pt, >=Stealth]"]
    x = 0.0
    slot = 0
    for t in toks:
        if t == ",":
            x += step * 0.6
            continue
        if t == "|":
            # bar line midway between slots, with extra room; counting restarts
            parts.append(rf"\draw[line width=0.5pt] ({x - step / 4:.2f},-0.15) -- ({x - step / 4:.2f},{h + 0.15:.2f});")
            x += step / 2
            slot = 0
            continue
        if t == "D":
            parts.append(rf"\draw[->] ({x:.2f},{h:.2f}) -- ({x:.2f},0);")
        elif t == "U":
            parts.append(rf"\draw[->] ({x:.2f},0) -- ({x:.2f},{h:.2f});")
        elif t == "X":
            d = 0.16
            parts.append(rf"\draw ({x - d:.2f},{h / 2 - d:.2f}) -- ({x + d:.2f},{h / 2 + d:.2f}) "
                         rf"({x - d:.2f},{h / 2 + d:.2f}) -- ({x + d:.2f},{h / 2 - d:.2f});")
        else:  # rest
            parts.append(rf"\fill ({x:.2f},{h / 2:.2f}) circle (0.04);")
        if counts:
            parts.append(rf"\node[font=\scriptsize\sffamily, below] at ({x:.2f},-0.05) {{{_count_label(slot)}}};")
        x += step
        slot += 1
    parts.append(r"\end{tikzpicture}")
    return r"\LR{" + "\n".join(parts) + "}"
