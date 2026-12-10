"""Wabash's placeholder dates (merge.is_placeholder): Jan 1 to Jan 3 means "no date" only in seasons up to
merge.PLACEHOLDER_LAST_SEASON. A later row on those days is a real game and is merged by its date.

A later row that may have no real date after all (merge.late_stand_ins) fails a pull request, and in production it is a
warning that names the row: the run ends red and every sport still updates (Jackson, 2026-12-09)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge  # noqa: E402
import scrape  # noqa: E402
from merge import stand_ins  # noqa: E402
from test_gameday import named_step, needs_bash, workflow_jobs  # noqa: E402
from test_merge import MONTHS, both_schools, g  # noqa: E402
from test_merged_page import KEEP_LAST_GOOD, series_is_the_merge  # noqa: E402
from test_scrape import both_dir, fixture_dir  # noqa: E402,F401  (pytest fixtures)

ROOT = Path(__file__).resolve().parent.parent
LAST = merge.PLACEHOLDER_LAST_SEASON
WINTER = MONTHS["mens-basketball"]


def no_late_stand_ins(data: Path, in_production: bool) -> list:
    """Check that no row of data/wabash.json after the last placeholder season looks like a placeholder, and return
    the ones that do, which only `in_production` allows: there the scraper names them and the run ends red."""
    depauw, wabash = (json.loads((data / f"{school}.json").read_text(encoding="utf-8"))["sports"]
                      for school in ("depauw", "wabash"))
    later = [(key, row["date"]) for key, sport in wabash.items()
             for row in merge.late_stand_ins(depauw.get(key, {"games": []})["games"], sport["games"])]
    assert in_production or later == []
    return later


# ---- the number -------------------------------------------------------------------------------- #

def test_the_last_placeholder_season_is_the_newest_one_on_wabashs_captured_pages():
    newest = {}
    for key in MONTHS:
        depauw, wabash = both_schools(key)
        if rows := stand_ins(depauw, wabash):
            newest[key] = max(merge.season_key(row) for row in rows)
            # and stand_ins misses none of the rows the merge takes as undated
            assert len(rows) == sum(merge.is_placeholder(row) for row in wabash), key
    assert max(newest.values()) == LAST and newest["mens-tennis"] == LAST


def test_no_placeholder_later_than_the_last_season_is_in_the_live_data():
    # If it fails, Wabash's page has a row on Jan 1 to Jan 3 of a later season with nothing to confirm the day: read
    # it, then raise the number if it has no date. A real game with no site yet can cause it until DePauw's page lists
    # the game, so in production (the update workflow's test step) it never stops the updates: see the tests below.
    no_late_stand_ins(ROOT / "data", os.environ.get("MERGE_FAILURES") == KEEP_LAST_GOOD)


def test_a_later_placeholder_is_caught_and_a_real_early_january_game_is_not():
    undated = g("2005-01-01", 70, 60, loc="neutral")
    assert stand_ins([], [undated]) == [undated]                                    # no site, and no DePauw row
    placed = g("2005-01-01", 70, 60, loc="away", site="Crawfordsville, IN")
    assert stand_ins([g("2005-02-11", 70, 60)], [placed]) == [placed]               # DePauw has the game in February
    for depauw in ([], [g("2005-01-01", 70, 60)], [g("2005-01-02", 71, 60)], [g("2005-02-11", 80, 60)]):
        assert stand_ins(depauw, [placed]) == []                                    # a real game, posted by one or both
    assert stand_ins([g("2005-01-01", 70, 60)], [undated]) == []                    # DePauw's page confirms the day
    # a rematch on Jan 1 that ends like the December game, before DePauw's page has it: both are real
    december = g("2004-12-04", 70, 60, season="2004-05")
    assert stand_ins([december], [december, {**placed, "season": "2004-05"}]) == []


# ---- a late one in production: named, red, and nothing stopped ------------------------------------ #

def files_with_a_real_game_that_looks_late(both_dir, out):
    """The two schools' captured pages merged, then a real basketball game of Jan 2, 2027 that only Wabash has posted,
    with no site, put in its saved copy. Returns the good series.json and the new saved copy's path."""
    args = ["--output", str(out / "series.json"), "--upcoming-output", str(out / "upcoming.json")]
    assert scrape.main(["--fixtures", str(both_dir), *args]) == 0
    good = json.loads((out / "series.json").read_text(encoding="utf-8"))["sports"]
    path = out / "wabash.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    games = saved["sports"]["mens-basketball"]["games"]
    games.append({**games[-1], **g("2027-01-02", 70, 60, loc="home", season="2026-2027"), "site": ""})
    path.write_text(json.dumps(saved), encoding="utf-8")
    return good, ["--remerge-only", *args]


def test_a_real_game_with_no_site_never_stops_an_update_and_is_named_for_the_report(both_dir, tmp_path, monkeypatch, capsys):
    good, remerge = files_with_a_real_game_that_looks_late(both_dir, tmp_path)
    late = tmp_path / "late-dates.txt"
    monkeypatch.setenv("LATE_DATES_FILE", str(late))
    assert scrape.main(remerge) == 0                                                # a warning, not a failure
    now = json.loads((tmp_path / "series.json").read_text(encoding="utf-8"))["sports"]
    [game] = [x for x in now["mens-basketball"]["games"] if x["date"] == "2027-01-02"]
    assert game["source"] == "wabash" and "date_known" not in game                  # it counts, on its own day
    assert now["mens-basketball"]["games_played"] == good["mens-basketball"]["games_played"] + 1
    assert {k: v for k, v in now.items() if k != "mens-basketball"} == {k: v for k, v in good.items() if k != "mens-basketball"}
    assert late.read_text(encoding="utf-8") == "Men's Basketball 2027-01-02\n"
    assert "WARN Men's Basketball Wabash  2027-01-02" in capsys.readouterr().out
    # the production tests pass on these files; a pull request's fail, and name the row
    assert series_is_the_merge(tmp_path, keep_last_good=True) == []
    assert no_late_stand_ins(tmp_path, in_production=True) == [("mens-basketball", "2027-01-02")]
    with pytest.raises(AssertionError):
        no_late_stand_ins(tmp_path, in_production=False)


def test_the_warning_clears_itself_in_the_run_that_reads_the_confirming_row(both_dir, tmp_path, monkeypatch):
    _, remerge = files_with_a_real_game_that_looks_late(both_dir, tmp_path)
    late = tmp_path / "late-dates.txt"
    monkeypatch.setenv("LATE_DATES_FILE", str(late))
    assert scrape.main(remerge) == 0 and late.read_text(encoding="utf-8")
    path = tmp_path / "depauw.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    games = saved["sports"]["mens-basketball"]["games"]
    games.append({**games[-1], **g("2027-01-02", 70, 60, loc="home", season="2026-27")})
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert scrape.main(remerge) == 0 and late.read_text(encoding="utf-8") == ""      # the same file, written afresh


def test_looking_for_late_dates_never_raises_and_needs_no_file(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("LATE_DATES_FILE", raising=False)
    cfg = {"sports": [{"key": "a", "name": "A"}, {"key": "b", "name": "B"}, {"key": "c", "name": "C"}]}
    raw = {"depauw": {}, "wabash": {"a": {"games": [{"date": "not a date"}]},
                                    "b": {"games": [g("2027-01-02", 70, 60, season="2026-2027")]}}}
    scrape.note_late_dates(cfg, raw)                                                 # an older workflow, or by hand
    late = tmp_path / "late-dates.txt"
    scrape.note_late_dates(cfg, raw, str(late))
    assert late.read_text(encoding="utf-8") == "B 2027-01-02\n"                      # the odd row stops nothing
    assert "WARN A: the Jan 1 to Jan 3 rows could not be checked" in capsys.readouterr().out


def test_the_remerge_and_scrape_steps_write_the_file_the_summary_reads():
    for name in ("Re-merge series.json from the saved copies", "Scrape"):
        assert named_step(name)["env"]["LATE_DATES_FILE"] == "${{ runner.temp }}/late-dates.txt"
    assert '"$RUNNER_TEMP/late-dates.txt"' in named_step("Summarize")["run"]
    assert workflow_jobs()["build"]["outputs"]["late_dates"] == "${{ steps.summary.outputs.late_dates }}"


def shell(script, tmp_path, **env):
    return subprocess.run(
        ["bash", "-e", "-c", script],
        env={"PATH": os.environ["PATH"], "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(tmp_path / "output"),
             "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), **env},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", check=False)


@needs_bash
@pytest.mark.parametrize("found", ["Men's Basketball 2027-01-02\nBaseball 2030-01-01\n", ""], ids=["two", "none"])
def test_the_summary_names_a_late_date_and_only_then_counts_a_problem(tmp_path, found):
    (tmp_path / "late-dates.txt").write_bytes(found.encode("utf-8"))
    result = shell(named_step("Summarize")["run"], tmp_path, SCRAPE="success", COMMIT="success", REMERGE="success")
    assert result.returncode == 0, result.stderr
    names = "Baseball 2030-01-01, Men's Basketball 2027-01-02" if found else ""
    assert (tmp_path / "output").read_text(encoding="utf-8").splitlines() == [
        f"problems={'true' if found else 'false'}", "scrape=ok", "commit=ok", "blocked=", "merge_failed=",
        f"late_dates={names}"]
    assert result.stdout.startswith("::warning title=Placeholder date::") == bool(found)
    assert (tmp_path / "summary").exists() == bool(found)
    if found:
        text = (tmp_path / "summary").read_text(encoding="utf-8")
        assert f"may stand for no date: {names}. Nothing was stopped" in text and "every sport still updates" in text


@needs_bash
def test_the_report_names_a_late_date_and_fails_the_run(tmp_path):
    result = shell(workflow_jobs()["report"]["steps"][0]["run"], tmp_path, SCRAPE="ok", VALIDATION="ok",
                   VALIDATE_JOB="success", COMMIT="ok", BLOCKED="", MERGE_FAILED="", LATE_DATES="Men's Basketball 2027-01-02")
    assert result.returncode == 1
    assert result.stdout.splitlines() == [line for line in result.stdout.splitlines() if "Men's Basketball 2027-01-02. Nothing was stopped" in line]
    assert result.stdout


def test_the_docs_say_a_late_placeholder_warns_in_production_and_fails_a_pull_request():
    for name in ("README.md", "AGENTS.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "may be a real game, so it never stops an update" in text, name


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
