"""Right-to-left display helpers for editing Hebrew song files.

A Hebrew lyric line that starts with a chord, e.g. `[Dm]עורו אחים`, begins with a
Latin letter, so text editors show it left-to-right and the Hebrew words look out
of order. An invisible RIGHT-TO-LEFT MARK (U+200F) at the start of the line makes
the editor show it right-to-left. The parser ignores these marks.

Usage (adds marks in place to every Hebrew line of the given files / directories):
    python3 -m songbook.rtl songs/
    python3 -m songbook.rtl --remove songs/song.cho
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RLM = "‏"
# LRM, RLM, ALM, embeddings/overrides, isolates
BIDI_MARKS = re.compile("[‎‏؜‪-‮⁦-⁩]")
_HEBREW = re.compile(r"[֐-׿]")


def strip_marks(text: str) -> str:
    return BIDI_MARKS.sub("", text)


def add_marks(text: str) -> str:
    """Put one RLM at the start of every line that contains Hebrew (idempotent)."""
    out = []
    for line in strip_marks(text).split("\n"):
        out.append(RLM + line if _HEBREW.search(line) else line)
    return "\n".join(out)


def _files(args: list[str]) -> list[Path]:
    from .parser import SONG_SUFFIXES
    files: list[Path] = []
    for a in args:
        p = Path(a)
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in SONG_SUFFIXES)
        else:
            files.append(p)
    return files


def main(argv: list[str]) -> int:
    remove = "--remove" in argv
    args = [a for a in argv if a != "--remove"]
    if not args:
        print(__doc__)
        return 2
    for f in _files(args):
        old = f.read_text(encoding="utf-8-sig")
        new = strip_marks(old) if remove else add_marks(old)
        if new != old:
            f.write_text(new, encoding="utf-8")
            print(("removed marks: " if remove else "added marks: ") + str(f))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
