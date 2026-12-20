import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from songbook.parser import ParseError, parse_dir, parse_line, parse_song  # noqa: E402


def raises(fn, *needles):
    try:
        fn()
    except ParseError as e:
        for n in needles:
            assert n in str(e), (n, str(e))
        return e
    raise AssertionError("expected ParseError")


def test_parse_line_segments():
    line = parse_line("[Am]hello [F]world")
    assert [(s.chord, s.text) for s in line.segments] == [("Am", "hello "), ("F", "world")]


def test_parse_line_text_before_first_chord_and_trailing_chord():
    line = parse_line("That [G]saved [D]")
    assert [(s.chord, s.text) for s in line.segments] == [(None, "That "), ("G", "saved "), ("D", "")]


def test_parse_line_chord_mid_word_hebrew():
    line = parse_line("[Am]הבה נגילה ו[E]נשמחה")
    assert line.chords == ["Am", "E"]
    assert line.text == "הבה נגילה ונשמחה"


def test_metadata_and_sections():
    s = parse_song("""{title: T}
{lyricist: L}
{composer: C}
{artist: P}
{strum: D U}
{sov: 1}
[Am]a
{eov}
{soc}
[F]b
{eoc}
{chorus}
""")
    assert s.title == "T" and s.lang == "en"
    assert s.meta == {"lyricist": "L", "composer": "C", "performer": "P"}
    assert s.strum == ["D U"]
    assert [(x.kind, x.label) for x in s.sections] == [("verse", "1"), ("chorus", None), ("chorus-ref", None)]
    assert s.chords == ["Am", "F"]


def test_implicit_verses_split_on_blank_lines():
    s = parse_song("{title: T}\n[C]a\nb\n\n[G]c\n")
    assert [len(x.lines) for x in s.sections] == [2, 1]
    assert all(x.kind == "verse" for x in s.sections)


def test_comments_and_file_comments():
    s = parse_song("{title: T}\n# ignored\n{c: x2}\nla\n")
    assert s.sections[0].lines[0].comment == "x2"
    assert s.sections[0].lines[1].text == "la"


def test_lang_detected_from_hebrew():
    assert parse_song("{title: שיר}\nלה\n").lang == "he"


def test_errors_have_line_numbers():
    raises(lambda: parse_song("la\n"), "missing {title")
    raises(lambda: parse_song("{title: T}\n{sov}\na\n"), ":2:", "never closed")
    raises(lambda: parse_song("{title: T}\n{sov}\n{eoc}\n"), ":3:", "start_of_verse")
    raises(lambda: parse_song("{title: T}\n{eov}\n"), ":2:", "without a matching")
    raises(lambda: parse_song("{title: T}\n{strum: D K}\n"), ":2:", "'K'")
    raises(lambda: parse_song("{title: T}\n{lang: fr}\n"), "lang must be")


def test_unknown_chord_and_directive_warn():
    s = parse_song("{title: T}\n{foo: bar}\n[Hm7b13]la\n")
    assert s.meta["foo"] == "bar"
    assert any("foo" in w for w in s.warnings)
    assert any("Hm7b13" in w for w in s.warnings)


def test_example_songs_dir():
    songs = parse_dir(ROOT / "songs")
    assert [s.title for s in songs] == ["Amazing Grace", "הבה נגילה"]
    assert songs[1].rtl and songs[1].chords == ["Am", "E", "Dm"]
    assert all(not s.warnings for s in songs)


def test_hebrew_directives_match_english():
    he = parse_song("""{כותרת: שיר}
{מילים: א}
{לחן: ב}
{ביצוע מקורי: ג}
{שפה: עברית}
{פריטה: D U}
{תחילת בית: 1}
[Am]לה
{סוף בית}
{תחילת_פזמון}
[F]לי
{סוף-פזמון}
{פזמון}
{הערה: פעמיים}
""")
    en = parse_song("""{title: שיר}
{lyricist: א}
{composer: ב}
{performer: ג}
{lang: he}
{strum: D U}
{start_of_verse: 1}
[Am]לה
{end_of_verse}
{start_of_chorus}
[F]לי
{end_of_chorus}
{chorus}
{comment: פעמיים}
""")
    assert he == en


def test_hebrew_lang_english_value():
    assert parse_song("{כותרת: Song}\n{שפה: אנגלית}\nla\n").lang == "en"


def test_hebrew_section_mismatch_error():
    raises(lambda: parse_song("{כותרת: ש}\n{תחילת בית}\n{סוף פזמון}\n"), ":3:", "start_of_verse")


def test_rtl_marks_ignored_by_parser():
    from songbook.rtl import RLM, add_marks
    text = "{כותרת: ש}\n{תחילת פזמון}\n[Dm]עורו אחים [Am]בלב שמח\n{סוף פזמון}\n"
    marked = add_marks(text)
    assert marked.count(RLM) == 4          # every line with Hebrew, tags included
    assert add_marks(marked) == marked     # idempotent
    assert parse_song(marked) == parse_song(text)


def test_columns_directive():
    assert parse_song("{title: T}\n{columns: 2}\nla\n").meta["columns"] == "2"
    assert parse_song("{כותרת: ש}\n{עמודות: 3}\nלה\n").meta["columns"] == "3"
    raises(lambda: parse_song("{title: T}\n{columns: 4}\n"), ":2:", "columns must be")


def test_image_fields():
    src = "{title: X}\n{image_desc: a boat at sea, watercolor}\n{image: images/x.png}\nla la\n"
    song = parse_song(src, "x.cho")
    assert song.meta["image_desc"] == "a boat at sea, watercolor"
    assert song.meta["image"] == "images/x.png"
    assert not song.warnings
    he = parse_song("{כותרת: X}\n{תיאור תמונה: a boat}\n{תמונה: images/x.png}\nלה לה\n", "x.cho")
    assert he.meta["image_desc"] == "a boat" and he.meta["image"] == "images/x.png"
