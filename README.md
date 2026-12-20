# Song Book

Generate a printable PDF songbook from a directory of plain-text song files. Supports Hebrew and English lyrics, guitar chords over the words, chord diagrams, and strumming-pattern arrows.

> Status: working prototype (parser, chord diagrams, strum arrows, docx importer). See [PLAN.md](PLAN.md) for the design and phases.

## How it works

1. Write one `.cho` file per song (ChordPro-style, chords as `[Am]`).
2. Point the tool at the directory.
3. Get a PDF typeset with LaTeX, based on [great-latex-songbook](https://github.com/jpesce/great-latex-songbook).

```bash
songbook build ./songs -o book.pdf        # planned CLI
```

## Setup (Ubuntu)

The build needs [uv](https://docs.astral.sh/uv/) (Python), XeLaTeX from [TinyTeX](https://yihui.org/tinytex/) (a small TeX Live installed in your home folder) and the GNU FreeFont fonts:

```bash
sudo apt install wget perl fontconfig fonts-freefont-ttf
curl -LsSf https://astral.sh/uv/install.sh | sh                  # uv
wget -qO- "https://yihui.org/tinytex/install-bin-unix.sh" | sh   # TinyTeX: xelatex, tlmgr
```

Open a new terminal afterwards, so `uv`, `xelatex` and `tlmgr` (in `~/.local/bin` or `~/bin`) are on the PATH. Ubuntu's own `texlive-*` apt packages do not work here: they have no TeX Live package database, so the build cannot check or install LaTeX packages.

Dependencies are kept per project, like a virtual environment:

| | Python | LaTeX |
|---|---|---|
| list of dependencies | `pyproject.toml` `[project] dependencies` | `pyproject.toml` `[tool.songbook.tex] packages` (and `fonts`) |
| installed into | `.venv/` | `.texmf/` (used as `TEXMFHOME`) |
| exact versions | `uv.lock` | `tex.lock` |
| install | `uv sync` | `uv run python -m songbook.texdeps sync` |

You rarely need to run either: `uv run` installs the Python packages, and the build checks the setup first, installs missing LaTeX packages into `.texmf`, and stops with the install commands when XeLaTeX, tlmgr or a font is missing. To check by hand:

```bash
uv run python -m songbook.texdeps check     # what is missing, and how to install it
uv run python -m songbook.texdeps upgrade   # update the packages in .texmf, rewrite tex.lock
```

To add a LaTeX package, put its TeX Live name in `[tool.songbook.tex] packages`; the next build installs it.

## Building

Until the `songbook build` command exists, the prototype builds `prototype/proto.pdf`:

```bash
uv run prototype/build_proto.py songs/                 # one column, each song on its own page
uv run prototype/build_proto.py songs/ --columns 2     # lyrics in 2 (or 3) columns
uv run prototype/build_proto.py songs/ --continuous   # no page break between songs
uv run prototype/build_proto.py songs/ --lyrics-only  # words only: no chords, diagrams or strum
```

Each song gets one page: chord diagrams in a column on the left, the title, credits and strum pattern at the top, then the lyrics at the largest font size (11pt down to 6pt) that fits the page. A song too long even at 6pt is scaled down to fit.

Leave parts out with `--no-chords` (chord names over the lyrics; chords-only lines and Latin/number notes such as `2/4` go too), `--no-diagrams` and `--no-strum`. `--lyrics-only` sets all three. `--out-dir DIR` writes the PDF to another folder.

`--auto-columns` picks the columns by song length: songs with more than 24 lyric lines get 2 columns, more than 48 get 3 (change the limits with `--long N` and `--very-long N`). A song's own `{columns: N}` tag still wins.

`--fit-columns` also picks the number of columns: it tries each song in 1, 2 and 3 columns and uses the one that gives the largest font, where each extra column has to gain at least 1pt. Song tags still win.

`--page-numbers` puts a page number at the bottom of each page. `--index` adds an index at the start of the book: song name, performer and page, sorted by name, with Hebrew and English songs in separate lists. It turns on page numbers; the index pages are numbered i, ii, … so the first song is page 1.

## Song file example

```
{title: Example Song}
{lyricist: Jane Doe}
{composer: John Roe}
{performer: The Band}
{lang: en}
{strum: D D U - U D U}

{start_of_verse}
[Am]Hello [F]world, [C]this is a [G]song
{end_of_verse}
```

In the PDF this song looks like this:

<img src="docs/example/example-song.png" alt="Example Song rendered: Am, F, C and G chord diagrams in a column on the left; title, credits with the strum arrows beside them, and chords over the lyrics" width="560">

(Source: [docs/example/example-song.cho](docs/example/example-song.cho).)

Metadata: `title` (required), `subtitle`, `lyricist`, `composer`, `performer` (or `artist`), `key`, `capo`, `tempo`, `time`, `lang` (`he` or `en`; detected from the lyrics if left out), `columns` (`1`, `2` or `3`: lyrics columns for this song, overriding the book's `--columns`).

Sections: `{start_of_verse}` … `{end_of_verse}`, the same for `chorus`, `bridge`, `intro`, `outro`; short forms `{sov}`/`{eov}`, `{soc}`/`{eoc}`, `{sob}`/`{eob}`. Lines outside a section become verses, split on blank lines. `{chorus}` marks a chorus repeat. `{comment: ...}` prints a note. Lines starting with `#` are ignored.

Strumming: `{strum: D - D U - U D U}`, using `D` down, `U` up, `X` muted, `-` rest, `|` bar line.

### Hebrew tags

Every tag also has a Hebrew name, so a Hebrew song can be written entirely in Hebrew. Spaces, `_` and `-` in tag names are interchangeable.

| Hebrew | English |
|---|---|
| `{כותרת: ...}` / `{שם: ...}` | `{title: ...}` |
| `{תת כותרת: ...}` | `{subtitle: ...}` |
| `{מילים: ...}` | `{lyricist: ...}` |
| `{לחן: ...}` | `{composer: ...}` |
| `{ביצוע: ...}` / `{ביצוע מקורי: ...}` | `{performer: ...}` |
| `{סולם: ...}` | `{key: ...}` |
| `{קאפו: ...}` | `{capo: ...}` |
| `{טמפו: ...}` | `{tempo: ...}` |
| `{משקל: ...}` | `{time: ...}` |
| `{שפה: עברית}` / `{שפה: אנגלית}` | `{lang: he}` / `{lang: en}` |
| `{פריטה: D U ...}` | `{strum: D U ...}` |
| `{הערה: ...}` | `{comment: ...}` |
| `{עמודות: 2}` | `{columns: 2}` |
| `{תחילת בית}` … `{סוף בית}` | `{start_of_verse}` … `{end_of_verse}` |
| `{תחילת פזמון}` … `{סוף פזמון}` | `{start_of_chorus}` … `{end_of_chorus}` |
| `{תחילת גשר}` … `{סוף גשר}` | `{start_of_bridge}` … `{end_of_bridge}` |
| `{תחילת פתיחה}` / `סיום` / `מעבר` | intro / outro / interlude |
| `{פזמון}` | `{chorus}` (repeat the chorus) |

Strum letters (`D U X - |`) and chord names (`[Am]`) stay in Latin letters.

### Editing Hebrew songs

A Hebrew line that starts with a chord (`[Dm]עורו אחים`) begins with a Latin letter, so text editors show it left to right and the Hebrew words look out of order. Fix the display by adding an invisible right-to-left mark (U+200F) at the start of each Hebrew line:

```bash
python3 -m songbook.rtl songs/            # add marks (safe to run again)
python3 -m songbook.rtl --remove songs/   # take them out
```

The marks only affect how editors show the file; the parser ignores them. To type one by hand in a GTK editor such as xed: `Ctrl+Shift+U`, then `200f`, then `Space`.

See `songs/` for examples.

#### Hebrew example

[`songs/hava-nagila.cho`](songs/hava-nagila.cho), written with the Hebrew tags only:

<div dir="rtl">

```
{כותרת: הבה נגילה}
{מילים: עממי}
{לחן: עממי}
{שפה: עברית}
{פריטה: D X D U X U D U}

{תחילת בית}
[Am]הבה נגילה [E]הבה נגילה
[Am]הבה נגילה ו[E]נשמחה
{סוף בית}

{תחילת פזמון}
[Dm]עורו אחים [Am]בלב שמח
{סוף פזמון}

{הערה: חוזרים מההתחלה}
```

</div>

In the PDF (right to left; chord names, diagrams and strum arrows stay left to right):

<img src="docs/example/hava-nagila.png" alt="הבה נגילה rendered right to left: Am/E/Dm chord diagrams in a column on the left; title, credits with the strum arrows at the top left, verse and chorus with chords over the words" width="560">

## Tests

```bash
python3 tests/run.py
```

## Requirements

- Python 3.10+
- A LaTeX distribution with XeLaTeX or LuaLaTeX (needed for Hebrew)

## Roadmap

- [x] Plan
- [x] LaTeX prototype (Hebrew + English)
- [x] Parser and model
- [x] Chord diagrams and strumming arrows
- [x] Docx importer, text and chords (`python3 -m songbook.docx_import file.docx`)
- [ ] Docx importer: strumming arrows drawn as ink
- [ ] Web page: upload songs, download the PDF

## License

MIT. See [LICENSE](LICENSE).
