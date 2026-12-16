# Song Book

Generate a printable PDF songbook from a directory of plain-text song files. Supports Hebrew and English lyrics, guitar chords over the words, chord diagrams, and strumming-pattern arrows.

> Status: planning. See [PLAN.md](PLAN.md) for the design and phases.

## How it works

1. Write one `.cho` file per song (ChordPro-style, chords as `[Am]`).
2. Point the tool at the directory.
3. Get a PDF typeset with LaTeX, based on [great-latex-songbook](https://github.com/jpesce/great-latex-songbook).

```bash
songbook build ./songs -o book.pdf
```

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

Supported fields: `title`, `lyricist`, `composer`, `performer`, `lang` (`he` or `en`), `strum`.

## Requirements

- Python 3.10+
- A LaTeX distribution with XeLaTeX or LuaLaTeX (needed for Hebrew)

## Roadmap

- [x] Plan
- [ ] LaTeX prototype (Hebrew + English)
- [ ] Parser and model
- [ ] Chord diagrams and strumming arrows
- [ ] Docx importer (`tools/import_docx.py`)
- [ ] Web page: upload songs, download the PDF

## License

MIT. See [LICENSE](LICENSE).
