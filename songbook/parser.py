"""Parser for ChordPro-style song files (.cho).

Supported:
    {title: ...} / {t: ...}            required
    {subtitle: ...} / {st: ...}
    {lyricist: ...} {composer: ...} {performer: ...} (alias {artist: ...})
    {key: ...} {capo: ...} {tempo: ...} {time: ...}
    {columns: 1|2|3}                  lyrics in columns (overrides the book default)
    {image_desc: ...}                 English description for the slide image generator
    {image: path}                     approved slide image (relative to the song file); slides only
    {lang: he|en}                     default: detected from the lyrics
    {strum: D - D U ...}              may appear more than once
    {start_of_verse[: label]} ... {end_of_verse}     also sov/eov
    {start_of_chorus} / soc, eoc; {start_of_bridge} / sob, eob
    {start_of_<anything>} ... {end_of_<anything>}   e.g. intro, outro
    {chorus[: label]}                 "repeat the chorus" marker
    {comment: ...} / {c: ...}         note printed in the book
    # ...                             file comment, ignored
    [Am]lyrics                        chord placed on the following text

Hebrew directive names work too (spaces or underscores):
    {כותרת} {תת כותרת} {מילים} {לחן} {ביצוע} / {ביצוע מקורי} {סולם} {קאפו}
    {טמפו} {משקל} {שפה: עברית|אנגלית} {פריטה} {הערה} {עמודות: 2}
    {תיאור תמונה} {תמונה}
    {תחילת בית} ... {סוף בית}   and the same for פזמון, גשר, פתיחה, סיום, מעבר
    {פזמון}                     "repeat the chorus" marker

Lines outside a section form implicit verses; a blank line ends an implicit verse.
"""
from __future__ import annotations

import re
from pathlib import Path

from .chords import shape_for
from .model import Line, Section, Segment, Song
from .rtl import strip_marks
from .strum import parse as parse_strum

SONG_SUFFIXES = {".cho", ".chordpro", ".crd"}

_DIRECTIVE = re.compile(r"^\{\s*([^:{}]+?)\s*(?::\s*(.*?))?\s*\}$")
_CHORD = re.compile(r"\[([^\]]*)\]")
_HEBREW = re.compile(r"[֐-׿]")

_ALIASES = {
    "t": "title", "st": "subtitle", "artist": "performer", "c": "comment",
    "sov": "start_of_verse", "eov": "end_of_verse",
    "soc": "start_of_chorus", "eoc": "end_of_chorus",
    "sob": "start_of_bridge", "eob": "end_of_bridge",
}
# Hebrew section names -> ChordPro section kinds
HE_SECTIONS = {"בית": "verse", "פזמון": "chorus", "גשר": "bridge", "פתיחה": "intro",
               "סיום": "outro", "מעבר": "interlude"}
# Hebrew directive names -> ChordPro names
HE_DIRECTIVES = {
    "כותרת": "title", "שם": "title", "תת_כותרת": "subtitle",
    "מילים": "lyricist", "לחן": "composer", "ביצוע": "performer", "ביצוע_מקורי": "performer",
    "סולם": "key", "קאפו": "capo", "טמפו": "tempo", "משקל": "time",
    "שפה": "lang", "פריטה": "strum", "הערה": "comment", "עמודות": "columns",
    "תיאור_תמונה": "image_desc", "תמונה": "image",
    "פזמון": "chorus",
    **{f"תחילת_{he}": f"start_of_{en}" for he, en in HE_SECTIONS.items()},
    **{f"סוף_{he}": f"end_of_{en}" for he, en in HE_SECTIONS.items()},
}
HE_LANG_VALUES = {"עברית": "he", "אנגלית": "en"}


def _directive_name(raw: str) -> str:
    """Normalize a directive name: Hebrew or English, spaces/underscores/hyphens alike."""
    key = re.sub(r"[\s\-_]+", "_", raw.strip()).lower()
    key = HE_DIRECTIVES.get(key, key)
    return _ALIASES.get(key, key)


_META = {"subtitle", "lyricist", "composer", "performer", "key", "capo", "tempo", "time", "columns",
         "image_desc", "image"}


class ParseError(ValueError):
    def __init__(self, source: str, lineno: int, msg: str):
        super().__init__(f"{source}:{lineno}: {msg}")
        self.source, self.lineno, self.msg = source, lineno, msg


def parse_line(text: str) -> Line:
    """`[Am]hello [F]world` -> segments [(Am, 'hello '), (F, 'world')]."""
    segments: list[Segment] = []
    pos = 0
    chord: str | None = None
    for m in _CHORD.finditer(text):
        if m.start() > pos or chord is not None:
            segments.append(Segment(chord, text[pos:m.start()]))
        chord = m.group(1).strip() or None
        pos = m.end()
    if pos < len(text) or chord is not None:
        segments.append(Segment(chord, text[pos:]))
    return Line(segments=segments)


def parse_song(text: str, source: str | Path = "<string>") -> Song:
    src = str(source)
    meta: dict[str, str] = {}
    strum: list[str] = []
    sections: list[Section] = []
    warnings: list[str] = []
    title: str | None = None
    lang: str | None = None
    current: Section | None = None     # open section
    explicit = False                   # opened by {start_of_...}
    open_line = 0

    def close_implicit():
        nonlocal current
        if current is not None and not explicit:
            current = None

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = strip_marks(raw).rstrip()
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if not stripped:
            close_implicit()
            continue

        m = _DIRECTIVE.match(stripped)
        if m:
            name = _directive_name(m.group(1))
            value = (m.group(2) or "").strip()

            if name == "title":
                title = value
            elif name == "lang":
                value = HE_LANG_VALUES.get(value, value)
                if value not in ("he", "en"):
                    raise ParseError(src, lineno, f"lang must be 'he' or 'en', got {value!r}")
                lang = value
            elif name == "strum":
                try:
                    parse_strum(value)
                except ValueError as e:
                    raise ParseError(src, lineno, str(e)) from None
                strum.append(value)
            elif name == "columns":
                if value not in ("1", "2", "3"):
                    raise ParseError(src, lineno, f"columns must be 1, 2 or 3, got {value!r}")
                meta[name] = value
            elif name in _META:
                meta[name] = value
            elif name.startswith("start_of_"):
                if explicit:
                    raise ParseError(src, lineno, f"{{{name}}} inside an open {{start_of_{current.kind}}} "
                                                  f"(opened on line {open_line})")
                current = Section(kind=name[len("start_of_"):], label=value or None)
                sections.append(current)
                explicit, open_line = True, lineno
            elif name.startswith("end_of_"):
                kind = name[len("end_of_"):]
                if not explicit:
                    raise ParseError(src, lineno, f"{{{name}}} without a matching {{start_of_{kind}}}")
                if current.kind != kind:
                    raise ParseError(src, lineno, f"{{{name}}} closes {{start_of_{current.kind}}} "
                                                  f"from line {open_line}")
                current, explicit = None, False
            elif name == "chorus":
                close_implicit()
                if explicit:
                    raise ParseError(src, lineno, "{chorus} inside an open section")
                sections.append(Section(kind="chorus-ref", label=value or None))
            elif name == "comment":
                if current is None:
                    current = Section(kind="verse")
                    sections.append(current)
                current.lines.append(Line(comment=value))
            else:
                meta[name] = value
                warnings.append(f"{src}:{lineno}: unknown directive {{{name}}} kept as metadata")
            continue

        if stripped.startswith("{"):
            raise ParseError(src, lineno, f"malformed directive: {stripped}")

        if current is None:
            current = Section(kind="verse")
            sections.append(current)
        current.lines.append(parse_line(stripped))

    if explicit:
        raise ParseError(src, open_line, f"{{start_of_{current.kind}}} is never closed")
    if not title:
        raise ParseError(src, 1, "missing {title: ...}")

    if lang is None:
        lang = "he" if _HEBREW.search(title + text) else "en"

    song = Song(title=title, lang=lang, meta=meta, strum=strum, sections=sections,
                source=Path(source) if src != "<string>" else None, warnings=warnings)
    for c in song.chords:
        if shape_for(c) is None:
            song.warnings.append(f"{src}: no guitar diagram for chord {c!r} (name only)")
    return song


def parse_file(path: str | Path) -> Song:
    path = Path(path)
    return parse_song(path.read_text(encoding="utf-8-sig"), path)


def parse_dir(directory: str | Path) -> list[Song]:
    """Parse every song file in a directory (sorted by file name)."""
    directory = Path(directory)
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    files = sorted(p for p in directory.iterdir() if p.suffix.lower() in SONG_SUFFIXES)
    return [parse_file(p) for p in files]
