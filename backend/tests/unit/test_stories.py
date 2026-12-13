"""Story clustering rules, with synthetic vectors (no model download needed)."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from app.services.stories import (
    ClusterParams,
    Item,
    StoryClusterer,
    embedding_text,
    fingerprint,
    hours_outside,
    jaccard,
    representative,
    title_stems,
)
from app.services.story_rules import story_status, trend_score

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
DIM = 16


def unit(*components: float) -> np.ndarray:
    v = np.zeros(DIM, dtype=np.float32)
    v[: len(components)] = components
    return v / np.linalg.norm(v)


def mix(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """A vector with cosine ~w to `a`, moving towards `b`."""
    v = w * a + np.sqrt(max(1 - w * w, 0)) * b
    return v / np.linalg.norm(v)


E1 = unit(1)  # event 1 direction
E2 = unit(0, 1)  # unrelated event
NOISE = [unit(*([0] * k + [1])) for k in range(2, DIM)]

PARAMS = ClusterParams(
    threshold=0.62,
    cos_floor=0.50,
    anchor_floor=0.45,
    lexical_weight=0.40,
    time_weight=0.10,
    window_hours=72,
    max_span_hours=168,
)


def item(aid, vec, title="", publisher="bm.ge", hours=0.0) -> Item:
    return Item(aid, vec, title_stems(title), publisher, T0 + timedelta(hours=hours))


def test_title_stems_match_georgian_case_forms_and_keep_numbers():
    a = title_stems("ქედაში მაღაზიის სახურავი ჩაინგრა")
    b = title_stems("ქედის მაღაზიაში 1600 დაშავებული")
    assert "magaz" in a & b  # მაღაზიის / მაღაზიაში share a stem
    assert "1600" in b
    assert not any(s.startswith("sedeg") for s in title_stems("აფეთქების შედეგად"))  # stopword


def test_title_stems_match_names_across_scripts():
    ka = title_stems("შალვა პაპუაშვილი - ვეტოს უფლება მთავარი ინსტრუმენტია")
    en = title_stems("Shalva Papuashvili: The right of veto is the main instrument")
    assert {"salva", "papua"} <= ka & en
    assert "kobak" in title_stems("ირაკლი კობახიძე") & title_stems("Irakli Kobakhidze")


def test_jaccard_edges():
    assert jaccard(frozenset(), frozenset({"a"})) == 0.0
    assert jaccard(frozenset({"a", "b"}), frozenset({"a", "b"})) == 1.0


def test_same_event_across_publishers_is_grouped():
    c = StoryClusterer(PARAMS)
    s1, m1 = c.add(item(1, E1, "ქედაში მაღაზია ჩაინგრა", "interpressnews.ge"))
    s2, m2 = c.add(item(2, mix(E1, NOISE[0], 0.8), "ქედაში მაღაზიის ნანგრევები", "bm.ge", 2))
    assert m1 is None and m2 is not None
    assert s1 is s2
    assert s1.publishers == {"interpressnews.ge", "bm.ge"}


def test_cross_language_pair_matches_on_meaning_without_shared_words():
    c = StoryClusterer(PARAMS)
    s1, _ = c.add(item(1, E1, "Explosion at a factory in Serbia", "interpressnews.ge"))
    s2, m = c.add(item(2, mix(E1, NOISE[0], 0.75), "სერბეთში აფეთქება", "bm.ge", 3))
    assert m is not None and m.lexical == 0.0
    assert s1 is s2


def test_related_topic_but_different_event_is_not_grouped():
    """Same topic (cos 0.55) but nothing else in common stays apart."""
    c = StoryClusterer(PARAMS)
    s1, _ = c.add(item(1, E1, "Inflation in Georgia, November", "geostat.ge"))
    s2, m = c.add(item(2, mix(E1, E2, 0.55), "Unit value index of exports", "geostat.ge", 30))
    assert m is None and s1 is not s2


def test_shared_words_alone_never_match():
    """High title overlap but low semantic similarity (below cos_floor)."""
    c = StoryClusterer(PARAMS)
    c.add(item(1, E1, "Tbilisi City Hall approves budget for 2027"))
    _, m = c.add(item(2, mix(E1, E2, 0.4), "Tbilisi City Hall approves budget for 2027", hours=1))
    assert m is None


def test_outdated_story_is_not_joined():
    c = StoryClusterer(PARAMS)
    s1, _ = c.add(item(1, E1, "ქედაში მაღაზია ჩაინგრა"))
    s2, m = c.add(item(2, E1, "ქედაში მაღაზია ჩაინგრა", hours=PARAMS.window_hours + 1))
    assert m is None and s1 is not s2


def test_time_distance_lowers_the_score():
    c = StoryClusterer(PARAMS)
    c.add(item(1, E1, "a"))
    story = c.stories[0]
    near = item(2, mix(E1, NOISE[0], 0.7), hours=1)
    far = item(3, mix(E1, NOISE[0], 0.7), hours=70)
    from app.services.stories import score_match

    assert score_match(near, story, PARAMS).score > score_match(far, story, PARAMS).score


def test_anchor_stops_drift_through_a_chain():
    """Each article is close to the previous one, but the chain walks from event 1 to
    event 2. Centroid-only matching would absorb the whole chain."""
    c = StoryClusterer(PARAMS)
    chain = [mix(E1, E2, w) for w in (1.0, 0.92, 0.80, 0.62, 0.40, 0.15)]
    stories = [c.add(item(i, v, hours=i))[0] for i, v in enumerate(chain, 1)]
    first = stories[0]
    joined = [s is first for s in stories]
    assert joined[:2] == [True, True]
    assert not all(joined), "a drifting chain must not end up in one story"
    for m in first.members:
        assert float(m.vector @ first.anchor) >= PARAMS.anchor_floor


def test_story_span_is_bounded():
    c = StoryClusterer(PARAMS)
    first = None
    for i in range(10):  # one article every 48 h: always inside the 72 h window
        s, _ = c.add(item(i, E1, "ქედა", hours=48 * i))
        first = first or s
    assert (first.last - first.first) <= timedelta(hours=PARAMS.max_span_hours)
    assert len(c.stories) > 1


def test_incremental_assignment_updates_centroid_and_bounds():
    c = StoryClusterer(PARAMS)
    s, _ = c.add(item(1, E1, hours=5))
    before = s.centroid.copy()
    c.add(item(2, mix(E1, NOISE[0], 0.9), hours=1))
    assert s.first == T0 + timedelta(hours=1) and s.last == T0 + timedelta(hours=5)
    assert not np.allclose(before, s.centroid)
    assert np.isclose(np.linalg.norm(s.centroid), 1.0, atol=1e-5)


def test_two_editions_of_one_publisher_count_once():
    c = StoryClusterer(PARAMS)
    s, _ = c.add(item(1, E1, "Explosion in Serbia", "interpressnews.ge"))
    c.add(item(2, mix(E1, NOISE[0], 0.9), "აფეთქება სერბეთში", "interpressnews.ge", 1))
    assert len(s.members) == 2 and len(s.publishers) == 1


def test_near_duplicate_joins_same_story():
    c = StoryClusterer(PARAMS)
    s1, _ = c.add(item(1, E1, "ქედაში მაღაზიის სახურავი ჩაინგრა", "bm.ge"))
    s2, m = c.add(item(2, E1, "ქედაში მაღაზიის სახურავი ჩაინგრა", "bm.ge", 0.5))
    assert s1 is s2 and m.lexical == 1.0


def test_hours_outside_span():
    first, last = T0, T0 + timedelta(hours=10)
    assert hours_outside(T0 + timedelta(hours=5), first, last) == 0
    assert hours_outside(T0 - timedelta(hours=2), first, last) == 2
    assert hours_outside(T0 + timedelta(hours=13), first, last) == 3


def test_fingerprint_is_order_independent_and_changes_with_members():
    assert fingerprint([3, 1, 2]) == fingerprint([1, 2, 3])
    assert fingerprint([1, 2]) != fingerprint([1, 2, 3])


def test_representative_is_member_closest_to_centroid():
    c = StoryClusterer(PARAMS)
    s, _ = c.add(item(1, mix(E1, NOISE[0], 0.8)))
    c.add(item(2, E1, hours=1))
    c.add(item(3, mix(E1, NOISE[1], 0.8), hours=2))
    assert representative(s) == 2


@pytest.mark.parametrize(
    ("hours", "status"), [(1, "developing"), (12, "developing"), (13, "stable"), (80, "ended")]
)
def test_status_rule(hours, status):
    assert story_status(T0, T0 + timedelta(hours=hours)) == status


def test_trend_score_rewards_independent_publishers():
    assert trend_score(0, 0) == 0
    assert trend_score(4, 1) == 4
    assert trend_score(4, 3) == 8
    assert trend_score(4, 3) > trend_score(5, 1)


def test_embedding_text_drops_template_excerpts():
    title = "Inflation Rate in Georgia, November 2026"
    assert embedding_text(title, f"Official statistical release by Geostat: {title}") == (
        f"{title}."
    )
    assert embedding_text("ქედაში სახურავი ჩაინგრა", "დაშავდა ხუთი ადამიანი") == (
        "ქედაში სახურავი ჩაინგრა. დაშავდა ხუთი ადამიანი."
    )
    assert embedding_text("Title", None) == "Title."
