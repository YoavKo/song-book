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
from songbook.texdeps import ensure as ensure_tex_packages  # noqa: E402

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


# chord diagram size at scale 1 (pt, from guitarchordschemes with SCHEME_SETUP)
DIAG_W, DIAG_H = 44.0, 72.5
DIAG_GAP = 6.0          # pt between diagram rows
COLUMN_H = 725.0        # pt of page height the diagram column may use (\textheight ~745pt, less \topskip)


def diagram_column(chords: list[str], scale: float = 0.7, min_scale: float = 0.5) -> tuple[str, float]:
    """Chord diagrams stacked in a column for the left side of the page: one diagram per row,
    two side by side when one column would be taller than the page; with very many chords
    the diagrams shrink (down to `min_scale`). Returns (LaTeX, column width in pt)."""
    n = len(chords)
    while True:
        rows = max(1, int((COLUMN_H + DIAG_GAP) // (DIAG_H * scale + DIAG_GAP)))
        across = -(-n // rows)
        if across <= 2 or scale <= min_scale:
            break
        scale = round(scale - 0.05, 2)
    cell = DIAG_W * scale + 4
    rows_tex = []
    for i in range(0, n, across):
        cells = "".join(r"\parbox[t]{" + f"{cell:.1f}pt" + r"}{\centering\scalebox{" + f"{scale:.2f}" + "}{"
                        + diagram_tex(c) + "}}" for c in chords[i:i + across])
        rows_tex.append(r"\noindent " + cells + r"\par")
    tex = (r"\begin{minipage}[t]{" + f"{cell * across:.1f}pt" + r"}\vspace{0pt}" + "\n"
           + ("\n" + r"\vspace{" + f"{DIAG_GAP:.0f}pt" + "}\n").join(rows_tex) + "\n\\end{minipage}")
    return tex, cell * across


# Font sizes (pt) for the lyrics, largest first; \fitsong uses the largest that fits the page.
SIZES = (11, 10.5, 10, 9.5, 9, 8.5, 8, 7.5, 7, 6.5, 6)


def song_body_tex(song: Song, chords: bool = True, strum: bool = True) -> str:
    """The song's own file: title, credits + strum, lyrics. Typeset by \\fitsong at the size
    in \\songsize with \\songcols lyrics columns."""
    lab = LABELS[song.lang]
    credits = r" \\ ".join(f"{lab[k]}: {ltr(song.meta[k])}" for k in ("lyricist", "composer", "performer")
                            if k in song.meta)
    out = ["\\begin{song}{title={%s}}" % esc(song.title)]
    pats = song.strum if strum else []
    if credits or pats:
        # credits at the start of the line, the strum pattern(s) right after them (8mm away),
        # so the strum stays clear of the chord diagram column
        if credits:
            lines = [f"{lab[k]}: {ltr(song.meta[k])}" for k in ("lyricist", "composer", "performer") if k in song.meta]
            out.append(r"\setlength\credw{1pt}" + "".join(r"\sbwidest{\sbsmall\itshape " + l + "}" for l in lines))
            out.append(r"\noindent\begin{minipage}[t]{\credw}\vspace{0pt}{\sbsmall\itshape "
                       + credits + r"\par}\end{minipage}")
        else:
            out.append(r"\setlength\credw{-8mm}\noindent")
        if pats:
            # flush towards the credits: right in Hebrew, left in English
            out.append(r"\hspace{8mm}\begin{minipage}[t]{\dimexpr\linewidth-\credw-8mm\relax}\vspace{0pt}"
                       + (r"\raggedleft" if song.rtl else r"\raggedright"))
            out.append(r" \\[2pt]".join(r"{\sbsmall\sffamily\bfseries " + lab["strum"] + r"}\enspace\scalebox{\songscale}{"
                                        + strum_tex(p) + "}" for p in pats))
            out.append(r"\end{minipage}")
        out.append(r"\par\medskip")
    out.append(r"\songcolsbegin")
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
    out.append(r"\songcolsend")
    out.append(r"\end{song}")
    body = "\n".join(out) + "\n"
    if song.rtl:
        # bidi: Hebrew reads its columns right to left
        body = "\\begin{hebrew}\\RTLmulticolcolumns\n" + body + "\\end{hebrew}\n"
    return body


def song_tex(file: str, song: Song, columns: int | None = 1, page_break: bool = True,
             diagrams: bool = True, label: str | None = None) -> str:
    """Main-file LaTeX for one song: chord diagram column on the left, the song (from `file`)
    to its right at the largest font size that fits one page.

    `columns`: lyrics columns, None = try 1, 2 and 3 (a song's {columns: N} always wins)."""
    cols = [int(song.meta["columns"])] if "columns" in song.meta else [columns] if columns else [1, 2, 3]
    out = []
    if label:
        out.append(f"\\label{{{label}}}")       # page number for the index
    out.append(r"\noindent")
    if diagrams and song.chords:
        col, width = diagram_column(song.chords)
        out.append(col + r"\hspace{0.5cm}%")
        main = rf"\dimexpr\linewidth-{width:.1f}pt-0.5cm\relax"
    else:
        main = r"\linewidth"
    sizes = ",".join(map(str, SIZES))
    out.append(rf"\fitsong{{{file}}}{{{main}}}{{{sizes}}}{{{','.join(map(str, cols))}}}\par")
    out.append(r"\clearpage" if page_break else r"\bigskip")
    return "\n".join(out) + "\n"


def _sort_key(title: str) -> str:
    return re.sub(r"[^\w\u0590-\u05FF]+", "", title).casefold()


def index_tex(songs: list[Song], pages: dict[int, int] | None = None) -> str:
    """Alphabetical index: song name, performer, page. Hebrew and English songs listed apart.
    `pages`: song index -> page number when known (one page per song); else \\pageref."""
    out = []
    for rtl, heading in ((True, "תוכן עניינים"), (False, "Index")):
        group = sorted(((s, n) for n, s in enumerate(songs) if s.rtl == rtl), key=lambda x: _sort_key(x[0].title))
        if not group:
            continue
        rows = [r"\noindent " + esc(s.title)
                + (r"\ {\small\itshape -- " + ltr(s.meta["performer"]) + "}" if s.meta.get("performer") else "")
                + r"\dotfill" + (str(pages[n]) if pages else r"\pageref{song:" + str(n) + "}") + r"\par"
                for s, n in group]
        body = ("{\\centering\\Large\\bfseries " + heading + "\\par}\\bigskip\n"
                + (r"\RTLmulticolcolumns" if rtl else r"\LTRmulticolcolumns") + "\n"
                + "\\begin{multicols}{2}\n" + "\n".join(rows) + "\n\\end{multicols}\n\\clearpage\n")
        out.append("\\begin{hebrew}\n" + body + "\\end{hebrew}\n" if rtl else body)
    return "".join(out)


PREAMBLE = r"""\documentclass[12pt,oneside]{book}
\usepackage[a4paper,margin=1.5cm,bottom=2cm]{geometry}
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
\setlength{\columnsep}{0.8cm}
\usepackage{graphicx}
\usepackage{leadsheets}
\usepackage{guitarchordschemes}
\usetikzlibrary{arrows.meta}
% leadsheets 0.7 never declares this property (breaks on current LaTeX kernels)
\ExplSyntaxOn
\leadsheets_define_property:n {height}
% \fitsong{file}{width}{sizes}{columns}: typeset the song in `file` (\input again for each
% try, so leadsheets' ^ shortcut works) in a box `width` wide. For each allowed number of lyrics
% columns, a binary search finds the largest font size (pt, from `sizes`, largest first) whose
% box fits the page height. The winner has the largest size, counting each extra column as 1pt
% less (ties: fewer columns). When nothing fits, the smallest size is scaled down to the page.
\newsavebox\songbox
\dim_new:N \l__sb_height_dim
\int_new:N \l__sb_id_int
\int_new:N \l__sb_lo_int
\int_new:N \l__sb_hi_int
\int_new:N \l__sb_mid_int
\int_new:N \l__sb_top_int
\seq_new:N \l__sb_sizes_seq
\fp_new:N \l__sb_best_fp
\tl_new:N \l__sb_best_size_tl
\tl_new:N \l__sb_best_cols_tl
\cs_new_protected:Npn \__sb_try:nnnn #1 #2 #3 #4 % size, columns, file, width
  {
    % reuse the song id, so leadsheets does not define new properties for every try
    \int_gset_eq:NN \g__leadsheets_song_id_int \l__sb_id_int
    \tl_set:Nn \songsize {#1}
    \tl_set:Nx \songscale { \fp_eval:n { #1 / 11 } }
    \int_compare:nNnTF {#2} > 1
      { \cs_set:Npn \songcolsbegin { \begin{multicols}{#2} }
        \cs_set:Npn \songcolsend { \end{multicols} } }
      { \cs_set_eq:NN \songcolsbegin \relax \cs_set_eq:NN \songcolsend \relax }
    \sbox \songbox
      { \begin{minipage}[t]{#4} \vspace{0pt}
          \fontsize{#1pt}{\fp_eval:n { 1.2 * #1 }pt}\selectfont
          \input{#3}
        \end{minipage} }
    \dim_set:Nn \l__sb_height_dim { \box_ht:N \songbox + \box_dp:N \songbox }
  }
\prg_new_conditional:Npnn \__sb_fits: { TF }
  {
    \dim_compare:nNnTF { \l__sb_height_dim } > { \textheight - \topskip - 2pt }
      { \prg_return_false: } { \prg_return_true: }
  }
\NewDocumentCommand \fitsong { m m m m }
  {
    \int_set_eq:NN \l__sb_id_int \g__leadsheets_song_id_int
    \seq_set_from_clist:Nn \l__sb_sizes_seq {#3}
    \cs_if_exist:cTF { sbfit@#1@s }
      {
        % found by an earlier pass of this build (the .aux file)
        \tl_set:Nx \l__sb_best_size_tl { \use:c { sbfit@#1@s } }
        \tl_set:Nx \l__sb_best_cols_tl { \use:c { sbfit@#1@c } }
      }
      { \__sb_search:nnn {#1} {#2} {#4} }
    \__sb_try:nnnn { \l__sb_best_size_tl } { \l__sb_best_cols_tl } {#1} {#2}
    \sbsavefit {#1} { \l__sb_best_size_tl } { \l__sb_best_cols_tl }
    \__sb_fits:TF
      {
        \typeout{fitsong:~#1:~\l__sb_best_size_tl pt,~\l__sb_best_cols_tl\space col}
        \usebox \songbox
      }
      {
        \typeout{fitsong:~#1~does~not~fit~one~page;~scaled~down}
        \scalebox { \fp_eval:n { \dim_to_fp:n { \textheight - \topskip - 2pt } / \dim_to_fp:n { \l__sb_height_dim } } }
          { \usebox \songbox }
      }
    \int_gset:Nn \g__leadsheets_song_id_int { \l__sb_id_int + 1 }
  }
\cs_new_protected:Npn \__sb_search:nnn #1 #2 #3 % file, width, columns
  {
    \fp_set:Nn \l__sb_best_fp { -inf }
    \tl_clear:N \l__sb_best_size_tl
    \clist_map_inline:nn {#3}
      {
        % search only the sizes that would beat the best so far (sizes 1 .. hi-1)
        \int_set:Nn \l__sb_hi_int { 1 }
        \seq_map_inline:Nn \l__sb_sizes_seq
          { \fp_compare:nNnT { ####1 - (##1 - 1) } > { \l__sb_best_fp } { \int_incr:N \l__sb_hi_int } }
        \int_set_eq:NN \l__sb_top_int \l__sb_hi_int
        \int_set:Nn \l__sb_lo_int { 1 }
        \int_while_do:nNnn { \l__sb_lo_int } < { \l__sb_hi_int }
          {
            \int_set:Nn \l__sb_mid_int { \int_div_truncate:nn { \l__sb_lo_int + \l__sb_hi_int } { 2 } }
            \__sb_try:nnnn { \seq_item:Nn \l__sb_sizes_seq { \l__sb_mid_int } } {##1} {#1} {#2}
            \__sb_fits:TF
              { \int_set_eq:NN \l__sb_hi_int \l__sb_mid_int }
              { \int_set:Nn \l__sb_lo_int { \l__sb_mid_int + 1 } }
          }
        \int_compare:nNnT { \l__sb_lo_int } < { \l__sb_top_int }
          {
            \fp_set:Nn \l__sb_best_fp { \seq_item:Nn \l__sb_sizes_seq { \l__sb_lo_int } - (##1 - 1) }
            \tl_set:Nx \l__sb_best_size_tl { \seq_item:Nn \l__sb_sizes_seq { \l__sb_lo_int } }
            \tl_set:Nn \l__sb_best_cols_tl {##1}
          }
      }
    \tl_if_empty:NT \l__sb_best_size_tl
      {
        % nothing fits: smallest size, most columns (then scaled down)
        \tl_set:Nx \l__sb_best_size_tl { \seq_item:Nn \l__sb_sizes_seq { -1 } }
        \tl_set:Nx \l__sb_best_cols_tl { \clist_item:nn {#3} { -1 } }
      }
  }
\ExplSyntaxOff
% disable-measuring: leadsheets would measure each song in a box, which multicols forbids
\setleadsheets{disable-measuring, title-template=sbtitle, chords/format=\sbsmall\bfseries\sffamily,
  verse/numbered=false, chorus/label-format=\sbsmall\itshape}
\DeclareTranslation{hebrew}{leadsheets/chorus}{פזמון}
\DeclareTranslation{hebrew}{leadsheets/verse}{בית}
\DeclareTranslation{hebrew}{leadsheets/bridge}{גשר}
% a bit smaller than the current font (chords over the lyrics, credits)
\makeatletter
\newcommand\sbsmall{\fontsize{\fpeval{0.88*\f@size}pt}{\fpeval{1.06*\f@size}pt}\selectfont}
% \sbwidest{text}: widen \credw to the width of text (the credits' widest line)
\newlength\credw
\newlength\sbtmpw
\newcommand\sbwidest[1]{\settowidth\sbtmpw{#1}\ifdim\sbtmpw>\credw\setlength\credw{\sbtmpw}\fi}
% \fitsong's choice (size, columns) per song file, kept in the .aux for the next pass
\newcommand\sbsavefit[3]{\immediate\write\@auxout{\string\sbfitcache{#1}{#2}{#3}}}
\newcommand\sbfitcache[3]{\expandafter\gdef\csname sbfit@#1@s\endcsname{#2}%
  \expandafter\gdef\csname sbfit@#1@c\endcsname{#3}}
\makeatother
% song title: large and bold, whatever size the lyrics are set in
\definesongtitletemplate{sbtitle}{\noindent{\fontsize{22pt}{26pt}\selectfont\bfseries
  \songproperty{title}\par}\medskip}
@SCHEME@
\pagestyle{@PAGESTYLE@}
\begin{document}
"""

def book_tex(songs: list[Song], cols: list[int | None], opts, index: bool,
             only: set[int] | None = None) -> tuple[str, dict[str, str]]:
    """The main LaTeX file and the song files it inputs ({path: LaTeX}). `only`: typeset just
    these songs (by index), each on its own page with its final page number (for --base)."""
    tex = PREAMBLE.replace("@SCHEME@", SCHEME_SETUP).replace(
        "@PAGESTYLE@", "plain" if opts.page_numbers else "empty")
    # one page per song: song n is page n + 1, no need for \label / \pageref
    pages = None if opts.continuous else {n: n + 1 for n in range(len(songs))}
    if index:
        # index pages are numbered i, ii, ...; the first song is page 1
        tex += "\\frontmatter\n" + index_tex(songs, pages) + "\\mainmatter\n"
    files = {}
    for n, (s, c) in enumerate(zip(songs, cols)):
        if only is not None and n not in only:
            continue
        name = f"songs/{n:04d}.tex"
        files[name] = song_body_tex(s, chords=not opts.no_chords, strum=not opts.no_strum)
        if only is not None:
            tex += f"\\setcounter{{page}}{{{n + 1}}}\n"
        tex += song_tex(name, s, c, not opts.continuous, diagrams=not opts.no_diagrams,
                        label=f"song:{n}" if index and opts.continuous else None)
    return tex + "\\end{document}\n", files


def run_xelatex(tex: str, files: dict[str, str], out: Path, passes: int = 1, name: str = "proto",
                marker: str = "fitsong:", total: int | None = None) -> int:
    """Write `name`.tex and `files` to `out` and run XeLaTeX `passes` times. The progress bar
    counts terminal lines starting with `marker` up to `total` (default: the song files)."""
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.tex").write_text(tex, encoding="utf8")
    if (out / "songs").is_dir():
        for old in (out / "songs").glob("*.tex"):
            old.unlink()
    for path, body in files.items():
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        (out / path).write_text(body, encoding="utf8")
    env = dict(os.environ, TEXMFHOME=os.environ.get("TEXMFHOME", str(ROOT / ".texmf")))
    # a stale .aux (e.g. from an interrupted build) can break the first pass
    (out / f"{name}.aux").unlink(missing_ok=True)
    if total is None:
        total = sum(1 for f in files if f.startswith("songs/"))
    for n in range(passes):
        rc = _xelatex_with_progress(out, env, name, marker, total, f"LaTeX pass {n + 1}/{passes}")
        if rc != 0:
            break
    if rc != 0:
        (out / f"{name}.log").replace(out / f"{name}-failed.log")
    for ext in ("aux", "log", "out", "nav", "snm", "toc", "vrb"):
        (out / f"{name}.{ext}").unlink(missing_ok=True)
    return rc


def _xelatex_with_progress(out: Path, env: dict, name: str, marker: str, songs: int, desc: str) -> int:
    """Run XeLaTeX once on `name`.tex; show a progress bar over the songs (tqdm if installed),
    counted from the terminal lines that start with `marker`."""
    proc = subprocess.Popen(["xelatex", "-interaction=nonstopmode", f"{name}.tex"], cwd=out, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    try:
        from tqdm import tqdm
        bar = tqdm(total=songs, desc=desc, unit="song")
    except ImportError:
        bar = None
    done = 0
    for line in proc.stdout:
        if line.startswith(marker):
            done += 1
            if bar is not None:
                bar.update(1)
            elif done % 25 == 0 or done == songs:
                print(f"\r{desc}: {done}/{songs} songs", end="", flush=True, file=sys.stderr)
    rc = proc.wait()
    if bar is not None:
        bar.close()
    elif done:
        print(file=sys.stderr)
    return rc


BOOK_CODE = [Path(__file__).resolve()] + [ROOT / "songbook" / f for f in
                                          ("chords.py", "strum.py", "parser.py", "model.py")]
BUILD_OPTIONS = ("columns", "no_chords", "no_diagrams", "no_strum", "auto_columns", "long",
                 "very_long", "fit_columns", "page_numbers", "index")


def book_rows(songs: list[Song], args) -> list:
    """The song list (proto.csv) rows for this build, pdf_page still unset."""
    from songbook.incremental import Row, build_hash, git_version, song_hash
    bh = build_hash(BOOK_CODE, {k: getattr(args, k) for k in BUILD_OPTIONS})
    git = git_version(BOOK_CODE)
    return [Row(s.source.name, s.title, song_hash(s.source, drop_image_fields=True), bh, git,
                str(n + 1) if args.page_numbers else "", 0) for n, s in enumerate(songs)]


def build_book(songs: list[Song], cols: list[int | None], args, out: Path) -> int:
    """One page per song. Without --base: a full build. With --base: typeset only the added
    and changed songs and copy the other pages from the base PDF (see songbook/incremental.py).
    Writes the song list proto.csv next to proto.pdf."""
    import shutil
    from songbook import incremental as inc
    rows = book_rows(songs, args)
    pdf = out / "proto.pdf"
    keep: dict[int, int] = {}
    if args.base:
        base = Path(args.base).resolve()
        listing = inc.base_list_for(base, Path(args.base_list) if args.base_list else None)
        if not base.is_file() or not listing.is_file():
            print(f"error: --base needs {base} and its song list {listing}", file=sys.stderr)
            return 2
        keep = inc.plan(rows, inc.read_list(listing))
    todo = set(range(len(songs))) - set(keep)
    if not keep:
        # full build
        rc = run_xelatex(*book_tex(songs, cols, args, args.index), out)
        if rc == 0:
            front = inc.page_count(pdf) - len(songs)
            if front < 0:
                print("warning: fewer pages than songs; proto.csv not written", file=sys.stderr)
            else:
                for n, r in enumerate(rows):
                    r.pdf_page = front + n + 1
                inc.write_list(out / "proto.csv", rows)
        print(("OK " if rc == 0 else "FAILED ") + str(pdf))
        return rc
    # incremental: typeset the index and the songs in `todo` into a side folder, then
    # put the PDF together
    part_dir = out / "partial"
    part = part_dir / "proto.pdf"
    front = 0
    if todo or args.index:
        rc = run_xelatex(*book_tex(songs, cols, args, args.index, only=todo), part_dir)
        if rc != 0:
            print("FAILED " + str(part_dir / "proto-failed.log"))
            return rc
        front = inc.page_count(part) - len(todo)
        if front < 0 or (front and not args.index):
            print("error: the partial build does not have one page per song", file=sys.stderr)
            return 1
    pieces, j = [], 0
    for n in range(len(songs)):
        if n in keep:
            pieces.append((base, keep[n]))
        else:
            j += 1
            pieces.append((part, front + j))
        rows[n].pdf_page = front + n + 1
    out.mkdir(parents=True, exist_ok=True)
    inc.assemble(pdf, (part, front) if front else None, pieces)
    inc.write_list(out / "proto.csv", rows)
    shutil.rmtree(part_dir, ignore_errors=True)
    print("OK " + str(pdf))
    return 0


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
                    help="try each song in 1, 2 and 3 columns and use the one that fits it on one "
                         "page in the largest font (an extra column must gain 1pt)")
    ap.add_argument("--page-numbers", action="store_true", help="page number at the bottom of each page")
    ap.add_argument("--index", action="store_true",
                    help="index at the start: song name, performer, page (implies --page-numbers)")
    ap.add_argument("--out-dir", default=str(ROOT / "prototype"),
                    help="folder for proto.tex / proto.pdf (default prototype/)")
    ap.add_argument("--base", metavar="OLD.pdf",
                    help="earlier build to start from: only added and changed songs are typeset, "
                         "the other pages are copied from it (needs its song list, OLD.csv)")
    ap.add_argument("--base-list", metavar="OLD.csv", help="song list of --base (default: next to it)")
    args = ap.parse_args()
    if args.lyrics_only:
        args.no_chords = args.no_diagrams = args.no_strum = True
    if args.index:
        args.page_numbers = True
    ensure_tex_packages()     # install missing LaTeX packages into .texmf (see pyproject.toml)
    out = Path(args.out_dir)
    songs = parse_dir(args.songs_dir)
    for song in songs:
        for w in song.warnings:
            print("warning:", w)

    if args.fit_columns:
        cols = [None] * len(songs)
    elif args.auto_columns:
        cols = []
        for song in songs:
            n = sum(len(sec.lines) for sec in song.sections if sec.kind != "chorus-ref")
            cols.append(3 if n > args.very_long else 2 if n > args.long else 1)
    else:
        cols = [args.columns] * len(songs)

    if args.continuous:
        if args.base:
            ap.error("--base needs one page per song (drop --continuous)")
        rc = run_xelatex(*book_tex(songs, cols, args, args.index), out,
                         passes=2 if args.index else 1)    # the index needs a second pass
        print(("OK " if rc == 0 else "FAILED ") + str(out / "proto.pdf"))
        sys.exit(rc)
    sys.exit(build_book(songs, cols, args, out))
