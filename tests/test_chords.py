import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from songbook.chords import chords_in, diagram_tex, shape_for, tex_label  # noqa: E402


def test_open_shapes():
    assert shape_for("Am") == (-1, 0, 2, 2, 1, 0)
    assert shape_for("G") == (3, 2, 0, 0, 0, 3)


def test_movable_barre():
    assert shape_for("F#m") == (2, 4, 4, 2, 2, 2)
    assert shape_for("Bb") == (-1, 1, 3, 3, 3, 1)


def test_alias_and_slash():
    assert shape_for("E4") == shape_for("Esus4")
    assert shape_for("C/B") == shape_for("C")


def test_unknown_chord_falls_back_to_name_only():
    assert shape_for("Xyz") is None
    assert diagram_tex("Xyz") == r"\chordscheme[name={Xyz}]"


def test_labels_escape_accidentals():
    assert tex_label("F#m") == r"F\ensuremath{\sharp}m"
    assert "#" not in diagram_tex("C#m")


def test_high_chords_get_position():
    assert "position=4" in diagram_tex("C#m")


def test_chords_in_order_unique():
    assert chords_in("[Am]a [E]b [Am]c") == ["Am", "E"]


def test_barre_detection():
    assert "barre" in diagram_tex("F")
    assert "barre" in diagram_tex("Bm")
    assert "barre" not in diagram_tex("D")  # xx0232: three fingers, not a barre
    assert "barre" not in diagram_tex("E4")
