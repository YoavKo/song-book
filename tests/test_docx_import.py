"""Importer tests. All texts are made up, so no song lyrics end up in the repo."""
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from songbook import docx_import as di  # noqa: E402
from songbook.parser import parse_song  # noqa: E402


def test_chord_line_detection():
    assert [c for _, c in di.chord_tokens("!Dm   !   Am")] == ["Dm", "Am"]
    assert [c for _, c in di.chord_tokens("!E! E4   !    FDm")] == ["E", "E4", "F", "Dm"]   # glued
    assert [c for _, c in di.chord_tokens("! 2/4B7 !C      Am")] == ["B7", "C", "Am"]         # time sig
    assert [c for _, c in di.chord_tokens("!Am/ F#    Am")] == ["Am/F#", "Am"]                # slash + space
    assert [c for _, c in di.chord_tokens("!Dm.  ! Bbmaj7! Ebdim7")] == ["Dm", "Bbmaj7", "Ebdim7"]
    assert di.chord_tokens("!Dm ֱ!") is not None          # stray niqqud is not Hebrew text
    assert di.chord_tokens("שלום עולם") is None
    assert di.chord_tokens("pimi aimi") is None


def test_merge_chords_snaps_to_words():
    assert di.merge_chords([(0, "Am"), (9, "E")], "אחת שתיים שלוש") == "[Am]אחת שתיים [E]שלוש"
    # chords keep their order even when two map to the same word
    assert di.merge_chords([(0, "Am"), (1, "E")], "אחת שתיים") == "[Am]אחת [E]שתיים"
    assert di.merge_chords([(0, "Am"), (3, "E")], "") == "[Am] [E]"


def test_credits_in_all_orders():
    def c(line):
        d = {}
        di.parse_credit(line, d)
        return d
    assert c("מילים: א ב") == {"מילים": "א ב"}
    assert c("מילים ולחן: א ב") == {"מילים": "א ב", "לחן": "א ב"}
    assert c("ביצוע מקורי :א ב") == {"ביצוע": "א ב"}
    assert c("מילים – א ב ,לחן – ג ד") == {"מילים": "א ב", "לחן": "ג ד"}
    assert c("מילים: א ב ,לחן ג ד") == {"מילים": "א ב", "לחן": "ג ד"}
    assert c("לחן , מילים ושירה – א ב") == {"מילים": "א ב", "לחן": "א ב", "ביצוע": "א ב"}
    assert c("א ב – שירה , מילים ולחן") == {"מילים": "א ב", "לחן": "א ב", "ביצוע": "א ב"}
    assert c("לחן: וביצוע -א ב") == {"לחן": "א ב", "ביצוע": "א ב"}


def test_capo_title():
    assert di.capo_title("סתם שיר -( גשר 3)") == "סתם שיר"
    assert di.capo_title("( גשר 3) שרים בלי גשר") == ""


SAMPLE = """
שיר ראשון
( גשר 2)
מילים: כותב א
לחן: מלחין ב
!Am   !   E
שורה אחת שתיים
פזמון
!Dm  !  Am
פזמון אחד שתיים
!pimi aimi!
3/4

1.  2.  3.  4
D.  K.  T.  K



שיר שני
גשר 3
זמר ג
!C  ! G
עוד שורה כאן
""".split("\n")


def test_split_songs_and_headers():
    songs = di.split_songs(SAMPLE)
    assert [s.title for s in songs] == ["שיר ראשון", "שיר שני"]
    assert songs[0].credits == {"מילים": "כותב א", "לחן": "מלחין ב"}
    assert songs[0].header == ["( גשר 2)"]
    assert songs[1].credits == {"ביצוע": "זמר ג"}      # name line after the capo note


def test_song_to_cho_parses():
    first = di.split_songs(SAMPLE)[0]
    cho = di.song_to_cho(first)
    assert "{תחילת פזמון}" in cho and "{סוף פזמון}" in cho
    assert "{הערה: pimi aimi}" in cho and "{הערה: 3/4}" in cho
    assert "# strum-raw: 1. 2. 3. 4 / D. K. T. K" in cho
    song = parse_song(cho)
    assert song.title == "שיר ראשון" and song.rtl
    assert song.chords == ["Am", "E", "Dm"]
    assert song.meta["lyricist"] == "כותב א"


def test_second_chorus_label_is_a_repeat():
    lines = ["פזמון", "!Am", "אחת", "", "!E", "שתיים", "פזמון", "!Dm", "שלוש"]
    out = di.body_to_cho(lines)
    assert out.count("{תחילת פזמון}") == 1 and "{פזמון}" in out


def _make_docx(path: Path, paragraphs: list[str]) -> None:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(
        "<w:p><w:r>" + "<w:br/>".join(f"<w:t xml:space=\"preserve\">{part}</w:t>" for part in p.split("\n"))
        + "</w:r></w:p>" for p in paragraphs)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document {ns}><w:body>{body}</w:body></w:document>')


def test_import_docx_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        docx = Path(tmp) / "t.docx"
        # chord line and lyric in one paragraph (line break), with an LRM mark as in the real file
        _make_docx(docx, ["שיר בדיקה", "מילים: כותב א", "!Am‎  ! E\nשורה אחת שתיים"])
        files = di.import_docx(docx, Path(tmp) / "out")
        assert len(files) == 1 and files[0].name == "001-שיר-בדיקה.cho"
        song = parse_song(files[0].read_text(encoding="utf-8"))
        assert song.chords == ["Am", "E"]
        assert not song.warnings
