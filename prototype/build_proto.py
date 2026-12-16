"""Build prototype/proto.pdf from the song files in songs/ (parser -> LaTeX -> PDF).

Usage: python3 prototype/build_proto.py [songs_dir] [--columns 1|2|3] [--continuous]
       [--no-chords] [--no-diagrams] [--no-strum] [--lyrics-only]
       [--auto-columns [--long N] [--very-long N] | --fit-columns]
       [--page-numbers] [--index] [--out-dir DIR]
(default songs/; TEXMFHOME defaults to ./.texmf)
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from songbook.chords import SCHEME_SETUP, diagram_tex, tex_label  # noqa: E402
from songbook.model import Song  # noqa: E402
from songbook.parser import parse_dir  # noqa: E402
from songbook.strum import strum_tex  # noqa: E402

_SPECIAL = {c: "\\" + c for c in "&%$#_{}"}
_SPECIAL.update({"~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "\\": r"\textbackslash{}"})
LEADSHEETS_ENVS = {"verse", "chorus", "bridge", "intro", "interlude"}
LABELS = {"en": {"chorus-ref": "Chorus", "strum": "Strum:", "lyricist": "Lyrics", "composer": "Music",
                 "performer": "Performed by"},
          "he": {"chorus-ref": "פזמון", "strum": "פריטה:", "lyricist": "מילים", "composer": "לחן",
                 "performer": "ביצוע"}}


def esc(text: str) -> str:
    return "".join(_SPECIAL.get(c, c) for c in text)


_LATIN_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,/#!?'\"+\-]*[A-Za-z0-9.!?]|[A-Za-z]")


def ltr(text: str) -> str:
    """Escape text and keep Latin runs left-to-right (for Hebrew songs)."""
    out, pos = [], 0
    for m in _LATIN_RUN.finditer(text):
        out.append(esc(text[pos:m.start()]))
        out.append(r"\LR{" + esc(m.group()) + "}")
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


_HEBREW = re.compile(r"[\u0590-\u05FF]")


def line_tex(line, chords: bool = True) -> str | None:
    """LaTeX for one line; None when the line has nothing to show (see `chords`)."""
    if line.comment is not None:
        # without chords, Latin/number notes ("2/4", "pimi aimi", "x2") are music
        # instructions; notes with Hebrew ("חוזרים מההתחלה") stay
        if not chords and not _HEBREW.search(line.comment) and line.comment.isascii():
            return None
        return r"\textit{" + ltr(line.comment) + "}"
    if not chords:
        text = re.sub(r"\s+", " ", line.text).strip()
        return esc(text) if text else None      # chords-only lines disappear
    parts = []
    segs = line.segments
    for i, seg in enumerate(segs):
        if not seg.chord:
            parts.append(esc(seg.text))
        elif not seg.text.strip():
            # no text under the chord: "^{C} " (the space ends the chord's empty word;
            # leadsheets then reserves a small fixed width)
            parts.append("^{" + tex_label(seg.chord) + "} ")
        elif i + 1 < len(segs) and not re.search(r"\s", seg.text):
            # leadsheets takes the text up to the next space as the chord's word. When the
            # next chord starts inside this word ("[F]la[Dm]x"), end the word with a space
            # and let ^-{} remove that space again.
            parts.append("^-{" + tex_label(seg.chord) + "}" + esc(seg.text) + " ")
        else:
            parts.append("^{" + tex_label(seg.chord) + "}" + esc(seg.text))
    return "".join(parts)


def diagrams_tex(chords: list[str], full_row: int = 6, max_row: int = 10) -> str:
    """Chord diagrams in rows. Up to `full_row` chords keep full size; with more, the
    diagrams shrink so up to `max_row` share a row (more than that wrap to a new row)."""
    per = max(full_row, min(len(chords), max_row))
    scale = min(1.0, (full_row + 0.5) / per)
    width = f"{0.95 / per:.4f}\\linewidth"      # the spaces between boxes are break points
    boxes = [r"\parbox[t]{" + width + r"}{\centering\scalebox{" + f"{scale:.2f}" + "}{"
             + diagram_tex(c) + r"}\vspace{3mm}}" for c in chords]
    return r"\noindent " + "\n".join(boxes) + r"\par\medskip"


def song_tex(song: Song, columns: int = 1, page_break: bool = True, chords: bool = True,
             diagrams: bool = True, strum: bool = True, label: str | None = None) -> str:
    """LaTeX for one song. `columns` is the book default; {columns: N} in the song overrides it.

    chords / diagrams / strum: show chord names over the lyrics, chord diagrams, strum arrows.
    """
    lab = LABELS[song.lang]
    cols = int(song.meta.get("columns", columns))
    credits = r" \\ ".join(f"{lab[k]}: {ltr(song.meta[k])}" for k in ("lyricist", "composer", "performer")
                            if k in song.meta)
    out = ["\\begin{song}{title={%s}}" % esc(song.title)]
    if label:
        out.insert(0, f"\\label{{{label}}}")      # page number for the index
    if credits:
        out.append(r"{\small\itshape " + credits + r"\par}\medskip")
    if cols > 1:
        # bidi: Hebrew reads its columns right to left
        out.append(r"\RTLmulticolcolumns" if song.rtl else r"\LTRmulticolcolumns")
        out.append(f"\\begin{{multicols}}{{{cols}}}")
    for sec in song.sections:
        if sec.kind == "chorus-ref":
            out.append(r"\noindent\textit{(" + lab["chorus-ref"] + r")}\par\medskip")
            continue
        lines = [t for t in (line_tex(l, chords) for l in sec.lines) if t is not None]
        if not lines:
            continue
        env = sec.kind if sec.kind in LEADSHEETS_ENVS else "verse"
        out.append(f"\\begin{{{env}}}")
        out.append(" \\\\\n".join(lines))
        out.append(f"\\end{{{env}}}")
    if cols > 1:
        out.append(r"\end{multicols}")
    out.append(r"\end{song}")
    show_diagrams = diagrams and bool(song.chords)
    show_strum = strum and bool(song.strum)
    if show_diagrams or show_strum:
        # chord + strum block at the bottom of the song's last page, below a thin line;
        # a minipage keeps the line, diagrams and arrows together on one page
        out.append(r"\vfill" if page_break else r"\bigskip")
        out.append(r"\noindent\begin{minipage}{\linewidth}\rule{\linewidth}{0.4pt}\par\medskip")
        if show_diagrams:
            out.append(diagrams_tex(song.chords))
        for pat in (song.strum if strum else []):
            out.append(r"\noindent\hspace*{0.5cm}{\small\sffamily\bfseries " + lab["strum"] + r"}\quad "
                       + strum_tex(pat) + r"\par\medskip")
        out.append(r"\end{minipage}")
    if label:
        out.append(f"\\label{{{label}-end}}")    # last page of the song (for --fit-columns)
    out.append(r"\clearpage" if page_break else r"\bigskip")
    body = "\n".join(out) + "\n"
    return "\\begin{hebrew}\n" + body + "\\end{hebrew}\n" if song.rtl else body


def _sort_key(title: str) -> str:
    return re.sub(r"[^\w\u0590-\u05FF]+", "", title).casefold()


def index_tex(songs: list[Song]) -> str:
    """Alphabetical index: song name, performer, page. Hebrew and English songs listed apart."""
    out = []
    for rtl, heading in ((True, "תוכן עניינים"), (False, "Index")):
        group = sorted(((s, n) for n, s in enumerate(songs) if s.rtl == rtl), key=lambda x: _sort_key(x[0].title))
        if not group:
            continue
        rows = [r"\noindent " + esc(s.title)
                + (r"\ {\small\itshape -- " + ltr(s.meta["performer"]) + "}" if s.meta.get("performer") else "")
                + r"\dotfill\pageref{song:" + str(n) + r"}\par" for s, n in group]
        body = ("{\\centering\\Large\\bfseries " + heading + "\\par}\\bigskip\n"
                + (r"\RTLmulticolcolumns" if rtl else r"\LTRmulticolcolumns") + "\n"
                + "\\begin{multicols}{2}\n" + "\n".join(rows) + "\n\\end{multicols}\n\\clearpage\n")
        out.append("\\begin{hebrew}\n" + body + "\\end{hebrew}\n" if rtl else body)
    return "".join(out)


PREAMBLE = r"""\documentclass[12pt,oneside]{book}
\usepackage[a4paper,margin=2.5cm]{geometry}
\usepackage{fontspec}
\usepackage{polyglossia}
\setmainlanguage{english}
\setotherlanguage{hebrew}
\setmainfont{FreeSerif}
\setsansfont{FreeSans}
\setmonofont{FreeMono}
% FreeSans covers Hebrew + Latin and has an oblique (italic) shape
\newfontfamily\hebrewfont[Script=Hebrew]{FreeSans}
\newfontfamily\hebrewfontsf[Script=Hebrew]{FreeSans}
\newfontfamily\hebrewfonttt[Script=Hebrew]{FreeMono}
\usepackage{multicol}
\setlength{\columnsep}{1cm}
\usepackage{leadsheets}
\usepackage{guitarchordschemes}
\usetikzlibrary{arrows.meta}
% leadsheets 0.7 never declares this property (breaks on current LaTeX kernels)
\ExplSyntaxOn
\leadsheets_define_property:n {height}
% keep chord names left-to-right inside Hebrew songs (else "Dm6" prints as "6Dm")
\cs_set:Npn \leadsheets_chord_print:n #1 { \LR{\small\bfseries\sffamily #1} }
\ExplSyntaxOff
% disable-measuring: leadsheets would measure each song in a box, which multicols forbids
\setleadsheets{disable-measuring, chords/format=\small\bfseries\sffamily, verse/numbered=false,
  chorus/label-format=\small\itshape}
\DeclareTranslation{hebrew}{leadsheets/chorus}{פזמון}
\DeclareTranslation{hebrew}{leadsheets/verse}{בית}
\DeclareTranslation{hebrew}{leadsheets/bridge}{גשר}
@SCHEME@
\pagestyle{@PAGESTYLE@}
\begin{document}
"""

def book_tex(songs: list[Song], cols: list[int], opts, index: bool, labels: bool) -> str:
    tex = PREAMBLE.replace("@SCHEME@", SCHEME_SETUP).replace(
        "@PAGESTYLE@", "plain" if opts.page_numbers else "empty")
    if index:
        # index pages are numbered i, ii, ...; the first song is page 1
        tex += "\\frontmatter\n" + index_tex(songs) + "\\mainmatter\n"
    tex += "".join(song_tex(s, c, not opts.continuous, chords=not opts.no_chords,
                            diagrams=not opts.no_diagrams, strum=not opts.no_strum,
                            label=f"song:{n}" if labels else None)
                   for n, (s, c) in enumerate(zip(songs, cols)))
    return tex + "\\end{document}\n"


def run_xelatex(tex: str, out: Path, passes: int = 1, keep_aux: bool = False) -> int:
    out.mkdir(parents=True, exist_ok=True)
    (out / "proto.tex").write_text(tex, encoding="utf8")
    env = dict(os.environ, TEXMFHOME=os.environ.get("TEXMFHOME", str(ROOT / ".texmf")))
    # a stale .aux (e.g. from an interrupted build) can break the first pass
    (out / "proto.aux").unlink(missing_ok=True)
    for _ in range(passes):
        r = subprocess.run(["xelatex", "-interaction=nonstopmode", "proto.tex"], cwd=out, env=env,
                           capture_output=True, text=True)
        if r.returncode != 0:
            break
    if r.returncode != 0:
        (out / "proto.log").replace(out / "proto-failed.log")
    for ext in ("aux", "log", "out"):
        if not (keep_aux and ext == "aux"):
            (out / f"proto.{ext}").unlink(missing_ok=True)
    return r.returncode


_NEWLABEL = re.compile(r"\\newlabel\{song:(\d+)(-end)?\}\{\{[^{}]*\}\{(\d+)\}")


def song_pages(aux: Path) -> dict[int, int]:
    """Pages each song takes, from its start and end labels in a .aux file."""
    start, end = {}, {}
    for m in _NEWLABEL.finditer(aux.read_text(encoding="utf8", errors="replace")):
        (end if m.group(2) else start)[int(m.group(1))] = int(m.group(3))
    return {n: end[n] - start[n] + 1 for n in start if n in end}


def fit_columns(songs: list[Song], opts, out: Path) -> list[int]:
    """Lay the book out in 1, 2 and 3 columns; give each song the fewest columns that put it
    on one page, else the layout with the fewest pages. Songs with {columns: N} keep it."""
    from concurrent.futures import ThreadPoolExecutor

    def measure(c: int) -> dict[int, int]:
        d = out / f"fit-{c}col"
        if run_xelatex(book_tex(songs, [c] * len(songs), opts, False, True), d, keep_aux=True):
            print(f"warning: the {c}-column measuring build had LaTeX errors")
        return song_pages(d / "proto.aux")

    with ThreadPoolExecutor(3) as ex:
        pages = dict(zip((1, 2, 3), ex.map(measure, (1, 2, 3))))
    cols = []
    for n, song in enumerate(songs):
        if "columns" in song.meta:
            cols.append(int(song.meta["columns"]))
            continue
        options = [(pages[c].get(n, 99), c) for c in (1, 2, 3)]
        cols.append(min(options)[1])            # fewest pages, then fewest columns
    return cols


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Build prototype/proto.pdf from a songs folder")
    ap.add_argument("songs_dir", nargs="?", default=str(ROOT / "songs"))
    ap.add_argument("--columns", type=int, choices=(1, 2, 3), default=1,
                    help="lyrics columns for every song (a song's {columns: N} overrides it)")
    ap.add_argument("--continuous", action="store_true", help="no page break between songs")
    ap.add_argument("--no-chords", action="store_true", help="no chord names over the lyrics")
    ap.add_argument("--no-diagrams", action="store_true", help="no chord diagrams")
    ap.add_argument("--no-strum", action="store_true", help="no strum arrows")
    ap.add_argument("--lyrics-only", action="store_true",
                    help="lyrics only: same as --no-chords --no-diagrams --no-strum")
    ap.add_argument("--auto-columns", action="store_true",
                    help="pick columns by song length: over --long lines 2, over --very-long 3 "
                         "(a song's {columns: N} still wins)")
    ap.add_argument("--long", type=int, default=24, help="lyric lines above which a song gets 2 columns")
    ap.add_argument("--very-long", type=int, default=48, help="lyric lines above which a song gets 3 columns")
    ap.add_argument("--fit-columns", action="store_true",
                    help="measure each song in 1, 2 and 3 columns and use the fewest columns that "
                         "fit it on one page (slower: three extra LaTeX runs)")
    ap.add_argument("--page-numbers", action="store_true", help="page number at the bottom of each page")
    ap.add_argument("--index", action="store_true",
                    help="index at the start: song name, performer, page (implies --page-numbers)")
    ap.add_argument("--out-dir", default=str(ROOT / "prototype"),
                    help="folder for proto.tex / proto.pdf (default prototype/)")
    args = ap.parse_args()
    if args.lyrics_only:
        args.no_chords = args.no_diagrams = args.no_strum = True
    if args.index:
        args.page_numbers = True
    if args.fit_columns and args.continuous:
        ap.error("--fit-columns needs a page break between songs (drop --continuous)")
    out = Path(args.out_dir)
    songs = parse_dir(args.songs_dir)
    for song in songs:
        for w in song.warnings:
            print("warning:", w)

    if args.fit_columns:
        cols = fit_columns(songs, args, out)
        print("columns:", ", ".join(f"{c}: {cols.count(c)} songs" for c in (1, 2, 3)))
    elif args.auto_columns:
        cols = []
        for song in songs:
            n = sum(len(sec.lines) for sec in song.sections if sec.kind != "chorus-ref")
            cols.append(3 if n > args.very_long else 2 if n > args.long else 1)
    else:
        cols = [args.columns] * len(songs)

    rc = run_xelatex(book_tex(songs, cols, args, args.index, args.index), out,
                     passes=2 if args.index else 1)    # the index needs a second pass
    print(("OK " if rc == 0 else "FAILED ") + str(out / "proto.pdf"))
    sys.exit(rc)
