from datetime import UTC, datetime

import pytest

from app.services.query_parser import parse_query, stem

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "forms",
    [
        ["ტექნოლოგია", "ტექნოლოგიები", "ტექნოლოგიების", "ტექნოლოგიებში"],
        ["ბანკი", "ბანკის", "ბანკში", "ბანკებით"],
        ["ეკონომიკა", "ეკონომიკის", "ეკონომიკაში"],
        ["economy", "economic", "economics"],
        ["investment", "investments", "investing"],
        ["bank", "banks", "banking"],
    ],
)
def test_any_query_form_prefix_matches_every_inflected_form(forms):
    # Article text is not stemmed; the stemmed query word is used as a prefix (term:*).
    for query_word in forms:
        for text_word in forms:
            assert text_word.startswith(stem(query_word)), (query_word, text_word)


def test_short_words_are_not_over_stripped():
    assert stem("tbc") == "tbc"
    assert stem("გზა") == "გზა"
    assert stem("bus") == "bus"


def test_stop_words_and_time_window():
    p = parse_query("What happened with tourism this week?", now=NOW)
    assert p.terms == ["tourism"]
    assert p.tsquery == "tourism:*"
    assert p.date_from is not None and (NOW - p.date_from).days == 7


def test_georgian_question():
    p = parse_query("რა მოხდა დღეს ბანკებში?", now=NOW)
    assert p.terms == ["ბანკებში"]
    assert p.tsquery == "ბანკ:*"
    assert (NOW - p.date_from).days == 1


def test_tsquery_cannot_be_injected():
    p = parse_query("tourism & !(drop) | x:* <-> 'a'", now=NOW)
    assert p.tsquery is not None
    for ch in "&!()<>'":
        assert ch not in p.tsquery.replace(" | ", "")


def test_nothing_searchable():
    assert parse_query("what is the?", now=NOW).tsquery is None
