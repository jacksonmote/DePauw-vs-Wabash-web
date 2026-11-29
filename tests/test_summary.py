"""The series summary under the all-sports totals: who leads which sports, in short sentences from the data."""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
from test_render import build, game, sport, text_of  # noqa: E402


def games(depauw, wabash, ties=0, first_year=2000):
    """That many wins, losses and ties, two days apart, in a stable order."""
    results = ["W"] * depauw + ["L"] * wabash + ["T"] * ties
    return [game((dt.date(first_year, 1, 1) + dt.timedelta(days=2 * i)).isoformat(), r, 7 if r == "W" else 3 if r == "L" else 7, 3 if r == "W" else 7, "home")
            for i, r in enumerate(results)]


def bell_games(depauw, wabash, ties=0):
    """That many Bell games, one a season from 1932 on (only a season's first game counts for the Bell)."""
    results = games(depauw, wabash, ties)
    return [{**g, "date": f"{1932 + i}-11-15"} for i, g in enumerate(results)]


def sports(spec):
    """spec: (key, name, depauw wins, wabash wins, ties) in page order -> sports dict as render reads it."""
    return {key: sport(key, name, games(d, w, t)) for key, name, d, w, t in spec}


def football_with_bell(pre_1932_depauw, pre_1932_wabash, bell_depauw, bell_wabash, bell_ties=0):
    """A football record: some games before the Bell era (1932 on) and the Bell-era record asked for."""
    early = games(pre_1932_depauw, pre_1932_wabash, first_year=1890)
    bell = bell_games(bell_depauw, bell_wabash, bell_ties)
    return sport("football", "Football", early + bell)


CURRENT = [("football", "Football", 59, 63, 9), ("mens-basketball", "Men's Basketball", 133, 100, 1),
           ("baseball", "Baseball", 155, 156, 3), ("mens-soccer", "Men's Soccer", 41, 18, 6),
           ("mens-lacrosse", "Men's Lacrosse", 12, 0, 0), ("mens-tennis", "Men's Tennis", 115, 7, 1)]


def current_sports():
    s = sports(CURRENT)
    # the Bell era (1932 on) through the 2025 season: Wabash 44, DePauw 43, 6 ties; the earlier games make the all-time record
    s["football"] = sport("football", "Football", games(16, 19, 3, first_year=1890) + bell_games(43, 44, 6))
    assert (s["football"]["record"]["depauw_wins"], s["football"]["record"]["wabash_wins"]) == (59, 63)
    return s


def test_the_current_series_reads_like_the_example():
    assert render.series_summary(current_sports()) == (
        "Wabash leads in football and baseball. DePauw leads the other four. Wabash leads the Bell era.")
    # with a seventh sport and a level Bell era, the maintainer's own example, word for word
    seven = current_sports()
    seven["mens-swimming-and-diving"] = sport("mens-swimming-and-diving", "Men's Swimming and Diving", games(27, 13))
    seven["football"] = sport("football", "Football", games(16, 19, 3, first_year=1890) + bell_games(44, 44, 6))
    assert render.series_summary(seven) == (
        "Wabash leads in football and baseball. DePauw leads the other five. The Bell era is dead even.")


def test_the_committed_data_gives_sentences_that_match_its_own_records():
    data = json.loads((ROOT / "data" / "series.json").read_text(encoding="utf-8"))
    text = render.series_summary(data["sports"])
    sentences = [part.rstrip(".") for part in text.split(". ")]
    leads, tied = {"DePauw": [], "Wabash": []}, []
    for key, s in data["sports"].items():
        r = s["record"]
        if r["depauw_wins"] == r["wabash_wins"]:
            tied += [key] if s["games"] else []
        else:
            leads["DePauw" if r["depauw_wins"] > r["wabash_wins"] else "Wabash"].append(key)
    for school, keys in leads.items():
        said = [part for part in sentences if part.startswith(f"{school} leads") and "Bell era" not in part]
        assert len(said) == (1 if keys else 0)
        if not keys:
            continue
        if " the other " in said[0] or " all " in said[0]:              # a count stands for the names
            assert render.number_word(len(keys)) in said[0].split()
        elif " both " not in said[0]:
            assert all(render.sport_word(data["sports"][k]["name"]) in said[0] for k in keys)
    assert all(render.sport_word(data["sports"][k]["name"]) in text.lower() for k in tied)
    assert ("tied" in text) == bool(tied)


def test_a_tied_sport_is_listed_separately_not_given_to_either_school():
    s = sports([("mens-basketball", "Men's Basketball", 10, 10, 0), ("baseball", "Baseball", 5, 3, 0),
                ("mens-soccer", "Men's Soccer", 2, 2, 1)])
    assert render.series_summary(s) == "Basketball and soccer are tied. DePauw leads in baseball."
    one = sports([("baseball", "Baseball", 2, 2, 0), ("mens-lacrosse", "Men's Lacrosse", 3, 0, 0)])
    assert render.series_summary(one) == "Baseball is tied. DePauw leads in lacrosse."
    between = sports([("mens-golf", "Men's Golf", 1, 2, 0), ("mens-soccer", "Men's Soccer", 2, 2, 0),
                      ("baseball", "Baseball", 5, 3, 0), ("mens-tennis", "Men's Tennis", 5, 3, 0)])
    assert render.series_summary(between) == "Wabash leads in golf. Soccer is tied. DePauw leads the other two."


def test_everything_tied_has_no_leader_sentence():
    assert render.series_summary(sports([("baseball", "Baseball", 2, 2, 0)])) == "Baseball is tied."
    two = [("baseball", "Baseball", 2, 2, 0), ("mens-soccer", "Men's Soccer", 1, 1, 0)]
    assert render.series_summary(sports(two)) == "Both sports are tied."
    three = two + [("mens-tennis", "Men's Tennis", 4, 4, 1)]
    assert render.series_summary(sports(three)) == "All three sports are tied."


def test_a_school_that_leads_every_sport_is_said_to_lead_them_all():
    two = [("baseball", "Baseball", 3, 2, 0), ("mens-soccer", "Men's Soccer", 2, 1, 0)]
    assert render.series_summary(sports(two)) == "DePauw leads in both sports."
    three = two + [("mens-tennis", "Men's Tennis", 4, 1, 1)]
    assert render.series_summary(sports(three)) == "DePauw leads in all three sports."
    assert render.series_summary(sports([(k, n, w, d, t) for k, n, d, w, t in three])) == "Wabash leads in all three sports."


def test_a_sport_with_no_games_is_not_called_tied():
    s = sports([("baseball", "Baseball", 2, 1, 0)])
    s["mens-golf"] = {**sport("mens-golf", "Men's Golf", games(1, 0)), "games": [], "record": {"depauw_wins": 0, "wabash_wins": 0, "ties": 0}}
    assert render.series_summary(s) == "DePauw leads in baseball."


def test_the_bell_era_gets_a_sentence_of_its_own_whoever_leads_football():
    # Wabash leads football all-time (60-55) but DePauw leads the Bell era (30-20 over 50 games since 1932).
    s = {"football": football_with_bell(25, 40, 30, 20)}
    assert (s["football"]["record"]["depauw_wins"], s["football"]["record"]["wabash_wins"]) == (55, 60)
    assert render.series_summary(s) == "Wabash leads in football. DePauw leads the Bell era."
    # and the other way round
    s = {"football": football_with_bell(40, 20, 10, 25)}
    assert render.series_summary(s) == "DePauw leads in football. Wabash leads the Bell era."
    # the same school leads both
    s = {"football": football_with_bell(40, 20, 25, 10)}
    assert render.series_summary(s) == "DePauw leads in football. DePauw leads the Bell era."


def test_a_level_bell_era_is_dead_even():
    s = {"football": football_with_bell(30, 5, 10, 10, 2)}
    assert render.series_summary(s) == "DePauw leads in football. The Bell era is dead even."


def test_when_football_is_tied_the_bell_era_still_has_its_sentence():
    s = {"football": football_with_bell(20, 10, 5, 15), "baseball": sport("baseball", "Baseball", games(3, 1))}
    assert (s["football"]["record"]["depauw_wins"], s["football"]["record"]["wabash_wins"]) == (25, 25)
    assert render.series_summary(s) == "Football is tied. DePauw leads in baseball. Wabash leads the Bell era."
    s = {"football": football_with_bell(5, 5, 10, 10)}
    assert render.series_summary(s) == "Football is tied. The Bell era is dead even."


def test_without_football_there_is_no_bell_sentence():
    assert render.series_summary(sports([("baseball", "Baseball", 3, 1, 0)])) == "DePauw leads in baseball."


def test_the_school_with_fewer_sports_is_named_first_and_the_page_order_breaks_a_tie():
    # (golf stands in for football here, so that no Bell sentence follows)
    s = sports([("mens-golf", "Men's Golf", 1, 2, 0), ("mens-basketball", "Men's Basketball", 5, 1, 0),
                ("baseball", "Baseball", 1, 2, 0)])
    assert render.series_summary(s) == "DePauw leads in basketball. Wabash leads the other two."
    s = sports([("mens-basketball", "Men's Basketball", 5, 1, 0), ("mens-golf", "Men's Golf", 1, 2, 0)])
    assert render.series_summary(s) == "DePauw leads in basketball. Wabash leads in golf."
    s = sports([("mens-golf", "Men's Golf", 1, 2, 0), ("mens-basketball", "Men's Basketball", 5, 1, 0),
                ("baseball", "Baseball", 1, 2, 0), ("mens-soccer", "Men's Soccer", 2, 1, 0)])
    assert render.series_summary(s) == "Wabash leads in golf and baseball. DePauw leads the other two."
    s = sports([("mens-golf", "Men's Golf", 1, 2, 0), ("mens-basketball", "Men's Basketball", 1, 5, 0),
                ("baseball", "Baseball", 1, 2, 0), ("mens-soccer", "Men's Soccer", 2, 1, 0),
                ("mens-lacrosse", "Men's Lacrosse", 2, 0, 0), ("mens-tennis", "Men's Tennis", 9, 1, 0),
                ("mens-swimming-and-diving", "Men's Swimming and Diving", 3, 1, 0)])
    assert render.series_summary(s) == ("Wabash leads in golf, basketball, and baseball. "
                                        "DePauw leads the other four.")              # a list of three takes a serial comma


def test_it_updates_by_itself_when_results_change():
    s = sports([("baseball", "Baseball", 2, 2, 0)])
    assert render.series_summary(s) == "Baseball is tied."
    s = sports([("baseball", "Baseball", 3, 2, 0)])
    assert render.series_summary(s) == "DePauw leads in baseball."


def test_no_count_in_the_summary_is_typed_in():
    """"the other five" is counted from the records: a word up to twelve, digits after that."""
    many = [(f"sport-{i}", f"Sport {chr(65 + i)}", 2, 1, 0) for i in range(13)]
    s = sports([("mens-golf", "Men's Golf", 1, 2, 0)] + many)
    assert render.series_summary(s) == "Wabash leads in golf. DePauw leads the other 13."
    assert render.series_summary(sports([("mens-golf", "Men's Golf", 1, 2, 0)] + many[:12])).endswith("leads the other twelve.")


def test_the_sentence_sits_under_the_all_sports_totals_and_before_the_cards(tmp_path):
    _, page = build(tmp_path, {"football": football_with_bell(40, 20, 10, 25), "mens-basketball": sport(
        "mens-basketball", "Men's Basketball", games(1, 3))})
    meta = page.index('class="overall-meta"')
    summary = page.index('class="series-summary"')
    assert meta < summary < page.index('class="not-included"') < page.index('class="sport"')
    assert "DePauw leads in football. Wabash leads in basketball. Wabash leads the Bell era." in text_of(page)


def test_lists_of_three_or_more_use_a_serial_comma():
    assert render.join_and(["a"]) == "a"
    assert render.join_and(["a", "b"]) == "a and b"
    assert render.join_and(["a", "b", "c"]) == "a, b, and c"
    assert render.join_and(["a", "b", "c", "d"]) == "a, b, c, and d"
