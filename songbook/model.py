"""Song data model, produced by the parser and consumed by the renderer."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Segment:
    """A piece of lyric text, optionally with the chord that starts on it."""
    chord: str | None
    text: str


@dataclass
class Line:
    """One lyric line (list of segments) or a comment line shown in the book."""
    segments: list[Segment] = field(default_factory=list)
    comment: str | None = None

    @property
    def text(self) -> str:
        return "".join(s.text for s in self.segments)

    @property
    def chords(self) -> list[str]:
        return [s.chord for s in self.segments if s.chord]


@dataclass
class Section:
    """A block of lines: verse, chorus, bridge, intro, ... or a chorus repeat."""
    kind: str                      # verse | chorus | bridge | intro | outro | ... | chorus-ref
    label: str | None = None       # e.g. "Chorus 2"
    lines: list[Line] = field(default_factory=list)


@dataclass
class Song:
    title: str
    lang: str = "en"                                    # "he" or "en"
    meta: dict[str, str] = field(default_factory=dict)  # lyricist, composer, performer, key, capo, ...
    strum: list[str] = field(default_factory=list)      # one or more {strum: ...} patterns
    sections: list[Section] = field(default_factory=list)
    source: Path | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def rtl(self) -> bool:
        return self.lang == "he"

    @property
    def chords(self) -> list[str]:
        """Distinct chords in order of first appearance."""
        seen: dict[str, None] = {}
        for sec in self.sections:
            for line in sec.lines:
                for c in line.chords:
                    seen.setdefault(c, None)
        return list(seen)
