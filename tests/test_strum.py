import sys
from pathlib import Path

import importlib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
strum = importlib.import_module("songbook.strum")


def test_parse_tokens():
    assert strum.parse("d - D u | x") == ["D", "-", "D", "U", "|", "X"]


def test_parse_rejects_unknown():
    try:
        strum.parse("D K")
    except ValueError as e:
        assert "K" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_counts_skip_bar_lines():
    tex = strum.strum_tex("D U | D U")
    # counting restarts after the bar line: 1 & | 1 &
    assert tex.count("{1}") == 2 and tex.count("{2}") == 0 and tex.count(r"{\&}") == 2


def test_wrapped_ltr():
    assert strum.strum_tex("D").startswith(r"\LR{")


def test_group_gap_token():
    assert strum.parse("D D, D U") == ["D", "D", ",", "D", "U"]
    tex = strum.strum_tex("D D , D U")
    assert "{1}" not in tex            # no counts for grouped patterns
    assert tex.count("->") == 4
