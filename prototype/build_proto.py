"""Build prototype/proto.pdf from the song files in songs/ (parser -> LaTeX -> PDF).

Usage: python3 prototype/build_proto.py   (TEXMFHOME defaults to ./.texmf)
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from songbook.chords import SCHEME_SETUP, diagram_tex  # noqa: E402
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


def line_tex(line) -> str:
    if line.comment is not None:
        return r"\textit{" + esc(line.comment) + "}"
    return "".join(("^{" + esc(seg.chord) + "}" if seg.chord else "") + esc(seg.text) for seg in line.segments)


def song_tex(song: Song) -> str:
    lab = LABELS[song.lang]
    credits = r" \\ ".join(f"{lab[k]}: {esc(song.meta[k])}" for k in ("lyricist", "composer", "performer")
                            if k in song.meta)
    out = ["\\begin{song}{title={%s}}" % esc(song.title)]
    if credits:
        out.append(r"{\small\itshape " + credits + r"\par}\medskip")
    for sec in song.sections:
        if sec.kind == "chorus-ref":
            out.append(r"\noindent\textit{(" + lab["chorus-ref"] + r")}\par\medskip")
            continue
        env = sec.kind if sec.kind in LEADSHEETS_ENVS else "verse"
        out.append(f"\\begin{{{env}}}")
        out.append(" \\\\\n".join(line_tex(l) for l in sec.lines))
        out.append(f"\\end{{{env}}}")
    out.append(r"\end{song}")
    diagrams = "\n".join(r"\parbox[t]{2.4cm}{\centering " + diagram_tex(c) + r"\vspace{4mm}}"
                          for c in song.chords)
    out.append(r"\noindent\hspace*{0.5cm}" + diagrams + r"\par\medskip")
    for pat in song.strum:
        out.append(r"\noindent\hspace*{0.5cm}{\small\sffamily\bfseries " + lab["strum"] + r"}\quad "
                   + strum_tex(pat) + r"\par\medskip")
    out.append(r"\bigskip")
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
\usepackage{leadsheets}
\usepackage{guitarchordschemes}
\usetikzlibrary{arrows.meta}
% leadsheets 0.7 never declares this property (breaks on current LaTeX kernels)
\ExplSyntaxOn \leadsheets_define_property:n {height} \ExplSyntaxOff
\setleadsheets{chords/format=\small\bfseries\sffamily, verse/numbered=false, chorus/label-format=\small\itshape}
\DeclareTranslation{hebrew}{leadsheets/chorus}{פזמון}
\DeclareTranslation{hebrew}{leadsheets/verse}{בית}
\DeclareTranslation{hebrew}{leadsheets/bridge}{גשר}
@SCHEME@
\pagestyle{empty}
\begin{document}
"""

if __name__ == "__main__":
    out = ROOT / "prototype"
    songs = parse_dir(ROOT / "songs")
    for song in songs:
        for w in song.warnings:
            print("warning:", w)
    tex = PREAMBLE.replace("@SCHEME@", SCHEME_SETUP) + "".join(song_tex(s) for s in songs) + "\\end{document}\n"
    (out / "proto.tex").write_text(tex, encoding="utf8")
    env = dict(os.environ, TEXMFHOME=os.environ.get("TEXMFHOME", str(ROOT / ".texmf")))
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "proto.tex"], cwd=out, env=env,
                       capture_output=True, text=True)
    for ext in ("aux", "log", "out"):
        (out / f"proto.{ext}").unlink(missing_ok=True)
    print(("OK " if r.returncode == 0 else "FAILED ") + str(out / "proto.pdf"))
    sys.exit(r.returncode)
