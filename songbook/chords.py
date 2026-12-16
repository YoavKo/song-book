"""Guitar chord shapes and LaTeX (guitarchordschemes) diagram generation.

A shape is a tuple of 6 ints, low E string -> high e string.
-1 = muted, 0 = open, n>0 = fret n. (Movable templates use None for muted.)
"""
from __future__ import annotations

import re

NOTE_PC = {
    "C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11,
}
_ACC = {"#": 1, "b": -1}

# Open / common shapes that look better than a barre chord.
OPEN_SHAPES: dict[str, str] = {
    "C": "x32010", "D": "xx0232", "E": "022100", "G": "320003", "A": "x02220",
    "Am": "x02210", "Dm": "xx0231", "Em": "022000",
    "A7": "x02020", "B7": "x21202", "C7": "x32310", "D7": "xx0212",
    "E7": "020100", "G7": "320001",
    "Am7": "x02010", "Dm7": "xx0211", "Em7": "020000", "Bm7": "x20202",
    "Cmaj7": "x32000", "Dmaj7": "xx0222", "Fmaj7": "xx3210", "Gmaj7": "320002",
    "Amaj7": "x02120",
    "Asus2": "x02200", "Asus4": "x02230", "Dsus2": "xx0230", "Dsus4": "xx0233",
    "Esus4": "022200",
    "Dm6": "xx0201", "Am6": "x02212", "Em6": "022020", "E7sus4": "020200",
    "G6": "320000", "E6": "022120", "D9": "x5455x",
    "F": "133211", "Bm": "x24432", "B": "x24442",
    "Bm7b5": "x2323x", "F#m7b5": "2x221x",
}

X = None  # muted string in a movable shape

# Movable shapes: offsets relative to the root fret, low E -> high e.
# E-shape: root on the 6th string; A-shape: root on the 5th string.
_E = {
    "": (0, 2, 2, 1, 0, 0), "m": (0, 2, 2, 0, 0, 0), "7": (0, 2, 0, 1, 0, 0),
    "m7": (0, 2, 0, 0, 0, 0), "maj7": (0, 2, 1, 1, 0, 0),
    "sus4": (0, 2, 2, 2, 0, 0), "6": (0, 2, 2, 1, 2, 0), "m6": (0, 2, 2, 0, 2, 0),
    "dim": (0, 1, 2, 0, 2, 0), "aug": (0, 3, 2, 1, 1, 0), "5": (0, 2, 2, X, X, X),
}
_A = {
    "": (X, 0, 2, 2, 2, 0), "m": (X, 0, 2, 2, 1, 0), "7": (X, 0, 2, 0, 2, 0),
    "m7": (X, 0, 2, 0, 1, 0), "maj7": (X, 0, 2, 1, 2, 0),
    "sus4": (X, 0, 2, 2, 3, 0), "sus2": (X, 0, 2, 2, 0, 0),
    "6": (X, 0, 2, 2, 2, 2), "m6": (X, 0, 2, 2, 1, 2),
    "9": (X, 0, -1, 0, 0, 0), "m7b5": (X, 0, 1, 0, 1, X),
    "dim": (X, 0, 1, 2, 1, 2), "aug": (X, 0, 3, 2, 2, 1), "5": (X, 0, 2, 2, X, X),
}

_ALIASES = {"E4": "Esus4", "A4": "Asus4", "D4": "Dsus4"}
# Chord-quality spellings -> canonical quality. "0" / "°" is the diminished sign;
# dim chords are drawn with the full diminished-7th shape, as songbooks usually do.
_QUAL_ALIASES = {
    "min": "m", "M7": "maj7", "4": "sus4", "sus": "sus4",
    "0": "dim", "°": "dim", "dim7": "dim", "07": "dim", "o": "dim",
    "+": "aug", "5+": "aug", "aug5": "aug", "m7-5": "m7b5", "ø": "m7b5",
}


def _parse(name: str) -> tuple[int, str]:
    m = re.fullmatch(r"([A-G])([#b]?)(.*)", name)
    if not m:
        raise ValueError(f"cannot parse chord {name!r}")
    root, acc, qual = m.groups()
    pc = (NOTE_PC[root] + _ACC.get(acc, 0)) % 12
    return pc, qual


def _shift(shape: tuple, fret: int) -> tuple[int, ...] | None:
    """Move a shape to a root fret; None if it would need a fret below 0."""
    if any(f is not None and f + fret < 0 for f in shape):
        fret += 12
    return tuple(-1 if f is None else f + fret for f in shape)


def _parse_open(s: str) -> tuple[int, ...]:
    return tuple(-1 if c == "x" else int(c) for c in s)


def shape_for(name: str) -> tuple[int, ...] | None:
    """Return the 6-string shape (-1 muted, 0 open, n fret) for a chord name, or None.

    Slash chords (G/B) use the shape of the part before the slash.
    """
    name = name.split("/")[0]
    name = _ALIASES.get(name, name)
    if name in OPEN_SHAPES:
        return _parse_open(OPEN_SHAPES[name])
    try:
        pc, qual = _parse(name)
    except ValueError:
        return None
    qual = _QUAL_ALIASES.get(qual, qual)
    canon = (name[:2] if len(name) > 1 and name[1] in "#b" else name[0]) + qual
    if canon in OPEN_SHAPES:
        return _parse_open(OPEN_SHAPES[canon])
    cands = []
    if qual in _E:
        cands.append(_shift(_E[qual], (pc - NOTE_PC["E"]) % 12))
    if qual in _A:
        cands.append(_shift(_A[qual], (pc - NOTE_PC["A"]) % 12))
    if not cands:
        return None
    # prefer the shape that sits lowest on the neck
    return min(cands, key=lambda s: max(s))


SCHEME_SETUP = (
    r"\setchordscheme{name-format=\sffamily\bfseries, name-distance=1mm, "
    r"strings=6, chord-frets=4, tuning={,,,,,}, finger-radius=.36, "
    r"x-unit=3mm, y-unit=3.4mm, rotate=-90, restrict-bounding-box}"
)


def tex_label(name: str) -> str:
    """Chord name as TeX: F#m -> F$\\sharp$m, Bb -> B$\\flat$ (also after a slash)."""
    def one(part: str) -> str:
        m = re.fullmatch(r"([A-G])([#b])(.*)", part)
        if not m:
            return part
        r, a, rest = m.groups()
        sym = r"\ensuremath{\sharp}" if a == "#" else r"\ensuremath{\flat}"
        return r + sym + rest
    return "/".join(one(p) for p in name.split("/"))


def diagram_tex(name: str) -> str:
    """LaTeX for one chord diagram, or just the chord name if unknown."""
    shape = shape_for(name)
    label = tex_label(name)
    if shape is None:
        return rf"\chordscheme[name={{{label}}}]"
    fretted = [f for f in shape if f > 0]
    base = 1
    if fretted and max(fretted) > 4:
        base = min(fretted)
    rel = lambda f: f - base + 1  # noqa: E731
    strings = list(enumerate(shape))  # index 0 = low E = string 6
    string_no = lambda i: 6 - i  # noqa: E731

    barre = None
    if fretted:
        b = min(fretted)
        idx = [i for i, f in strings if f == b]
        if len(idx) >= 2:
            lo, hi = min(idx), max(idx)
            # a real barre ends on the high e string, covers 4+ strings, nothing inside is open
            if hi == 5 and hi - lo >= 3 and all(shape[i] >= b for i in range(lo, hi + 1)):
                barre = (b, lo, hi)

    ring = [string_no(i) for i, f in strings if f == 0]
    mute = [string_no(i) for i, f in strings if f == -1]
    fingers = []
    for i, f in strings:
        if f <= 0:
            continue
        if barre and f == barre[0] and barre[1] <= i <= barre[2]:
            continue
        fingers.append(f"{rel(f)}/{string_no(i)}")

    opts = [f"name={{{label}}}"]
    if base > 1:
        opts.append(f"position={base}")
    if ring:
        opts.append("ring={" + ",".join(map(str, ring)) + "}")
    if mute:
        opts.append("mute={" + ",".join(map(str, mute)) + "}")
    if fingers:
        opts.append("finger={" + ",".join(fingers) + "}")
    if barre:
        b, lo, hi = barre
        opts.append(f"barre={{{rel(b)}/{string_no(hi)}-{string_no(lo)}:1}}")
    return r"\chordscheme[" + ", ".join(opts) + "]"


def chords_in(text: str) -> list[str]:
    """Distinct chord names in order of first appearance, from `[Am]` markers."""
    seen: dict[str, None] = {}
    for m in re.finditer(r"\[([^\]]+)\]", text):
        seen.setdefault(m.group(1), None)
    return list(seen)
