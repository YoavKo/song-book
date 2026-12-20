"""Build sing-along slides (beamer, 16:9) from the song files: lyrics only, no chords,
chord diagrams or strum, in large type for a projector.

Usage: python3 prototype/build_slides.py [songs_dir] [--index] [--out-dir DIR]

One slide per song, numbered like the book (the file name's number, e.g. 012-name.cho -> 12,
which is the song's page in a book built with --index). The lyrics are set in 1 to 4
columns, aligned to the start of the line (right in Hebrew), at the largest font size that
fits the slide; a verse never splits across columns. Chorus repeats ({chorus}) show the
chorus words again. Musicians' notes ({comment}) are left out. A song with an approved
{image: ...} (see songbook/images.py) gets it as a darkened slide background. The PDF has a
bookmark per song. --index adds index slides at the start (names link to the songs, and every slide
links back to the index).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_proto import ROOT, esc, ltr, run_xelatex, _sort_key  # noqa: E402
from songbook.model import Song  # noqa: E402
from songbook.parser import parse_dir  # noqa: E402
from songbook.texdeps import ensure as ensure_tex_packages  # noqa: E402

LABELS = {"he": {"chorus": "פזמון", "index": "תוכן עניינים", "back": "תוכן"},
          "en": {"chorus": "Chorus", "index": "Index", "back": "Index"}}

# lyrics font sizes (pt), largest first, and column counts \fitlyrics may use
SIZES = (22, 20, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7)
COLUMNS = (1, 2, 3, 4)

PREAMBLE = r"""\documentclass[aspectratio=169,11pt]{beamer}
\usepackage{fontspec}
\usepackage{polyglossia}
\setmainlanguage{english}
\setotherlanguage{hebrew}
\setmainfont{FreeSans}
\setsansfont{FreeSans}
\newfontfamily\hebrewfont[Script=Hebrew]{FreeSans}
\newfontfamily\hebrewfontsf[Script=Hebrew]{FreeSans}
\usepackage{multicol}
\setlength{\columnsep}{7mm}
\usepackage{tikz}
% \slideimage{file}: the song's approved image as the slide background, darkened so the
% lyrics stay readable; \noslideimage: plain background
\newcommand\slideimage[1]{\setbeamertemplate{background}{\begin{tikzpicture}
  \useasboundingbox (0,0) rectangle (\paperwidth,\paperheight);
  \node[anchor=south west, inner sep=0] at (0,0) {\includegraphics[width=\paperwidth,height=\paperheight]{#1}};
  \fill[slidebg, opacity=0.72] (0,0) rectangle (\paperwidth,\paperheight);
  \end{tikzpicture}}}
\newcommand\noslideimage{\setbeamertemplate{background}{}}
\setbeamertemplate{navigation symbols}{}
\setbeamersize{text margin left=7mm, text margin right=7mm}
% dark background, light text: easy to read on a projector
\definecolor{slidebg}{HTML}{14161C}
\definecolor{slidefg}{HTML}{F4F4F2}
\definecolor{muted}{HTML}{8A8F99}
\definecolor{accent}{HTML}{F2C14E}
\definecolor{choruscol}{HTML}{FFE7A3}
\setbeamercolor{background canvas}{bg=slidebg}
\setbeamercolor{normal text}{fg=slidefg,bg=slidebg}
\usebeamercolor[fg]{normal text}
\hypersetup{colorlinks=false, pdfborder={0 0 0}, bookmarksopen=false}
% footline: link back to the index (bottom left, with --index) and the song number
\newcommand\songno{}
\setbeamertemplate{footline}{\hbox to\paperwidth{\hspace{4mm}%
  @BACKLINK@\hfill{\fontsize{8}{8}\selectfont\color{muted}\songno}\hspace{4mm}}\vspace{2mm}}
% \songhead{number}{title}{extra}: the slide's header line. It is always a left-to-right
% paragraph: colour inside a right-to-left one goes wrong (colour switches land on the wrong
% words). \songheadrtl puts the same pieces at the right edge in right-to-left order.
\newcommand\songheadfont{\fontsize{13}{15}\selectfont}
\newcommand\songhead[3]{{\songheadfont\noindent
  \if\relax\detokenize{#1}\relax\else\mbox{\color{accent}\textbf{#1}}\quad\fi #2%
  \quad\mbox{\color{muted}\small #3}\hfill\par}}
\newcommand\songheadrtl[3]{{\songheadfont\noindent\hfill\mbox{\color{muted}\small #3}\quad
  \texthebrew{#2}\if\relax\detokenize{#1}\relax\else\quad\mbox{\color{accent}\textbf{#1}}\fi\par}}
% one verse / chorus: a box, so multicols never splits it; the colour is set in vertical
% mode, before the right-to-left lines start
\newcommand\lyricsalign{\raggedright}
% opened and closed inside \fitlyrics' box: for Hebrew songs the hebrew environment with
% right-to-left columns (opened outside the box, the columns would run left to right)
\newcommand\lyricsbegin{}
\newcommand\lyricsend{}
\newcommand\verseblock[1]{\begin{minipage}[t]{\linewidth}\lyricsalign #1\par\end{minipage}\par\vspace{0.55\baselineskip}}
\newcommand\chorusblock[1]{\begin{minipage}[t]{\linewidth}\lyricsalign\color{choruscol}\itshape #1\par\end{minipage}\par\vspace{0.55\baselineskip}}
% \fitlyrics{sizes}{columns}{lyrics}: for each column count, a binary search finds the
% largest font size (pt) at which the lyrics fit \lyricsmax and no line is wider than its
% column (\lyricsline measures each line); the largest size wins (ties: fewer columns).
% When no size avoids wrapping, the search runs again allowing it; when nothing fits at
% all, the smallest size with the most columns is scaled down.
\newlength\lyricsmax
\setlength\lyricsmax{69mm}
\newsavebox\lyricsbox
\ExplSyntaxOn
\dim_new:N \l__sl_height_dim
\dim_new:N \l__sl_colw_dim
\dim_new:N \g__sl_maxw_dim
\bool_new:N \l__sl_wrapok_bool
\newsavebox\linebox
\NewDocumentCommand \lyricsline { m }
  {
    \sbox \linebox {#1}
    \dim_gset:Nn \g__sl_maxw_dim { \dim_max:nn { \g__sl_maxw_dim } { \box_wd:N \linebox } }
    #1
  }
\int_new:N \l__sl_lo_int
\int_new:N \l__sl_hi_int
\int_new:N \l__sl_top_int
\int_new:N \l__sl_mid_int
\seq_new:N \l__sl_sizes_seq
\fp_new:N \l__sl_best_fp
\tl_new:N \l__sl_best_size_tl
\tl_new:N \l__sl_best_cols_tl
\cs_new_protected:Npn \__sl_try:nnn #1 #2 #3 % size, columns, lyrics
  {
    \dim_gzero:N \g__sl_maxw_dim
    \dim_set:Nn \l__sl_colw_dim { ( \linewidth - \columnsep * \int_eval:n { #2 - 1 } ) / #2 }
    \sbox \lyricsbox
      { \begin{minipage}[t]{\linewidth} \vspace{0pt}
          \lyricsbegin
          \fontsize{#1pt}{\fp_eval:n { 1.22 * #1 }pt}\selectfont
          \int_compare:nNnTF {#2} > 1
            { \begin{multicols}{#2} \raggedcolumns #3 \end{multicols} }
            { #3 }
          \lyricsend
        \end{minipage} }
    \dim_set:Nn \l__sl_height_dim { \box_ht:N \lyricsbox + \box_dp:N \lyricsbox }
  }
\prg_new_conditional:Npnn \__sl_fits: { TF }
  {
    \bool_lazy_and:nnTF
      { \dim_compare_p:nNn { \l__sl_height_dim } < { \lyricsmax + 0.01pt } }
      { \bool_lazy_or_p:nn { \l__sl_wrapok_bool } { \dim_compare_p:nNn { \g__sl_maxw_dim } < { \l__sl_colw_dim + 0.01pt } } }
      { \prg_return_true: } { \prg_return_false: }
  }
\NewDocumentCommand \fitlyrics { m m +m }
  {
    \seq_set_from_clist:Nn \l__sl_sizes_seq {#1}
    \fp_set:Nn \l__sl_best_fp { -inf }
    \tl_clear:N \l__sl_best_size_tl
    \bool_set_false:N \l__sl_wrapok_bool
    \__sl_search:nn {#2} {#3}
    \tl_if_empty:NT \l__sl_best_size_tl
      {
        \bool_set_true:N \l__sl_wrapok_bool
        \__sl_search:nn {#2} {#3}
      }
    \tl_if_empty:NT \l__sl_best_size_tl
      {
        \tl_set:Nx \l__sl_best_size_tl { \seq_item:Nn \l__sl_sizes_seq { -1 } }
        \tl_set:Nx \l__sl_best_cols_tl { \clist_item:nn {#2} { -1 } }
      }
    \__sl_try:nnn { \l__sl_best_size_tl } { \l__sl_best_cols_tl } {#3}
    \typeout{slides:~\songno{}:~\l__sl_best_size_tl pt,~\l__sl_best_cols_tl\space col
      \bool_if:NT \l__sl_wrapok_bool { ,~lines~wrap }}
    \__sl_fits:TF
      { \usebox \lyricsbox }
      { \scalebox { \fp_eval:n { \dim_to_fp:n { \lyricsmax } / \dim_to_fp:n { \l__sl_height_dim } } }
          { \usebox \lyricsbox } }
  }
\cs_new_protected:Npn \__sl_search:nn #1 #2 % columns, lyrics
  {
    \clist_map_inline:nn {#1}
      {
        \int_set:Nn \l__sl_hi_int { 1 }
        \seq_map_inline:Nn \l__sl_sizes_seq
          { \fp_compare:nNnT { ####1 } > { \l__sl_best_fp } { \int_incr:N \l__sl_hi_int } }
        \int_set_eq:NN \l__sl_top_int \l__sl_hi_int
        \int_set:Nn \l__sl_lo_int { 1 }
        \int_while_do:nNnn { \l__sl_lo_int } < { \l__sl_hi_int }
          {
            \int_set:Nn \l__sl_mid_int { \int_div_truncate:nn { \l__sl_lo_int + \l__sl_hi_int } { 2 } }
            \__sl_try:nnn { \seq_item:Nn \l__sl_sizes_seq { \l__sl_mid_int } } {##1} {#2}
            \__sl_fits:TF
              { \int_set_eq:NN \l__sl_hi_int \l__sl_mid_int }
              { \int_set:Nn \l__sl_lo_int { \l__sl_mid_int + 1 } }
          }
        \int_compare:nNnT { \l__sl_lo_int } < { \l__sl_top_int }
          {
            \fp_set:Nn \l__sl_best_fp { \seq_item:Nn \l__sl_sizes_seq { \l__sl_lo_int } }
            \tl_set:Nx \l__sl_best_size_tl { \seq_item:Nn \l__sl_sizes_seq { \l__sl_lo_int } }
            \tl_set:Nn \l__sl_best_cols_tl {##1}
          }
      }
  }
\ExplSyntaxOff
\begin{document}
"""

BACKLINK = r"\hyperlink{index}{\fontsize{8}{8}\selectfont\color{muted}@TEXT@}"


def song_number(song: Song, position: int) -> int:
    """The number in the file name (012-name.cho -> 12), else the position in the book."""
    m = re.match(r"(\d+)", song.source.name) if song.source else None
    return int(m.group(1)) if m else position


def blocks(song: Song) -> list[tuple[bool, list[str]]]:
    """The song as (is_chorus, lyric lines) blocks: chords and notes removed, chorus
    repeats replaced by the chorus words (or a "(Chorus)" line when there is none)."""
    text = ltr if song.rtl else esc
    out: list[tuple[bool, list[str]]] = []
    last_chorus: list[str] | None = None
    choruses = [sec for sec in song.sections if sec.kind == "chorus"]
    for sec in song.sections:
        if sec.kind == "chorus-ref":
            words = last_chorus
            if words is None and choruses:
                words = _lines(choruses[0], text)
            out.append((True, words or [r"\textit{(" + LABELS[song.lang]["chorus"] + ")}"]))
            continue
        lines = _lines(sec, text)
        if not lines:
            continue
        if sec.kind == "chorus":
            last_chorus = lines
        out.append((sec.kind == "chorus", lines))
    return out


def _lines(sec, text) -> list[str]:
    out = []
    for line in sec.lines:
        if line.comment is not None:
            continue
        words = re.sub(r"\s+", " ", line.text).strip()
        if words:
            out.append(text(words))
    return out


def song_frame(song: Song, number: int) -> str:
    title = ltr(song.title) if song.rtl else esc(song.title)
    body = "\n".join((r"\chorusblock{" if chorus else r"\verseblock{")
                     + r" \\ ".join(r"\lyricsline{" + line + "}" for line in lines) + "}"
                     for chorus, lines in blocks(song))
    head = ("\\songheadrtl" if song.rtl else "\\songhead") + f"{{{number}}}{{{title}}}{{}}"
    sizes, cols = ",".join(map(str, SIZES)), ",".join(map(str, COLUMNS))
    lyrics = rf"\fitlyrics{{{sizes}}}{{{cols}}}{{{body}}}"
    if song.rtl:
        # Hebrew: first column on the right, lines flush right
        lyrics = ("{\\renewcommand\\lyricsalign{\\raggedleft}"
                  "\\renewcommand\\lyricsbegin{\\begin{hebrew}\\RTLmulticolcolumns}"
                  "\\renewcommand\\lyricsend{\\end{hebrew}}\n" + lyrics + "}")
    background = r"\noslideimage"
    if song.meta.get("image") and song.source:
        img = (song.source.parent / song.meta["image"]).resolve()
        if img.is_file():
            background = r"\slideimage{" + str(img) + "}"
        else:
            print(f"warning: {song.source.name}: image {song.meta['image']} not found (slide without image)")
    # \relax: beamer would take a { right after \begin{frame} as the frame title
    return (rf"\renewcommand\songno{{{number}}}" + background + "\n"
            + rf"\begin{{frame}}[t,label=song-{number}]\relax" + "\n"
            + rf"\pdfbookmark[1]{{{number}. {esc(song.title)}}}{{bm-{number}}}" + "\n"
            + head + "\n\\vspace{2mm}\n" + lyrics + "\n\\end{frame}\n")


def index_frames(songs: list[tuple[int, Song]], per_slide: int = 26) -> str:
    """Alphabetical index: song name -> number, names link to the songs. Hebrew and English
    songs in separate lists. Rows are left-to-right lines (see \\songhead); in the Hebrew list
    the title sits at the right, the number at the left, and the first column is the right one."""
    out = [r"\renewcommand\songno{}"]
    first = True
    for rtl in (True, False):
        group = sorted(((n, s) for n, s in songs if s.rtl == rtl), key=lambda x: _sort_key(x[1].title))
        if not group:
            continue
        lab = LABELS["he" if rtl else "en"]
        pages = [group[i:i + per_slide] for i in range(0, len(group), per_slide)]
        for k, page in enumerate(pages):
            def link(n: int, s: Song) -> str:
                title = r"\texthebrew{" + ltr(s.title) + "}" if rtl else esc(s.title)
                return r"\hyperlink{song-" + str(n) + "}{" + title + "}"
            num = lambda n: r"\mbox{\color{accent}" + str(n) + "}"  # noqa: E731
            rows = "\n".join(
                (r"\noindent " + num(n) + r"\dotfill " + link(n, s) + r"\par") if rtl else
                (r"\noindent " + link(n, s) + r"\dotfill " + num(n) + r"\par") for n, s in page)
            more = f"{k + 1}/{len(pages)}" if len(pages) > 1 else ""
            title = r"\texthebrew{\textbf{" + lab["index"] + "}}" if rtl else r"\textbf{" + lab["index"] + "}"
            head = ((r"\songheadrtl" if rtl else r"\songhead") + "{}{" + title + "}{" + more + "}")
            body = (head + r"\vspace{2mm}" + "\n" + (r"\RTLmulticolcolumns" if rtl else r"\LTRmulticolcolumns")
                    + "\n\\begin{multicols}{2}\\fontsize{10}{12.5}\\selectfont\n" + rows + "\n\\end{multicols}\n")
            label = "[t,label=index]" if first else "[t]"
            first = False
            out.append(f"\\begin{{frame}}{label}\\relax\n" + body + "\\end{frame}")
    return "\n".join(out) + "\n"


def book_slides(songs: list[Song], index: bool, only: set[int] | None = None) -> str:
    """The slides' LaTeX; `only`: just these songs (by index), for --base."""
    numbered = [(song_number(s, i + 1), s) for i, s in enumerate(songs)]
    rtl_book = sum(s.rtl for s in songs) > len(songs) / 2
    back = LABELS["he" if rtl_book else "en"]["back"]
    back = r"\texthebrew{" + back + "}" if rtl_book else back
    tex = PREAMBLE.replace("@BACKLINK@", BACKLINK.replace("@TEXT@", back) if index else "")
    if index:
        tex += index_frames(numbered)
    tex += "".join(song_frame(s, n) for i, (n, s) in enumerate(numbered) if only is None or i in only)
    return tex + "\\end{document}\n"


CODE = [Path(__file__).resolve(), Path(__file__).resolve().parent / "build_proto.py"] + [
    ROOT / "songbook" / f for f in ("parser.py", "model.py")]


def build(songs: list[Song], args, out: Path) -> int:
    """Full build, or with --base only the added and changed songs (pages of the others are
    copied from the base PDF). Writes the song list slides.csv next to slides.pdf."""
    import shutil
    from songbook import incremental as inc
    bh = inc.build_hash(CODE, {"index": args.index})

    def image(s: Song) -> Path | None:
        return (s.source.parent / s.meta["image"]).resolve() if s.meta.get("image") else None

    git = inc.git_version(CODE)
    rows = [inc.Row(s.source.name, s.title, inc.song_hash(s.source, image(s)), bh, git, "", 0) for s in songs]
    pdf = out / "slides.pdf"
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
        # two passes: the PDF bookmarks are written in the first and read in the second
        rc = run_xelatex(book_slides(songs, args.index), {}, out, passes=2,
                         name="slides", marker="slides:", total=len(songs))
        if rc == 0:
            front = inc.page_count(pdf) - len(songs)
            for n, r in enumerate(rows):
                r.pdf_page = front + n + 1
            inc.write_list(out / "slides.csv", rows)
        print(("OK " if rc == 0 else "FAILED ") + str(pdf))
        return rc
    part_dir = out / "partial"
    part = part_dir / "slides.pdf"
    if todo:
        rc = run_xelatex(book_slides(songs, False, only=todo), {}, part_dir,
                         name="slides", marker="slides:", total=len(todo))
        if rc != 0:
            print("FAILED " + str(part_dir / "slides-failed.log"))
            return rc
        if inc.page_count(part) != len(todo):
            print("error: the partial build does not have one slide per song", file=sys.stderr)
            return 1
    pieces, j = [], 0
    for n in range(len(songs)):
        if n in keep:
            pieces.append((base, keep[n]))
        else:
            j += 1
            pieces.append((part, j))
        rows[n].pdf_page = n + 1
    numbered = [song_number(s, i + 1) for i, s in enumerate(songs)]
    out.mkdir(parents=True, exist_ok=True)
    inc.assemble(pdf, None, pieces, outline=[(f"{numbered[i]}. {s.title}", i + 1) for i, s in enumerate(songs)])
    inc.write_list(out / "slides.csv", rows)
    shutil.rmtree(part_dir, ignore_errors=True)
    print("OK " + str(pdf))
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Build sing-along slides (lyrics only) from a songs folder")
    ap.add_argument("songs_dir", nargs="?", default=str(ROOT / "songs"))
    ap.add_argument("--index", action="store_true", help="index slides at the start")
    ap.add_argument("--out-dir", default=str(ROOT / "prototype"), help="folder for slides.tex / slides.pdf")
    ap.add_argument("--base", metavar="OLD.pdf",
                    help="earlier build to start from: only added and changed songs are typeset, "
                         "the other slides are copied from it (needs its song list, OLD.csv)")
    ap.add_argument("--base-list", metavar="OLD.csv", help="song list of --base (default: next to it)")
    args = ap.parse_args()
    if args.base and args.index:
        ap.error("--base cannot keep the index links working: build with --index without --base")
    ensure_tex_packages()
    songs = parse_dir(args.songs_dir)
    sys.exit(build(songs, args, Path(args.out_dir)))
