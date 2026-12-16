"""Build prototype/proto.pdf: two sample songs, each followed by its guitar chord diagrams.

Usage: python3 prototype/build_proto.py   (TEXMFHOME defaults to ./.texmf)
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from songbook.chords import SCHEME_SETUP, chords_in, diagram_tex  # noqa: E402
from songbook.strum import strum_tex  # noqa: E402

SONGS = [
    ("en", "Amazing Grace", "John Newton", "D - D U - U D U",
     "[G]Amazing [G7]grace, how [C]sweet the [G]sound \\\\\nThat [G]saved a [Em]wretch like [D]me"),
    ("he", "הבה נגילה", "עממי", "D - D U - U D U | D X D U X U D U",
     "[Am]הבה נגילה [E]הבה נגילה \\\\\n[Am]הבה נגילה ו[E]נשמחה"),
]


def lyrics_tex(text: str) -> str:
    import re
    return re.sub(r"\[([^\]]+)\]", lambda m: "^{" + m.group(1).replace("#", r"\#") + "}", text)


def song_tex(lang, title, composer, strum, body):
    diagrams = "\n".join(
        r"\parbox[t]{2.4cm}{\centering " + diagram_tex(c) + r"\vspace{4mm}}" for c in chords_in(body)
    )
    s = (
        "\\begin{song}{title=%s, composer=%s}\n\\begin{verse}\n%s\n\\end{verse}\n\\end{song}\n"
        "\\noindent\\hspace*{0.5cm}%s\\par\\medskip\n"
        "\\noindent\\hspace*{0.5cm}{\\small\\sffamily\\bfseries %s}\\quad %s\\par\\bigskip\n"
        % (title, composer, lyrics_tex(body), diagrams, "Strum:" if lang == "en" else "פריטה:", strum_tex(strum))
    )
    return "\\begin{hebrew}\n" + s + "\\end{hebrew}\n" if lang == "he" else s


PREAMBLE = r"""\documentclass[12pt]{book}
\usepackage[a4paper,margin=2.5cm]{geometry}
\usepackage{fontspec}
\usepackage{polyglossia}
\setmainlanguage{english}
\setotherlanguage{hebrew}
\setmainfont{FreeSerif}
\setsansfont{FreeSans}
\setmonofont{FreeMono}
\newfontfamily\hebrewfont[Script=Hebrew]{Noto Sans Hebrew}
\newfontfamily\hebrewfonttt[Script=Hebrew]{Noto Sans Hebrew}
\usepackage{leadsheets}
\usepackage{guitarchordschemes}
\usetikzlibrary{arrows.meta}
% leadsheets 0.7 never declares this property (breaks on current LaTeX kernels)
\ExplSyntaxOn \leadsheets_define_property:n {height} \ExplSyntaxOff
\setleadsheets{chords/format=\small\bfseries\sffamily, verse/numbered=false}
@SCHEME@
\pagestyle{empty}
\begin{document}
"""

if __name__ == "__main__":
    out = ROOT / "prototype"
    tex = PREAMBLE.replace("@SCHEME@", SCHEME_SETUP) + "".join(song_tex(*s) for s in SONGS) + "\\end{document}\n"
    (out / "proto.tex").write_text(tex, encoding="utf8")
    env = dict(os.environ, TEXMFHOME=os.environ.get("TEXMFHOME", str(ROOT / ".texmf")))
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "proto.tex"], cwd=out, env=env,
                       capture_output=True, text=True)
    for ext in ("aux", "log", "out"):
        (out / f"proto.{ext}").unlink(missing_ok=True)
    print(("OK " if r.returncode == 0 else "FAILED ") + str(out / "proto.pdf"))
    sys.exit(r.returncode)
