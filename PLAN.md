# Song Book Generator – Plan

Generate a nice PDF songbook (Hebrew + English, guitar chords) from a directory of plain-text song files.

## Decisions

| Topic | Decision |
|---|---|
| Language | Python 3 |
| PDF engine | LaTeX (XeLaTeX/LuaLaTeX) based on [great-latex-songbook](https://github.com/jpesce/great-latex-songbook) |
| Song format | ChordPro-style `.cho`, inline chords as `[Am]` |
| Instrument | Guitar |
| Docx import | Semi-automatic converter + manual cleanup |
| Strumming | Down/up arrow diagrams, generated from text notation |
| Web (later) | Server backend runs the same Python core + LaTeX; browser uploads song dir, downloads PDF |
| License | MIT |

## Architecture

```
songs/*.cho ──► songbook (Python lib + CLI) ──► build/book.tex ──► XeLaTeX/LuaLaTeX ──► book.pdf
```

CLI: `songbook build ./songs -o book.pdf`. The core is a library so the web page can reuse it.

## Layout

```
song-book/
  songbook/
    parser.py     # .cho -> Song objects
    model.py      # Song(title, lyricist, composer, performer, lang, sections, strum, chords)
    chords.py     # chord name -> guitar diagram data; chords used per song
    strum.py      # "D D U . U D U" -> arrow diagram (TikZ)
    render.py     # Jinja2 -> .tex (HE/EN, RTL/LTR per song)
    build.py      # run latex, return PDF path
    cli.py
  templates/      # book.tex.j2, song.tex.j2
  tools/import_docx.py   # one-time docx -> draft .cho files
  songs/          # input dir
  tests/
```

## Song file format

```
{title: אין לי אהבה}
{lyricist: אליעוז רבין}
{composer: אלי קניאל}
{performer: שימי תבורי}
{lang: he}
{strum: D D U - U D U}

{start_of_verse}
[Dm]כמו פרפר הייתי [Am]בידיה
{end_of_verse}
```

- Metadata uses `{key: value}` directives; chords are inline `[Am]` placed before the syllable they sit on.
- `lang: he|en` sets text direction per song.
- Strum tokens: `D` down, `U` up, `-` rest/skip; `x` muted down (to be confirmed against the docx).

## Phases

1. **LaTeX prototype (riskiest, first).** One Hebrew and one English song with great-latex-songbook. Check chords over RTL Hebrew. If it fails, add a thin custom chord-over-word layer in the same template.
2. **Parser + model**, with tests.
3. **Chord diagrams** for the chords used in each song (TikZ or SVG).
4. **Strumming arrows** rendered from the pattern text.
5. **Book assembly:** cover, table of contents, index by title and by artist.
6. **Docx importer** (`tools/import_docx.py`):
   - split songs on title lines;
   - read `מילים:` / `לחן:` / `ביצוע:` as metadata;
   - guess chord positions from the column alignment of the chord line above each lyric line;
   - clean noise (`!`, `…`, stray niqqud marks, `2/4` timing notes);
   - **arrows:** the source docx stores strumming arrows as handwritten ink (`word/ink/*.xml`, InkML). Read the strokes, classify each arrow as down or up from the arrowhead position, order them left to right, and emit `{strum: ...}`;
   - typed patterns like `D. *. K. DK` need a mapping from the user (see open questions).
   - write drafts to `songs/` for manual review.
7. **Web page (later):** small backend (FastAPI) takes uploaded songs, runs `build`, returns the PDF.

## Source docx facts (songs-book-2026-11.docx)

- ~513 pages when rendered, Hebrew RTL, one song per page or two.
- Chords sit on their own line above the lyric, aligned with spaces and `!` markers (e.g. `!Dm   !   Am`).
- Metadata lines: `מילים – …`, `לחן – …`, `ביצוע מקורי – …`.
- Section labels like `פזמון` (chorus), `גשר` (bridge).
- Arrows are ink drawings; some patterns are typed text.

## Open questions

- Meaning of typed strum letters (`D`, `K`, `T`, `*`). **TODO (user will translate later).**
  Example from the docx ("אל נבקש"), kept verbatim as a text comment until translated:

  ```
  1.  2. . 3.  4
  D.  *.   K.  DK
  DK. D.   K.  *
  ```

  Until then the importer keeps such lines as a raw comment (e.g. `# strum-raw: D. *. K. DK.`) instead of converting them.
- Whether great-latex-songbook handles RTL acceptably (answered by phase 1).
- Confirm great-latex-songbook's license before bundling any of its files.

## Phase 1 findings (LaTeX prototype, `prototype/proto.tex`)

- **Works:** XeLaTeX + `polyglossia` + `leadsheets` typesets English (LTR) and Hebrew (RTL) songs in one document. Inline chords `^{Am}` land over the right Hebrew words, and chord order follows the RTL reading direction.
- **great-latex-songbook has no license**, so we do not copy its files. We use the same underlying CTAN packages (`leadsheets`, `guitarchordschemes`) with our own template.
- **Package setup:** `leadsheets`, `guitarchordschemes`, `translations`, `pgf`, `cnltx`, `pgfopts`, `trimspaces` are not in a minimal TinyTeX. Install them with `tlmgr install ...` (needs `tlmgr update --self` first).
- **Package setup, now (2026-12-20):** the LaTeX packages are listed in `pyproject.toml` `[tool.songbook.tex]` (35 TeX Live packages, found with `xelatex -recorder` and the tlpdb file lists) and installed into the project's `.texmf` user tree by `songbook/texdeps.py` (`tlmgr --usermode`); revisions in `tex.lock`. The build checks XeLaTeX, tlmgr, packages and fonts first and prints Ubuntu install commands. tlmgr exits 1 after installing `musixtex-fonts` (user-mode `updmap-user` refuses); XeTeX does not need the map, so success is judged by the package being present.
- **Bug workaround:** `leadsheets` 0.7 never declares its `height` property, which errors on current LaTeX kernels. Fix in the preamble: `\ExplSyntaxOn \leadsheets_define_property:n {height} \ExplSyntaxOff`.
- **Fonts:** set main, sans and mono fonts explicitly (FreeSerif/FreeSans/FreeMono) and a Hebrew font (Noto Sans Hebrew), or polyglossia errors on the default Latin Modern sans font.
- **Not yet tested:** guitar chord diagrams, strum arrows, mixed Hebrew+English lines, long lines wrapping, multi-song book with TOC.

## Phase 3 progress (chord diagrams)

- `songbook/chords.py`: guitar shapes (6 strings, low E to high e). Common open chords are listed by hand. Other chords are built from movable E-shape and A-shape barre chords for every root and these types: major, m, 7, m7, maj7, sus4. Aliases: `E4` = `Esus4`. Slash chords (`C/B`) use the shape before the slash.
- Unknown chords print the name only, with no diagram.
- `diagram_tex(name)` writes a `guitarchordschemes` `\chordscheme`: vertical, open/muted markers, barre only when it covers 4+ strings up to high e, base-fret number for chords above fret 4.
- `prototype/build_proto.py` builds `prototype/proto.pdf` with a diagram row under each song (RTL order for Hebrew).
- Tests: `tests/test_chords.py`.

## Phase 4 progress (strum arrows)

- `songbook/strum.py`: `{strum: ...}` notation, tokens separated by spaces: `D` down, `U` up, `X` muted/chuck, `-` rest, `|` bar line (counts restart after it).
- `strum_tex(pattern)` draws TikZ arrows with counts `1 & 2 & ...` underneath. It is wrapped in `\LR{}`, so it stays left to right (time order) inside Hebrew songs. Needs `\usetikzlibrary{arrows.meta}`.
- Unknown tokens raise an error. The docx letters (`K`, `T`, `*`) will map onto these tokens once translated.
- Tests: `tests/test_strum.py`.

## Phase 2 progress (parser + model)

- `songbook/model.py`: `Song` (title, lang, meta, strum patterns, sections, warnings), `Section` (kind, label, lines), `Line` (segments or a comment), `Segment` (chord, text).
- `songbook/parser.py`: `parse_song`, `parse_file`, `parse_dir` for `.cho` / `.chordpro` / `.crd` files. See its docstring for the supported directives.
- Errors (`ParseError`) carry file and line number: missing title, unclosed or mismatched sections, bad `lang`, unknown strum tokens.
- Warnings (build continues): unknown directives (kept as metadata), chords with no guitar diagram.
- `lang` is detected from Hebrew letters when not given.
- Example songs in `songs/` (public domain). `prototype/build_proto.py` now builds the PDF from them.
- Rendering fixes found on the way: Hebrew font is FreeSans (Noto Sans Hebrew has no Latin or italic, so colons and English labels showed as boxes); Hebrew section labels via `\DeclareTranslation{hebrew}{leadsheets/chorus}{פזמון}`.
- Tests: `python3 tests/run.py` (no pytest needed).

- Hebrew directive names (`{כותרת}`, `{מילים}`, `{לחן}`, `{ביצוע}`, `{פריטה}`, `{תחילת בית}`/`{סוף בית}`, ...) map to the ChordPro names; full table in README. Error messages still name the English directive.

## Phase 6 progress (docx importer)

- `songbook/docx_import.py` (`python3 -m songbook.docx_import songs-book-2026-11.docx [out_dir]`, default `imported/`, gitignored because the lyrics are copyrighted). Reads the docx XML directly (no extra packages).
- Result on `songs-book-2026-11.docx`: 441 draft songs, all parse, and the whole set builds into one PDF (about 711 pages).
- Song split: a song starts at its header markers: credit lines in any order (`מילים: X`, `מילים ולחן: X`, `לחן , מילים ושירה – X`, `X – שירה , מילים ולחן`) or a capo line (`גשר 3`). The title is the line above them; lines with Latin letters or `!` above it become notes. Title text in front of a capo note (`סתם -( גשר 3)`) is used as the title.
- Chord lines: `!` bar marks, `.`/`…` fillers, stray niqqud and invisible LRM marks are dropped; glued chords (`FDm`, `2/4B7`) are split; a line counts as chords when 70%+ of it is chord names. Chords snap to the nearest word start of the lyric line below.
- `פזמון`: the first label with lines under it opens the chorus; later ones are "repeat the chorus".
- Kept as notes: time changes (`2/4`), repeats (`x4`), fingerpicking (`pimi aimi`), capo notes. Typed strum patterns kept as `# strum-raw:`. Anything else unrecognized is kept as `# raw:` (about 230 lines across the book) for manual review.
- Chord shapes added for the docx: dim (`B0`, `Bdim`), m7b5, 6, m6, 9, aug (`5+`), sus4 (`B4`), power chords.
- Renderer fixes found by building all songs: two chords in one word (`^-{F}la ^{Dm}x`), chord with no text after it, chord names wrapped in `\\LR{}` so `Dm6` doesn't print as `6Dm` in Hebrew, Latin runs in notes kept LTR, MusiXTeX fonts needed for chord symbols.
- Not done yet: strumming arrows drawn as ink in the docx (`word/ink/*.xml`).
- Open question: `גשר N` in headers looks like capo position. Confirm, then map it to `{קאפו: N}`.

## Layout options

- Lyrics columns: book default `--columns 1|2|3`; per song `{columns: N}` / `{עמודות: N}` overrides it. Uses `multicol`; Hebrew songs use `\RTLmulticolcolumns` so the first column is on the right. `leadsheets` measuring stays disabled (`disable-measuring`); `multicols` inside the song's minipage is balanced, which is what one-page songs need.
- Each song starts on a new page (`\clearpage`); `--continuous` turns this off.
- Full imported book: 893 pages in one column, 583 in two.
- Leave-out options: `--no-chords`, `--no-diagrams`, `--no-strum`, `--lyrics-only` (all three). Without chords, chords-only lines and notes without Hebrew (`2/4`, `pimi aimi`, `x2`) are dropped; Hebrew notes stay. `--out-dir` picks the output folder.
- `--page-numbers` (plain page style) and `--index` (alphabetical index with name, performer, `\pageref` page; Hebrew and English lists; front matter numbered i, ii…; runs XeLaTeX twice). The class is now `book` with `oneside`, so `\mainmatter` adds no blank page.
- `--auto-columns` (`--long 24`, `--very-long 48`): columns by lyric line count; song tags override. On the imported book: 187 songs in 1 column, 229 in 2, 25 in 3.
- Page layout (since 2026-12-20): chord diagrams in a column at the left of the page (scale 0.7, one per row; two side by side when one column would pass the page height; past that they shrink, down to 0.5). The song sits to its right: title (22pt bold, fixed), credits (italic) with the strum pattern on the same row at the far end (left in Hebrew songs), then the lyrics. A4, margins 1.5cm (bottom 2cm).
- One page per song: each song's body is written to `songs/NNNN.tex` and `\fitsong` (expl3, in the preamble) `\input`s it into a minipage at several font sizes (11pt down to 6pt): per allowed column count, a binary search finds the largest size whose box fits `\textheight - \topskip`. An extra column must buy 1pt (2 columns at 11pt beats 1 column at 9.5pt, not 1 at 10pt). Nothing fits at 6pt: scaled down. The choice goes into the .aux (`\sbfitcache`), so the index's second pass does not search again. Sizes inside the song are relative (`\sbsmall`), so chords and credits shrink with the lyrics.
- Each try resets leadsheets' `\g__leadsheets_song_id_int`; without that every try defines new song properties and the full book runs out of TeX's string pool.
- `--fit-columns` now allows 1, 2 and 3 columns in that search (no extra LaTeX runs); otherwise only the given column count. Full imported book with `--fit-columns --index`: 446 pages (441 songs, 5 index), about 7 minutes; 1 song scaled below 6pt, 2 at 7–7.5pt in 3 columns.

## Sing-along slides (2026-12-20)

- `prototype/build_slides.py`: beamer 16:9, lyrics only, one slide per song. `\fitlyrics` searches 1–4 columns × 22pt..7pt (binary search per column count) for the largest size where the song fits and no line is wider than its column (`\lyricsline` measures every line); if none avoids wrapping it allows wrapping. Imported book: 441 slides in about 1m40s. Index slides only with `--index`.
- Colour inside right-to-left paragraphs goes wrong with XeTeX + bidi (colour switches land on the wrong words, or the line's word order flips when a coloured box is in it). So slide headers and index rows are left-to-right paragraphs: `\songheadrtl` puts the number, `\texthebrew` title and counter at the right edge; the chorus colour is set in vertical mode inside its own minipage.
- Beamer reads a `{` right after `\begin{frame}` as the frame title: frames start with `\relax`.
- Lines that are musicians' notes but written as lyrics (not `{comment}`), e.g. "מעבר:", still show on the slides.
- Slide images: `{image_desc}` (English) -> SD-Turbo on the CPU (`songbook/images.py`, ~30 s per 768x432 image, uv group `images` with the CPU PyTorch index) -> candidates -> `approve` writes `{image}`; slides draw it darkened (72%) behind the lyrics. The chord book ignores both fields.
- Hebrew lyrics columns on slides: the hebrew environment must be opened inside `\fitlyrics`' measuring box (`\lyricsbegin`), else the columns run left to right.

## Incremental builds (2026-12-20)

- Every build writes `proto.csv` / `slides.csv` (file, title, song hash, build hash `code-tex-options`, git commit, printed page, PDF page). `--base OLD.pdf` typesets only added/changed songs and copies the other pages with pypdf (`songbook/incremental.py`); stale pages (other code, LaTeX packages or options) are reported with the cause and typeset again.
- The book no longer needs a second XeLaTeX pass for the index: one page per song, so song n is page n+1 and the index prints the numbers directly (`\pageref` only with `--continuous`).
