"""One stale ruling or one odd row on a school's page never stops every sport's updates (review finding M1 of
Nov 23, 2026, with Jackson's decisions 7 and 8).

Decision 8: in production a sport whose merge raises keeps its last good data while the other sports update and
deploy, and the run still ends red and names the sport; the pull-request checks stay hard. Decision 7: a result
letter its own score cannot support (a win at a level score, a tie at different scores) fails that page's check at
parse time, so that school keeps its last good games for the sport."""
import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge  # noqa: E402
import render  # noqa: E402
import review  # noqa: E402
import scrape  # noqa: E402
from test_gameday import needs_bash, named_step, workflow_jobs  # noqa: E402
from test_merge import g as merge_game, merged  # noqa: E402
from test_merged_page import KEEP_LAST_GOOD, series_is_the_merge  # noqa: E402
from test_overrides import same, write  # noqa: E402
from test_real_data_invariants import result_problems  # noqa: E402
from test_scrape import both_dir, fixture_dir, parse  # noqa: E402,F401  (pytest fixtures)

FIX = ROOT / "tests" / "fixtures"
WORKFLOWS = ROOT / ".github" / "workflows"
FAILED_FILE = "${{ runner.temp }}/merge-failed.txt"


# ---- decision 7: a letter its score cannot support fails the page ----------------------------------------- #

LACROSSE = (FIX / "mens-lacrosse.html").read_text(encoding="utf-8")
ROW = "<span> W 9 - 8 </span>"          # the fixture's first DePauw win, in a cell with the class "score W"
CELL = 'score W" data-label="Score"><div class="flex large-flex large-flex-align-center large-flex-justify-end">'        '<span class="hide-on-medium-down text-italic post-score"></span>' + ROW


def with_row(text, letter=None):
    """The fixture with that row's score text (and its cell's class, when the letter changes) replaced."""
    assert LACROSSE.count(CELL) == 1
    return LACROSSE.replace(CELL, CELL.replace("score W", f"score {letter or 'W'}").replace(ROW, f"<span> {text} </span>"))


@pytest.mark.parametrize(("letter", "text"), [("W", "W 8 - 8"), ("L", "L 8 - 8"), ("T", "T 9 - 8")])
def test_a_result_letter_its_own_score_cannot_support_fails_the_page(letter, text):
    html = with_row(text, letter)
    with pytest.raises(scrape.ParseError, match=f"result {letter} does not match the score"):
        parse(html)


def test_a_score_written_in_the_other_order_is_still_read_by_trusting_the_letter():
    games, _, _ = parse(with_row("W 8 - 9"))
    assert [(g.result, g.depauw, g.wabash, g.score_order_reversed) for g in games if g.score_order_reversed] == [
        ("W", 9, 8, True)]


def test_a_page_with_such_a_row_keeps_its_last_good_games_while_the_other_pages_update(fixture_dir, tmp_path):
    out = tmp_path / "series.json"
    assert scrape.main(["--fixtures", str(fixture_dir), "--output", str(out)]) == 0
    good = json.loads(out.read_text(encoding="utf-8"))["sports"]
    page = fixture_dir / "mens-lacrosse.html"
    page.write_text(with_row("W 8 - 8"), encoding="utf-8")
    assert scrape.main(["--fixtures", str(fixture_dir), "--output", str(out)]) == 1
    now = json.loads(out.read_text(encoding="utf-8"))["sports"]
    assert now["mens-lacrosse"] == good["mens-lacrosse"] and now == good


# ---- decision 8: the sport whose merge fails is named, and production skips only it -------------------------- #

def run(pages, out_dir):
    return scrape.main(["--fixtures", str(pages), "--output", str(out_dir / "series.json"),
                        "--upcoming-output", str(out_dir / "upcoming.json")])


STALE = {"football": {"same_game": [same(("1801-01-01", "1-0"), ("1801-01-02", "1-0"))]}}   # finds no row


def stale_run(both_dir, tmp_path):
    """Both schools' page fixtures (captured Oct 2026, never the live data/ files) merged once with no rulings, then
    again with a ruling that finds no row, as when a school's page changes a row a ruling names."""
    assert run(both_dir, tmp_path) == 0
    good = json.loads((tmp_path / "series.json").read_text(encoding="utf-8"))["sports"]
    write(tmp_path, STALE)
    return good


def test_a_stale_ruling_keeps_that_sports_last_good_data_and_names_the_sport_for_the_report(both_dir, tmp_path,
                                                                                          monkeypatch):
    good = stale_run(both_dir, tmp_path)
    failed = tmp_path / "merge-failed.txt"
    monkeypatch.setenv("MERGE_FAILED_FILE", str(failed))
    assert run(both_dir, tmp_path) == 1
    assert json.loads((tmp_path / "series.json").read_text(encoding="utf-8"))["sports"] == good
    assert failed.read_text(encoding="utf-8") == "Football\n"
    assert run(both_dir, tmp_path) == 1                       # the scrape step appends to the re-merge's file
    assert failed.read_text(encoding="utf-8") == "Football\nFootball\n"


def test_without_the_variable_or_without_a_failure_nothing_is_written(both_dir, tmp_path, monkeypatch):
    monkeypatch.delenv("MERGE_FAILED_FILE", raising=False)
    scrape.note_merge_failures(["Football"])                  # an older workflow, or a run by hand: no file at all
    failed = tmp_path / "merge-failed.txt"
    scrape.note_merge_failures([], str(failed))
    assert not failed.exists()
    monkeypatch.setenv("MERGE_FAILED_FILE", str(failed))
    assert run(both_dir, tmp_path) == 0 and not failed.exists()


def test_production_skips_only_the_sport_whose_merge_fails_and_a_pull_request_fails_on_it(both_dir, tmp_path):
    clean = tmp_path / "clean"
    clean.mkdir()
    assert run(both_dir, clean) == 0
    write(clean, {})
    assert series_is_the_merge(clean, keep_last_good=True) == []              # nothing to skip
    stale_run(both_dir, tmp_path)
    assert run(both_dir, tmp_path) == 1
    with pytest.raises(merge.MergeError, match="no longer finds"):
        series_is_the_merge(tmp_path, keep_last_good=False)   # pull-request checks, and a local run: hard
    assert series_is_the_merge(tmp_path, keep_last_good=True) == ["football"]


# ---- the workflow wiring ---------------------------------------------------------------------------------- #

def test_only_the_update_workflows_test_step_sets_merge_failures_and_the_pull_request_checks_never_do():
    tests = named_step("Run tests")
    assert tests["env"] == {"MERGE_FAILURES": KEEP_LAST_GOOD} and tests["run"] == "python -m pytest -q tests"
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert text.count("MERGE_FAILURES:") == (1 if path.name == "update-and-deploy.yml" else 0), path.name
    checks = yaml.safe_load((WORKFLOWS / "checks.yml").read_text(encoding="utf-8"))
    for job in checks["jobs"].values():
        assert all("MERGE_FAILURES" not in json.dumps(step) for step in job["steps"])
        assert "MERGE_FAILURES" not in json.dumps(job.get("env", {}))
    assert "MERGE_FAILURES" not in json.dumps(checks.get("env", {}))


def test_the_remerge_and_scrape_steps_name_failed_sports_in_the_file_the_summary_reads():
    assert named_step("Re-merge series.json from the saved copies")["env"]["MERGE_FAILED_FILE"] == FAILED_FILE
    assert named_step("Scrape")["env"]["MERGE_FAILED_FILE"] == FAILED_FILE
    assert named_step("Re-merge series.json from the saved copies")["continue-on-error"] is True
    assert '"$RUNNER_TEMP/merge-failed.txt"' in named_step("Summarize")["run"]
    assert workflow_jobs()["build"]["outputs"]["merge_failed"] == "${{ steps.summary.outputs.merge_failed }}"


def run_summary(tmp_path, failed_text):
    if failed_text is not None:
        (tmp_path / "merge-failed.txt").write_bytes(failed_text.encode("utf-8"))
    output, summary = tmp_path / "github-output", tmp_path / "step-summary"
    result = subprocess.run(
        ["bash", "-e", "-c", named_step("Summarize")["run"]],
        env={"PATH": os.environ["PATH"], "SCRAPE": "failure", "COMMIT": "success", "REMERGE": "failure",
             "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return output.read_text(encoding="utf-8").splitlines(), result.stdout, summary


@needs_bash
def test_the_summary_names_each_failed_sport_once_and_counts_it_as_a_problem(tmp_path):
    lines, stdout, summary = run_summary(tmp_path, "Men's Swimming and Diving\nFootball\nMen's Swimming and Diving\n")
    assert lines == ["problems=true", "scrape=failed", "commit=ok", "blocked=",
                     "merge_failed=Football, Men's Swimming and Diving", "late_dates="]
    assert stdout.startswith("::warning title=Merge failed::The merge failed for: Football, Men's Swimming and Diving.")
    assert "keeps its last good data while the other sports update and deploy" in summary.read_text(encoding="utf-8")


@needs_bash
def test_a_merge_failure_alone_is_a_problem_even_if_the_scrape_succeeded(tmp_path):
    (tmp_path / "merge-failed.txt").write_text("Baseball\n", encoding="utf-8")
    output = tmp_path / "out"
    result = subprocess.run(
        ["bash", "-e", "-c", named_step("Summarize")["run"]],
        env={"PATH": os.environ["PATH"], "SCRAPE": "success", "COMMIT": "success", "REMERGE": "success",
             "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(tmp_path / "s")},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert output.read_text(encoding="utf-8").splitlines()[0] == "problems=true"


@needs_bash
def test_the_report_names_the_sports_whose_merge_failed_and_fails_the_run():
    report = workflow_jobs()["report"]["steps"][0]
    result = subprocess.run(
        ["bash", "-e", "-c", report["run"]],
        env={"PATH": os.environ["PATH"], "SCRAPE": "failed", "VALIDATION": "ok", "VALIDATE_JOB": "success",
             "COMMIT": "ok", "BLOCKED": "", "MERGE_FAILED": "Football, Men's Swimming and Diving"},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 1
    assert "The merge failed for: Football, Men's Swimming and Diving. Each keeps its last good data" in result.stdout


# ---- what the held change and the docs say --------------------------------------------------------------- #

def test_the_warning_on_a_held_change_says_what_happens_now():
    change = {"school": "wabash", "kind": "changed", "first_seen": "2026-12-06T00:00:00+00:00",
              "source_url": "https://sports.wabash.edu/x", "touches_ruling": True,
              "old": {"date": "1998-02-01", "season": "1997-98", "result": "W", "depauw": 154, "wabash": 89},
              "new": {"date": "1998-02-04", "season": "1997-98", "result": "W", "depauw": 154, "wabash": 89}}
    text = " ".join(review._entry_lines(change))
    assert "keeps its last good data in `series.json` while the other sports keep updating" in text
    assert "every run turns red and names the sport" in text and "every other pull request fails its checks" in text


def test_the_readme_and_agents_say_one_stale_ruling_no_longer_stops_every_sport():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "the other sports keep updating and deploying" in readme and "MERGE_FAILURES=keep-last-good" in readme
    assert "leaves the decision to the tests" not in readme
    assert "MERGE_FAILURES=keep-last-good" in agents and "Pull-request checks stay hard" in agents
    assert "a letter no swap explains" in agents and "A letter no swap can explain" in readme


# ---- the merge: a DePauw row with no score takes Wabash's score only when it agrees (Jackson, 2026-12-06) ---- #
# Before, the game took Wabash's score whatever its winner, so "DePauw L, no score" and Wabash's "DePauw won 70-60"
# gave L 70-60: a result its own score contradicts, which the live-data test refuses, stopping every sport.

def unscored(row):
    return {**row, "depauw": None, "wabash": None, "score_known": False}


def test_a_depauw_row_with_no_score_keeps_none_when_wabashs_score_names_the_other_winner():
    r = merged([unscored(merge_game("2026-01-28", 60, 70))], [merge_game("2026-01-28", 70, 60)])
    (x,) = r.games
    assert (x["result"], x["depauw"], x["wabash"], x["score_known"]) == ("L", None, None, False)
    assert x["disputed"] is True and x["wabash_version"] == {"result": "W", "depauw": 70, "wabash": 60}
    assert r.stats["disputed"] == 1 and r.stats["both"] == 1
    assert result_problems(r.games) == []                    # the live-data test's own check
    assert render.score_text(x) == "Wabash won · score not recorded"
    assert ("DePauw’s record: Wabash won, score not recorded · Wabash’s record (DePauw-Wabash): 70-60"
            in render.game_flags("mens-basketball", x, True))


def test_a_depauw_row_with_no_score_still_takes_a_wabash_score_that_agrees():
    r = merged([unscored(merge_game("2026-01-28", 60, 70))], [merge_game("2026-01-28", 60, 70)])
    (x,) = r.games
    assert (x["result"], x["depauw"], x["wabash"]) == ("L", 60, 70)
    assert "score_known" not in x and "disputed" not in x and result_problems(r.games) == []


def test_a_wabash_version_with_no_score_is_said_in_words_and_left_blank_in_the_spreadsheet():
    d = merged([unscored(merge_game("2026-01-28", 60, 70))], [merge_game("2026-01-28", 70, 60)]).games[0]
    w = merged([merge_game("2026-01-28", 70, 60)], [unscored(merge_game("2026-01-28", 60, 70))]).games[0]
    assert (w["result"], w["depauw"], w["wabash"], w["disputed"]) == ("W", 70, 60, True)
    assert ("DePauw’s record (DePauw-Wabash): 70-60 · Wabash’s record: Wabash won, score not recorded"
            in render.game_flags("mens-basketball", w, True))
    rows = list(csv.DictReader(io.StringIO(render.render_csv(
        {"sports": {"mens-basketball": {"name": "Men's Basketball", "games": [d, w]}}}))))
    assert [(r["depauw_score"], r["depauw_record_score"], r["wabash_record_score"]) for r in rows] == [
        ("", "", "70-60"), ("70", "70-60", "")]
