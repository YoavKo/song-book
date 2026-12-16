"""Build prototype/proto.pdf from the song files in songs/ (parser -> LaTeX -> PDF).

Usage: python3 prototype/build_proto.py [songs_dir] [--columns 1|2|3] [--continuous]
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


def line_tex(line) -> str:
    if line.comment is not None:
        return r"\textit{" + ltr(line.comment) + "}"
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


def song_tex(song: Song, columns: int = 1, page_break: bool = True) -> str:
    """LaTeX for one song. `columns` is the book default; {columns: N} in the song overrides it."""
    lab = LABELS[song.lang]
    cols = int(song.meta.get("columns", columns))
    credits = r" \\ ".join(f"{lab[k]}: {ltr(song.meta[k])}" for k in ("lyricist", "composer", "performer")
                            if k in song.meta)
    out = ["\\begin{song}{title={%s}}" % esc(song.title)]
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
        env = sec.kind if sec.kind in LEADSHEETS_ENVS else "verse"
        out.append(f"\\begin{{{env}}}")
        out.append(" \\\\\n".join(line_tex(l) for l in sec.lines))
        out.append(f"\\end{{{env}}}")
    if cols > 1:
        out.append(r"\end{multicols}")
    out.append(r"\end{song}")
    diagrams = "\n".join(r"\parbox[t]{2.4cm}{\centering " + diagram_tex(c) + r"\vspace{4mm}}"
                          for c in song.chords)
    out.append(r"\noindent\hspace*{0.5cm}" + diagrams + r"\par\medskip")
    for pat in song.strum:
        out.append(r"\noindent\hspace*{0.5cm}{\small\sffamily\bfseries " + lab["strum"] + r"}\quad "
                   + strum_tex(pat) + r"\par\medskip")
    out.append(r"\clearpage" if page_break else r"\bigskip")
    body = "\n".join(out) + "\n"
    return "\\begin{hebrew}\n" + body + "\\end{hebrew}\n" if song.rtl else body


PREAMBLE = r"""\documentclass[12pt]{book}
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
\pagestyle{empty}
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
    args = ap.parse_args()
    songs = parse_dir(args.songs_dir)
    for song in songs:
        for w in song.warnings:
            print("warning:", w)
    tex = PREAMBLE.replace("@SCHEME@", SCHEME_SETUP) + "".join(song_tex(s, args.columns, not args.continuous) for s in songs) + "\\end{document}\n"
    (out / "proto.tex").write_text(tex, encoding="utf8")
    env = dict(os.environ, TEXMFHOME=os.environ.get("TEXMFHOME", str(ROOT / ".texmf")))
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "proto.tex"], cwd=out, env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        (out / "proto.log").replace(out / "proto-failed.log")
    for ext in ("aux", "log", "out"):
        (out / f"proto.{ext}").unlink(missing_ok=True)
    print(("OK " if r.returncode == 0 else "FAILED ") + str(out / "proto.pdf"))
    sys.exit(r.returncode)
