"""Build prototype/proto.pdf from the song files in songs/ (parser -> LaTeX -> PDF).

Usage: python3 prototype/build_proto.py [songs_dir] [--columns 1|2|3] [--continuous]
       [--no-chords] [--no-diagrams] [--no-strum] [--lyrics-only]
       [--auto-columns [--long N] [--very-long N]] [--page-numbers] [--index] [--out-dir DIR]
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
        # chord + strum block at the bottom of the song's last page, below a thin line
        out.append(r"\vfill" if page_break else r"\bigskip")
        out.append(r"\noindent\rule{\linewidth}{0.4pt}\par\medskip")
    if show_diagrams:
        boxes = "\n".join(r"\parbox[t]{2.4cm}{\centering " + diagram_tex(c) + r"\vspace{4mm}}"
                          for c in song.chords)
        out.append(r"\noindent\hspace*{0.5cm}" + boxes + r"\par\medskip")
    for pat in (song.strum if strum else []):
        out.append(r"\noindent\hspace*{0.5cm}{\small\sffamily\bfseries " + lab["strum"] + r"}\quad "
                   + strum_tex(pat) + r"\par\medskip")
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

if __name__ == "__main__":
    out = ROOT / "prototype"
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
    ap.add_argument("--page-numbers", action="store_true", help="page number at the bottom of each page")
    ap.add_argument("--index", action="store_true",
                    help="index at the start: song name, performer, page (implies --page-numbers)")
    ap.add_argument("--out-dir", default=str(ROOT / "prototype"),
                    help="folder for proto.tex / proto.pdf (default prototype/)")
    args = ap.parse_args()
    if args.lyrics_only:
        args.no_chords = args.no_diagrams = args.no_strum = True
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    songs = parse_dir(args.songs_dir)
    for song in songs:
        for w in song.warnings:
            print("warning:", w)
    if args.index:
        args.page_numbers = True

    def song_columns(song: Song) -> int:
        """Book default, or by length with --auto-columns (song tags override both in song_tex)."""
        if not args.auto_columns:
            return args.columns
        n = sum(len(sec.lines) for sec in song.sections if sec.kind != "chorus-ref")
        return 3 if n > args.very_long else 2 if n > args.long else 1

    tex = PREAMBLE.replace("@SCHEME@", SCHEME_SETUP).replace("@PAGESTYLE@", "plain" if args.page_numbers else "empty")
    if args.index:
        # index pages are numbered i, ii, ...; the first song is page 1
        tex += "\\frontmatter\n" + index_tex(songs) + "\\mainmatter\n"
    tex += "".join(song_tex(s, song_columns(s), not args.continuous, chords=not args.no_chords,
                            diagrams=not args.no_diagrams, strum=not args.no_strum,
                            label=f"song:{n}" if args.index else None)
                   for n, s in enumerate(songs))
    tex += "\\end{document}\n"
    (out / "proto.tex").write_text(tex, encoding="utf8")
    env = dict(os.environ, TEXMFHOME=os.environ.get("TEXMFHOME", str(ROOT / ".texmf")))
    # a stale .aux (e.g. from an interrupted build) can break the first pass
    (out / "proto.aux").unlink(missing_ok=True)
    for _ in range(2 if args.index else 1):     # the index needs a second pass for page numbers
        r = subprocess.run(["xelatex", "-interaction=nonstopmode", "proto.tex"], cwd=out, env=env,
                           capture_output=True, text=True)
        if r.returncode != 0:
            break
    if r.returncode != 0:
        (out / "proto.log").replace(out / "proto-failed.log")
    for ext in ("aux", "log", "out"):
        (out / f"proto.{ext}").unlink(missing_ok=True)
    print(("OK " if r.returncode == 0 else "FAILED ") + str(out / "proto.pdf"))
    sys.exit(r.returncode)
