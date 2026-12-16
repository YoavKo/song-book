"""One-time importer: the source songbook .docx -> draft .cho files (Hebrew tags).

Usage:
    python3 -m songbook.docx_import songs-book-2026-11.docx [out_dir]   (default out_dir: imported/)

The drafts need a manual review. Chord positions are guessed from the spacing of the
chord line above each lyric line. Anything the importer cannot classify is kept as a
`# raw:` comment line, so nothing from the docx is lost.

Docx conventions this handles:
- A song starts with its title, a few header lines (capo note "גשר N", performer),
  then credit lines: "מילים: ...", "לחן – ...", "ביצוע מקורי: ...", "מילים ולחן: ...".
- A chord line ("!Dm   !   Am") sits above its lyric line, in the same paragraph
  (joined by a line break) or in the next paragraph. "!" marks bars; ".", "…" are fillers;
  "2/4" marks a time change; chords may be glued ("FDm").
- "פזמון" on its own line labels a chorus.
- A typed strum pattern is a beat-count line ("1. 2. 3. 4") followed by a letters line
  ("D. *. K. DK"). It is kept as "# strum-raw:" until the letters are translated.
"""
from __future__ import annotations

import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .arrows import read_arrows
from .rtl import add_marks, strip_marks

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
A_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
R_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"

HEBREW = re.compile(r"[֐-׿]")
# Credit line: starts with a credit word (optionally combined: "מילים ולחן"), then ":" or a dash
CREDIT = re.compile(r"^(מילים|לחן|ביצוע|עיבוד)((\s*ו-?\s*|\s+)(מילים|לחן|ביצוע|מקורי|עיבוד))*\s*[:–\-]+\s*(.*)$")
CREDIT_KEYS = {"מילים": "מילים", "לחן": "לחן", "ביצוע": "ביצוע", "עיבוד": "עיבוד"}

# A chord token. Suffixes cover the names used in the docx (m, 7, maj7, sus, 4, 6, m7b5, 5+, ...).
CHORD_TOKEN = re.compile(
    r"[A-G](?:#|b)?"
    r"(?:maj|min|m|dim|aug|sus|add|M)?\d*"
    r"(?:(?:b|#|-)\d+|\+|sus\d?|add\d+|maj\d*)*"
    r"(?:\s?/\s?[A-G](?:#|b)?)?"
)
TIME_SIG = re.compile(r"(?<![\d/])[1-9]\s?/\s?[248](?![\d/])")   # also glued: "2/4B7", "Em 3 /4"
CHORD_NOISE = re.compile(r"[!.…()ֱֿ_|,;:]")   # bar marks, fillers, stray niqqud
LYRIC_NOISE = re.compile(r"[ֱֿ]")              # stray hataf-segol / rafe
PICKING = re.compile(r"^[!\s.\-()]*p[pima\s.\-]*[!\s.\-]*(x\s*\d+)?[!\s.()]*$", re.I)   # "pimi aimi"
REPEAT = re.compile(r"(?<![A-Za-z])(?:[xX]\s?\d|\d\s?[xX])(?![A-Za-z\d])")   # "X4", "2x"
REPEAT_ONLY = re.compile(r"^[\s!()]*(?:[xX]\s?\d|\d\s?[xX])[\s!()]*$")
TIME_ONLY = re.compile(r"^[\s!()]*(?:[1-9]\s?/\s?[248])[\s!()]*$")
MIN_CHORD_SHARE = 0.7     # share of non-space characters that must be chords
SECTION_CHORUS = re.compile(r"^פזמון\s*:?\s*(x\s*\d+|\d+\s*x)?$")
STRUM_COUNT = re.compile(r"^[\d.\s]+$")
STRUM_LETTERS = re.compile(r"^(?:\(?[DKTBUdktbu*]{1,3}\)?\.?\s*)+$")
SEPARATOR = re.compile(r"^[_\s.…]+$")


# ---------------------------------------------------------------- docx -> lines

def _para_text(p: ET.Element) -> str:
    """Text of one paragraph; skips nested textboxes and mc:Fallback duplicates."""
    out: list[str] = []

    def walk(el: ET.Element) -> None:
        for ch in el:
            if ch.tag == MC_FALLBACK or ch.tag == W + "txbxContent":
                continue
            if ch.tag == W + "t":
                out.append(ch.text or "")
            elif ch.tag == W + "tab":
                out.append("    ")
            elif ch.tag in (W + "br", W + "cr"):
                out.append("\n")
            else:
                walk(ch)

    walk(p)
    return "".join(out)


def _blips(el: ET.Element) -> list[str]:
    """Relationship ids of pictures in an element (skipping mc:Fallback copies)."""
    out = []
    for ch in el:
        if ch.tag == MC_FALLBACK:
            continue
        if ch.tag == A_BLIP and ch.get(R_EMBED):
            out.append(ch.get(R_EMBED))
        out.extend(_blips(ch))
    return out


def docx_lines(path: str | Path) -> list[str]:
    """All text lines of the document body, in reading order (tables and textboxes included)."""
    return read_docx(path)[0]


def read_docx(path: str | Path) -> tuple[list[str], list[tuple[int, str]]]:
    """Text lines in reading order, and pictures as (line index, media path in the zip)."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        try:
            rels_xml = z.read("word/_rels/document.xml.rels").decode("utf-8")
        except KeyError:
            rels_xml = ""
    rels = {m.group(1): m.group(2) for m in
            re.finditer(r'Id="(rId\d+)"[^>]*?Target="([^"]+)"', rels_xml)}
    lines: list[str] = []
    pictures: list[tuple[int, str]] = []

    def walk(el: ET.Element) -> None:
        for ch in el:
            if ch.tag == MC_FALLBACK:
                continue
            if ch.tag == W + "p":
                for rid in _blips(ch):
                    if rid in rels:
                        pictures.append((len(lines), "word/" + rels[rid]))
                lines.extend(_para_text(ch).split("\n"))
                # textboxes anchored in this paragraph come after it
                for tb in ch.iter(W + "txbxContent"):
                    walk(tb)
            else:
                walk(ch)

    walk(root.find(W + "body"))
    # the docx has invisible LRM/RLM marks inside chord lines; drop them
    return [strip_marks(l).rstrip() for l in lines], pictures


# ---------------------------------------------------------------- line classification

def chord_tokens(line: str) -> list[tuple[int, str]] | None:
    """If `line` is a chord line, return [(column, chord)]; else None.

    Tolerates a little junk (typos like "Dmm", "Bm 7"): the line counts as chords when
    at least MIN_CHORD_SHARE of its non-space characters are chord names.
    """
    line = LYRIC_NOISE.sub(" ", line)          # stray niqqud is not Hebrew text
    if not line.strip() or HEBREW.search(line):
        return None
    work = TIME_SIG.sub(lambda m: " " * len(m.group()), line)
    work = REPEAT.sub(lambda m: " " * len(m.group()), work)
    work = CHORD_NOISE.sub(" ", work)
    tokens = [(m.start(), re.sub(r"\s", "", m.group())) for m in CHORD_TOKEN.finditer(work)]
    if not tokens:
        return None
    chord_chars = sum(len(c) for _, c in tokens)
    total = len(re.sub(r"\s", "", work))
    if total == 0 or chord_chars / total < MIN_CHORD_SHARE:
        return None
    return tokens


def chord_junk(line: str) -> str:
    """What is left of a chord line after removing chords, time signatures and noise."""
    work = TIME_SIG.sub(" ", LYRIC_NOISE.sub(" ", line))
    work = REPEAT.sub(" ", work)
    work = CHORD_NOISE.sub(" ", work)
    work = CHORD_TOKEN.sub(" ", work)
    return re.sub(r"\s+", " ", work).strip()


def time_sigs(line: str) -> list[str]:
    return [re.sub(r"\s", "", t) for t in TIME_SIG.findall(line)]


def clean_lyric(line: str) -> str:
    line = LYRIC_NOISE.sub("", line)
    line = re.sub(r"_{2,}", "", line)          # "____" verse separators glued to lyrics
    return re.sub(r"\s+", " ", line).strip()


def merge_chords(tokens: list[tuple[int, str]], lyric: str) -> str:
    """Place chords into the lyric at the word nearest each chord's column."""
    if not lyric:
        return " ".join(f"[{c}]" for _, c in tokens)
    starts = [m.start() for m in re.finditer(r"\S+", lyric)] or [0]
    placed: list[tuple[int, str]] = []
    last = -1
    for col, chord in tokens:
        # nearest word start, never before the previous chord's word
        cands = [s for s in starts if s > last] or [len(lyric)]
        pos = min(cands, key=lambda s: abs(s - col))
        placed.append((pos, chord))
        last = pos
    out = lyric
    for pos, chord in reversed(placed):
        out = out[:pos] + f"[{chord}]" + out[pos:]
    return out


# ---------------------------------------------------------------- songs

@dataclass
class DraftSong:
    title: str
    header: list[str] = field(default_factory=list)     # lines between title and credits
    credits: dict[str, str] = field(default_factory=dict)
    body: list[str] = field(default_factory=list)       # raw lines after the credits
    index: int = 0
    start: int = 0                                      # line range of the song in the docx
    end: int = 0
    strums: list[str] = field(default_factory=list)     # patterns read from arrow pictures
    strum_notes: list[str] = field(default_factory=list)


CREDIT_WORDS = {"מילים": "מילים", "לחן": "לחן", "ביצוע": "ביצוע", "שירה": "ביצוע", "עיבוד": "עיבוד"}
_CW = r"(?:מילים|לחן|ביצוע|שירה|עיבוד|מקורי)"
# "לחן , מילים ושירה – X", "שירה לחן ומילים – X"
CREDIT_ANY = re.compile(rf"^((?:ו?-?{_CW}[\s,]*)+)[:–\-]+\s*(.*)$")
# "קובי אוז – שירה , מילים ולחן"
CREDIT_REV = re.compile(rf"^(.{{2,40}}?)\s*[:–\-]+\s*((?:ו?{_CW}[\s,]*)+)$")
# capo note: "גשר 3", "( גשר 3) שרים בלי גשר", "גשר (3)", "סתם -( גשר 3)"
CAPO = re.compile(r"גשר\s*[(\-]*\s*-?\d")


def is_credit(line: str) -> bool:
    return bool(CREDIT.match(line) or CREDIT_ANY.match(line) or CREDIT_REV.match(line))


def is_capo(line: str) -> bool:
    return bool(CAPO.search(line)) and len(line) <= 45


def capo_title(line: str) -> str:
    """Title text in front of a capo note ("סתם -( גשר 3)" -> "סתם"), or ""."""
    m = re.search(r"[\s(\-–]*(שרים\s+)?ב?גשר", line)
    head = line[: m.start()] if m else ""
    head = head.strip(" -–()")
    return head if len(HEBREW.findall(head)) >= 2 else ""


def header_like(line: str) -> bool:
    """Could be a title / performer line (not chords, strum, picking or a section label)."""
    return bool(
        line and HEBREW.search(line) and len(line) <= 50
        and chord_tokens(line) is None and not SECTION_CHORUS.match(line)
        and not STRUM_LETTERS.match(line) and not STRUM_COUNT.match(line)
    )


def title_like(line: str) -> bool:
    """Header lines with Latin letters, "!" or a section word are notes, not titles."""
    return header_like(line) and not re.search(r"[A-Za-z!]", line) and not line.startswith(("פזמון", "בית", "("))


def split_songs(lines: list[str]) -> list[DraftSong]:
    """Find songs by their header markers (credit and capo lines); the title sits above them."""
    stripped = [l.strip() for l in lines]
    marks = [i for i, l in enumerate(stripped) if l and (is_credit(l) or is_capo(l))]
    groups: list[list[int]] = []
    for i in marks:
        if groups and i - groups[-1][-1] <= 3:
            groups[-1].append(i)
        else:
            groups.append([i])

    heads: list[tuple[int, str, list[str]]] = []   # (start line, title, extra header lines)
    for g in groups:
        first = g[0]
        i = first - 1
        while i >= 0 and not stripped[i]:          # blank lines between title and markers
            i -= 1
        above: list[int] = []
        while i >= 0 and header_like(stripped[i]) and not (is_credit(stripped[i]) or is_capo(stripped[i])) \
                and len(above) < 2:
            above.insert(0, i)
            i -= 1
            if i >= 0 and not stripped[i]:          # a blank line ends the header
                break
        cands = [j for j in above if title_like(stripped[j])]
        if is_capo(stripped[first]) and capo_title(stripped[first]):
            # "צל עץ תמר ( גשר 3)": the title is in front of the capo note
            start = above[0] if above else first
            title = capo_title(stripped[first])
            extra = [stripped[j] for j in above]
        elif cands:
            start = above[0]
            title = stripped[cands[0]]
            extra = [stripped[j] for j in above if j != cands[0]]
        else:
            continue                                 # a capo note inside a song, not a new song
        extra += [stripped[j] for j in range(first, g[-1] + 1)
                  if stripped[j] and not is_credit(stripped[j])]
        heads.append((start, title, extra, g))

    songs: list[DraftSong] = []
    for n, (start, title, extra, g) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        song = DraftSong(title=title, index=n + 1, start=start, end=end)
        for j in g:
            if is_credit(stripped[j]):
                parse_credit(stripped[j], song.credits)
        song.header = [h for h in extra if h != title]
        body_start = g[-1] + 1
        # short name lines right after the markers (performer), before any chords
        k = body_start
        while k < end and k - body_start < 2 and header_like(stripped[k]) and len(stripped[k].split()) <= 4:
            nxt = stripped[k + 1] if k + 1 < len(stripped) else ""
            if nxt and chord_tokens(nxt) is None and not header_like(nxt):
                break
            if "ביצוע" not in song.credits:
                song.credits["ביצוע"] = stripped[k]
            else:
                song.header.append(stripped[k])
            k += 1
        song.body = lines[k:end]
        songs.append(song)
    return songs


def parse_credit(line: str, credits: dict[str, str]) -> None:
    """Fill credits from one credit line (several label orders are used in the docx)."""
    m = CREDIT.match(line) or CREDIT_ANY.match(line)
    if m:
        label, value = (line[: m.start(5)], m.group(5)) if m.re is CREDIT else (m.group(1), m.group(2))
    elif m := CREDIT_REV.match(line):
        value, label = m.group(1), m.group(2)
    elif m := re.match(rf"^((?:ו?{_CW}[\s,]*)+)(.+)$", line):    # "לחן דובי זלצר" (no separator)
        label, value = m.group(1), m.group(2)
    else:
        return
    # "לחן: וביצוע -בועז שרעבי": the label continues into the value
    if m3 := re.match(rf"^\s*((?:ו?{_CW}[\s,]*)+)[:–\-]+\s*", value):
        label, value = label + " " + m3.group(1), value[m3.end():]
    # "חיים חפר ,לחן דובי זלצר": a second credit inside the value
    m2 = re.search(rf"[,،]\s*(?=ו?{_CW}\b)", value)
    if m2:
        parse_credit(value[m2.end():], credits)
        value = value[: m2.start()]
    value = value.strip(" -–:,")
    for word, key in CREDIT_WORDS.items():
        if word in label and value:
            credits.setdefault(key, value)


# ---------------------------------------------------------------- song -> .cho

def song_to_cho(song: DraftSong) -> str:
    out = [
        f"# Imported from docx (song {song.index}). Review chord positions, sections and strum.",
        f"{{כותרת: {song.title}}}",
    ]
    for key in ("מילים", "לחן", "ביצוע"):
        if key in song.credits:
            out.append(f"{{{key}: {song.credits[key]}}}")
    if "עיבוד" in song.credits:
        out.append(f"{{הערה: עיבוד: {song.credits['עיבוד']}}}")
    for h in song.header:
        out.append(f"{{הערה: {h}}}")          # capo notes ("גשר 3"), performer, tempo...
    out.append("{שפה: עברית}")
    for pat in song.strums:
        out.append(f"{{פריטה: {pat}}}")
    out.extend(song.strum_notes)
    out.append("")
    out.extend(body_to_cho([l.strip() for l in song.body]))
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return add_marks(text)


def body_to_cho(lines: list[str]) -> list[str]:
    out: list[str] = []
    in_chorus = False
    chorus_seen = False
    i = 0
    n = len(lines)

    def end_chorus():
        nonlocal in_chorus
        if in_chorus:
            out.append("{סוף פזמון}")
            in_chorus = False

    while i < n:
        line = lines[i]
        nxt = lines[i + 1] if i + 1 < n else ""

        if not line or SEPARATOR.match(line):
            end_chorus()
            if out and out[-1] != "":
                out.append("")
            i += 1
            continue

        if SECTION_CHORUS.match(line):
            end_chorus()
            # the first label with lines under it opens the chorus; any later label
            # (or one with nothing under it) means "sing the chorus here"
            j = i + 1
            if not chorus_seen and j < n and lines[j] and not SECTION_CHORUS.match(lines[j]):
                out.append("{תחילת פזמון}")
                in_chorus = chorus_seen = True
            else:
                out.append("{פזמון}")
                if out[-2:-1] != [""]:
                    out.insert(len(out) - 1, "")
            i += 1
            continue

        if STRUM_COUNT.match(line) and re.search(r"\d.*\d", line) and STRUM_LETTERS.match(nxt):
            raw = [line, nxt]
            i += 2
            while i < n and STRUM_LETTERS.match(lines[i]):
                raw.append(lines[i])
                i += 1
            out.append("# strum-raw: " + " / ".join(re.sub(r"\s+", " ", r) for r in raw))
            continue

        if PICKING.match(line):
            out.append("{הערה: " + re.sub(r"\s+", " ", line.strip(" !.")) + "}")
            i += 1
            continue

        if REPEAT_ONLY.match(line):
            out.append("{הערה: " + re.sub(r"\s", "", line.strip(" !()")).lower() + "}")
            i += 1
            continue

        if TIME_ONLY.match(line):
            out.append("{הערה: " + time_sigs(line)[0] + "}")
            i += 1
            continue

        toks = chord_tokens(line)
        if toks is not None:
            for ts in time_sigs(line):
                out.append(f"{{הערה: {ts}}}")
            for rp in REPEAT.findall(line):
                out.append("{הערה: " + re.sub(r"\s", "", rp).lower() + "}")
            junk = chord_junk(line)
            if junk:
                out.append(f"# raw: {line}")
            lyric_next = nxt and chord_tokens(nxt) is None and not SECTION_CHORUS.match(nxt) \
                and not SEPARATOR.match(nxt) and HEBREW.search(nxt)
            if lyric_next:
                out.append(merge_chords(toks, clean_lyric(nxt)))
                i += 2
            else:
                out.append(merge_chords(toks, ""))
                i += 1
            continue

        if HEBREW.search(line):
            out.append(clean_lyric(line))
        else:
            out.append("# raw: " + line)
        i += 1

    end_chorus()
    while out and out[-1] == "":
        out.pop()
    return out


def slug(title: str) -> str:
    s = re.sub(r"\(.*?\)", "", title)
    s = re.sub(r"[^\w֐-׿]+", "-", s).strip("-")
    return s[:60] or "song"


def import_docx(docx: str | Path, out_dir: str | Path) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    lines, pictures = read_docx(docx)
    with zipfile.ZipFile(docx) as z:
        for song in split_songs(lines):
            add_picture_strums(song, pictures, z)
            path = out_dir / f"{song.index:03d}-{slug(song.title)}.cho"
            path.write_text(song_to_cho(song), encoding="utf-8")
            written.append(path)
    return written


def add_picture_strums(song: DraftSong, pictures: list[tuple[int, str]], z: zipfile.ZipFile) -> None:
    """Read strum arrows from the song's pictures into song.strums."""
    for line, media in pictures:
        if not song.start <= line < song.end:
            continue
        try:
            res = read_arrows(z.read(media))
        except Exception as e:                      # not an image Pillow can read
            song.strum_notes.append(f"# picture {media}: not read ({type(e).__name__})")
            continue
        if res.arrows < 2:
            continue
        song.strums.append(res.pattern)
        other = res.skipped + res.chevrons
        note = f"# strum from picture {media}"
        if other:
            note += f"; {other} other marks skipped (brackets, curves, V, text): check the picture"
        song.strum_notes.append(note)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    out = argv[1] if len(argv) > 1 else "imported"
    files = import_docx(argv[0], out)
    print(f"wrote {len(files)} songs to {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
