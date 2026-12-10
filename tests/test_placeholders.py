"""Wabash's placeholder dates (merge.is_placeholder): Jan 1 to Jan 3 means "no date" only in seasons up to
merge.PLACEHOLDER_LAST_SEASON. A later row on those days is a real game and is merged by its date."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge  # noqa: E402
from test_merge import MONTHS, both_schools, g  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LAST = merge.PLACEHOLDER_LAST_SEASON
WINTER = MONTHS["mens-basketball"]


def on_a_placeholder_day(row: dict) -> bool:
    return tuple(int(x) for x in row["date"].split("-")[1:]) in merge.PLACEHOLDER_DAYS


def stand_ins(depauw: list, wabash: list) -> list:
    """Wabash's rows on Jan 1 to Jan 3 that are no real date, told from real games on those days by what a real game
    has and they do not: a site, or a row on DePauw's page within the date window. A row with a site counts only
    when DePauw's page has its game (same season and score) on another day. Whatever season the row is in."""
    def is_stand_in(row):
        near = [x for x in depauw if merge.day_gap(x["date"], row["date"]) <= merge.MAX_DATE_GAP_DAYS]
        elsewhere = any(merge.season_key(x) == merge.season_key(row) and merge.score(x) == merge.score(row) for x in depauw)
        return not near and (not row["site"] or elsewhere)
    return [row for row in wabash if on_a_placeholder_day(row) and is_stand_in(row)]


# ---- the number -------------------------------------------------------------------------------- #

def test_the_last_placeholder_season_is_the_newest_one_on_wabashs_captured_pages():
    newest = {}
    for key in MONTHS:
        depauw, wabash = both_schools(key)
        if rows := stand_ins(depauw, wabash):
            newest[key] = max(merge.season_key(row) for row in rows)
            # and the test's way of telling them apart misses none of the rows the merge takes as undated
            assert len(rows) == sum(merge.is_placeholder(row) for row in wabash), key
    assert max(newest.values()) == LAST and newest["mens-tennis"] == LAST


def test_no_placeholder_later_than_the_last_season_is_in_the_live_data():
    # A rule, not a count: it holds whatever the bot adds, a real game on Jan 2 included (see the tests below). If it
    # fails, Wabash's page has a new undated row in a later season: read it, then raise the number if it has no date.
    depauw, wabash = (json.loads((ROOT / "data" / f"{school}.json").read_text(encoding="utf-8"))["sports"]
                      for school in ("depauw", "wabash"))
    later = [(key, row["date"], row["season"]) for key, sport in wabash.items()
             for row in stand_ins(depauw.get(key, {"games": []})["games"], sport["games"]) if merge.season_key(row) > LAST]
    assert later == []


def test_a_later_placeholder_is_caught_and_a_real_early_january_game_is_not():
    undated = g("2005-01-01", 70, 60, loc="neutral")
    assert stand_ins([], [undated]) == [undated]                                    # no site, and no DePauw row
    placed = g("2005-01-01", 70, 60, loc="away", site="Crawfordsville, IN")
    assert stand_ins([g("2005-02-11", 70, 60)], [placed]) == [placed]               # DePauw has the game in February
    for depauw in ([], [g("2005-01-01", 70, 60)], [g("2005-01-02", 71, 60)], [g("2005-02-11", 80, 60)]):
        assert stand_ins(depauw, [placed]) == []                                    # a real game, posted by one or both
    assert stand_ins([g("2005-01-01", 70, 60)], [undated]) == []                    # DePauw's page confirms the day


# ---- what the limit does ----------------------------------------------------------------------- #

@pytest.mark.parametrize("season, date, expected", [
    (str(LAST), f"{LAST}-01-01", True), (f"{LAST - 1}-{LAST % 100:02d}", f"{LAST}-01-03", True),
    (f"{LAST}-{(LAST + 1) % 100:02d}", f"{LAST + 1}-01-01", False), (str(LAST + 1), f"{LAST + 1}-01-02", False),
    ("2026-2027", "2027-01-02", False)])
def test_jan_1_to_3_is_a_placeholder_only_up_to_the_last_season(season, date, expected):
    assert merge.is_placeholder(g(date, season=season)) is expected


def early_january(wabash_score, *later):
    """A game on Jan 2, 2027 that DePauw lists as 70-60, with any later games both pages list."""
    return ([g("2027-01-02", 70, 60, season="2026-27"), *later],
            [g("2027-01-02", *wabash_score, season="2026-2027"), *later])


@pytest.mark.parametrize("later", [(), (g("2028-01-08", 80, 60, season="2027-28"),)], ids=["that season", "a season later"])
def test_a_disputed_game_in_early_january_counts_once_that_season_and_every_season_after(later):
    r = merge.merge_sport(*early_january((71, 60), *later), season_months=WINTER)
    assert len(r.games) == 1 + len(later) and r.stats["both"] == len(r.games)
    assert r.games[0]["disputed"] is True and "date_known" not in r.games[0]
    assert r.games[0]["wabash_version"] == {"result": "W", "depauw": 71, "wabash": 60}


def test_a_game_in_early_january_that_only_wabash_has_posted_is_dated():
    _, wabash = early_january((70, 60))
    [game] = merge.merge_sport([], wabash, season_months=WINTER).games
    assert (game["date"], game["source"]) == ("2027-01-02", "wabash") and "date_known" not in game


def test_a_game_a_day_apart_in_early_january_is_one_game_with_both_dates_shown():
    [game] = merge.merge_sport([g("2027-01-04", 70, 60, season="2026-27")],
                               [g("2027-01-03", 70, 60, season="2026-2027")], season_months=WINTER).games
    assert (game["date"], game["wabash_date"], game["date_differs"]) == ("2027-01-04", "2027-01-03", True)


def test_two_early_january_rows_left_unmatched_are_listed_for_a_person_to_check():
    r = merge.merge_sport([g("2027-01-06", 70, 60, season="2026-27")],
                          [g("2027-01-02", 50, 60, season="2026-2027")], season_months=WINTER)
    assert [(m["days"], m["same_score"]) for m in merge.near_misses(r)] == [(4, False)]


def test_a_found_date_is_refused_on_a_believed_early_january_row(tmp_path):
    path = tmp_path / "overrides.json"
    path.write_text(json.dumps({"schema_version": 1, "sports": {"mens-basketball": {"found": [
        {"school": "wabash", "row": {"date": "2027-01-02", "score": "70-60"}, "date": "2027-01-09", "reason": "x",
         "sources": [{"label": "x", "url": "https://example.org/"}]}]}}}), encoding="utf-8")
    with pytest.raises(merge.MergeError, match=r"the page lists a usable date for that row \(2027-01-02\)"):
        merge.merge_sport([], early_january((70, 60))[1], season_months=WINTER,
                          rules=merge.load_overrides(path)["mens-basketball"])


def test_the_how_it_works_page_prints_a_later_early_january_date_in_full():
    import howitworks
    assert "row for 1920 (" in howitworks.row_words("wabash", {"date": "1920-01-01", "score": (5, 8)})
    assert "row for Jan 2, 2027 (" in howitworks.row_words("wabash", {"date": "2027-01-02", "score": (70, 60)})
