"""How many games a day has, on the schedule pages' real shapes (review findings M2 and S2 of Nov 23, 2026).

The schedule pages mark a finished game as finished instead of dropping it, and the history pages list a result some
time later, in either order. These tests take DePauw's real 2026 baseball schedule (its Apr 28, 2026 doubleheader
against Wabash is listed finished: "W, 13-2" at 12 p.m. and "L, 3-15" "Following Game 1"), turn its two rows into
each state a game day goes through, and run the scraper's own schedule step on it, each run's output becoming the
next run's saved schedule, exactly as data/upcoming.json is carried from run to run. At every step they ask what the
game-day window, the banner's phase, the watcher and the "Next meeting" box make of the result."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gameday  # noqa: E402
import meetings  # noqa: E402
import scrape  # noqa: E402
import upcoming  # noqa: E402
import watcher  # noqa: E402
from test_render import game  # noqa: E402
from timeutil import from_eastern  # noqa: E402

PAGE = (ROOT / "tests" / "fixtures" / "schedule-baseball.html").read_text(encoding="utf-8")
DAY = "2026-04-28"
TODAY = dt.date(2026, 4, 28)
GAME_1, GAME_2 = "19355", "19356"          # the rows' data-game-id on DePauw's page
RESULT = re.compile(r'(<div class="sidearm-schedule-game-result[^"]*">).*?(</div>)', re.S)
G1 = game(DAY, "W", 13, 2, "home", "Greencastle, Ind.")
G2 = game(DAY, "L", 3, 15, "home", "Greencastle, Ind.")


def et(text):
    return from_eastern(dt.datetime.fromisoformat(text))


def _bounds(html, gid):
    i = html.index(f'data-game-id="{gid}"')
    start = html.rfind("<li", 0, i)
    ends = [e for e in (html.find('<li "=""', i), html.find("</ul></section>", i)) if e != -1]
    return start, min(ends)


def edit_row(html, gid, change):
    start, end = _bounds(html, gid)
    return html[:start] + change(html[start:end]) + html[end:]


def not_played(row, status=""):
    """The row as the page shows it before the game: no result, the 'upcoming' class (or a status word)."""
    row = re.sub(r" [WLT] sidearm-schedule-game-completed", " sidearm-schedule-game-upcoming", row, count=1)
    return RESULT.sub(lambda m: f"{m.group(1)}\n<span>{status}</span>\n{m.group(2)}", row, count=1)


def page(g1="final", g2="final", *, g1_time=None, g2_time=None):
    """DePauw's page with each game 'final' (as captured), 'scheduled', 'postponed', 'canceled' or 'gone'."""
    html = PAGE
    for gid, state, clock in ((GAME_1, g1, g1_time), (GAME_2, g2, g2_time)):
        if state == "gone":
            start, end = _bounds(html, gid)
            html = html[:start] + html[end:]
            continue
        if state != "final":
            word = {"scheduled": "", "postponed": "Postponed", "canceled": "Canceled"}[state]
            html = edit_row(html, gid, lambda row, w=word: not_played(row, w))
        if clock:
            old = "<span>12 p.m.</span>" if gid == GAME_1 else "<span>Following Game 1</span>"
            html = edit_row(html, gid, lambda row, o=old, c=clock: row.replace(o, f"<span>{c}</span>", 1))
    return html


def wabash_side(html):
    """The same rows as Wabash's page would carry them: DePauw's id (4) and Wabash's side of home and away."""
    return html.replace('data-game-opponent-id="215"', 'data-game-opponent-id="4"').replace(
        "sidearm-schedule-home-game", "sidearm-schedule-away-game")


def run(tmp_path, previous, history, depauw, wabash=None, today=TODAY):
    """One run of the scraper's schedule step for baseball; returns the saved schedule (the next run's `previous`)."""
    d = tmp_path / "pages"
    d.mkdir(exist_ok=True)
    (d / "baseball-schedule.html").write_text(depauw, encoding="utf-8")
    other = d / "wabash-baseball-schedule.html"
    if wabash is None:
        other.unlink(missing_ok=True)
    else:
        other.write_text(wabash, encoding="utf-8")
    cfg = json.loads(scrape.SOURCES.read_text(encoding="utf-8"))
    cfg["sports"] = [s for s in cfg["sports"] if s["key"] == "baseball"]
    return scrape.scrape_schedules(cfg, previous, d, scrape.Pacer(), history={"baseball": [g["date"] for g in history]},
                                   today=today)


def read(saved, history, now, today=TODAY):
    """What the game-day machinery makes of one state: (open windows, banner phase, result in?, games ahead)."""
    games = saved.get("baseball", {}).get("games", [])
    up, sports = {"baseball": {"games": games}}, {"baseball": {"name": "Baseball", "games": list(history)}}
    windows = gameday.open_windows(et(now), up, sports)
    phases = [t["phase"] for t in gameday.todays_games(et(now), up, sports)]
    ahead, _ = meetings.split_games(games, list(history), today)
    return windows, phases, watcher.result_in("baseball", DAY, up, sports), ahead


def times(saved):
    return [(g["time"] or g["time_note"], bool(g.get("final"))) for g in saved["baseball"]["games"]]


# ---- the parser reads the real finished rows ------------------------------ #

def test_the_parser_keeps_the_days_finished_games_only_when_asked_and_marks_them():
    assert upcoming.parse_schedule(PAGE, opponent_id=215) == []                  # as before: a result is not ahead
    got = upcoming.parse_schedule(PAGE, opponent_id=215, finished_since=dt.date(2026, 4, 27))
    assert [(g["date"], g["time"], g["time_note"], g["status"], g.get("final")) for g in got] == [
        (DAY, "12:00 PM", None, "scheduled", True), (DAY, None, "Following Game 1", "scheduled", True)]
    assert all(g["doubleheader"] and g["location"] == "home" for g in got)
    # a finished game before the day asked for (the Feb 20 Ripon game is another opponent's) is left out silently
    assert upcoming.parse_schedule(PAGE, opponent_id=215, finished_since=dt.date(2026, 4, 29)) == []


def test_a_game_not_yet_played_never_carries_the_final_key_so_an_ordinary_day_writes_the_same_file():
    for path in sorted((ROOT / "tests" / "fixtures").glob("*schedule-*.html")):
        html = path.read_text(encoding="utf-8")
        opponent = 4 if path.name.startswith("wabash-") else 215
        plain = upcoming.parse_schedule(html, opponent_id=opponent)
        assert upcoming.parse_schedule(html, opponent_id=opponent, finished_since=dt.date(2026, 12, 5)) == plain
        assert not any("final" in g for g in plain), path.name
    played_out = upcoming.parse_schedule(page("scheduled", "scheduled"), opponent_id=215, finished_since=TODAY)
    assert [g.get("final") for g in played_out] == [None, None]


def test_the_merge_marks_a_game_final_when_either_schools_page_shows_it_finished():
    def depauw(*states):
        return upcoming.parse_schedule(page(*states), opponent_id=215, finished_since=TODAY)

    def wabash(*states):
        return [upcoming.flip_location(g)
                for g in upcoming.parse_schedule(wabash_side(page(*states)), opponent_id=4, finished_since=TODAY)]

    for d_games, w_games in ((depauw("final", "scheduled"), wabash("scheduled", "scheduled")),
                             (depauw("scheduled", "scheduled"), wabash("final", "scheduled"))):
        merged, warnings = upcoming.merge_schedules("Baseball", d_games, w_games)
        assert [g.get("final") for g in merged] == [True, None] and [g["source"] for g in merged] == ["both", "both"]
        assert warnings == []                     # finished on one page only is not a difference worth a warning


# ---- a doubleheader, through the real sequence (M2) ------------------------ #

def test_a_doubleheader_stays_open_until_both_results_are_in_when_the_schedule_marks_game_1_first(tmp_path):
    saved = run(tmp_path, {}, [], page("scheduled", "scheduled"))
    assert times(saved) == [("12:00 PM", False), ("Following Game 1", False)]
    assert read(saved, [], "2026-04-28 12:30")[:3] == (["Baseball 2026-04-28: 0 of 2 result(s) in"], ["underway"], False)

    saved = run(tmp_path, saved, [], page("final", "scheduled"))                  # game 1 over, no history yet
    assert times(saved) == [("12:00 PM", True), ("Following Game 1", False)]
    assert read(saved, [], "2026-04-28 14:30")[:3] == (["Baseball 2026-04-28: 0 of 2 result(s) in"], ["underway"], False)

    saved = run(tmp_path, saved, [G1], page("final", "scheduled"))                # the review's state: 1 row, 1 result
    windows, phases, result, ahead = read(saved, [G1], "2026-04-28 14:55")
    assert windows == ["Baseball 2026-04-28: 1 of 2 result(s) in"] and phases == ["underway"] and result is False
    assert [g["time_note"] for g in ahead] == ["Following Game 1"]                # game 2 is still the next meeting
    assert read(saved, [G1], "2026-04-28 16:07")[0] == ["Baseball 2026-04-28: 1 of 2 result(s) in"]

    saved = run(tmp_path, saved, [G1], page("final", "final"))                    # game 2 over, its result not in
    assert times(saved) == [("12:00 PM", True), ("Following Game 1", True)]
    assert read(saved, [G1], "2026-04-28 17:30")[:3] == (["Baseball 2026-04-28: 1 of 2 result(s) in"], ["underway"], False)

    saved = run(tmp_path, saved, [G1, G2], page("final", "final"))
    assert saved["baseball"]["games"] == []
    assert read(saved, [G1, G2], "2026-04-28 17:45") == ([], ["final"], True, [])


def test_a_doubleheader_stays_open_until_both_results_are_in_when_the_history_has_game_1_first(tmp_path):
    saved = run(tmp_path, {}, [], page("scheduled", "scheduled"))
    saved = run(tmp_path, saved, [G1], page("scheduled", "scheduled"))            # history ahead of the schedule
    windows, phases, result, ahead = read(saved, [G1], "2026-04-28 14:55")
    assert windows == ["Baseball 2026-04-28: 1 of 2 result(s) in"] and phases == ["underway"] and result is False
    assert [g["time_note"] for g in ahead] == ["Following Game 1"]
    saved = run(tmp_path, saved, [G1], page("final", "scheduled"))
    assert read(saved, [G1], "2026-04-28 15:10")[0] == ["Baseball 2026-04-28: 1 of 2 result(s) in"]
    saved = run(tmp_path, saved, [G1, G2], page("final", "scheduled"))            # both results in, game 2 not marked
    assert times(saved) == [("Following Game 1", False)]
    assert read(saved, [G1, G2], "2026-04-28 17:45")[:3] == ([], ["final"], True)
    saved = run(tmp_path, saved, [G1, G2], page("final", "final"))
    assert saved["baseball"]["games"] == []


@pytest.mark.parametrize("depauw, wabash", [(("final", "scheduled"), ("scheduled", "scheduled")),
                                            (("scheduled", "scheduled"), ("final", "scheduled"))])
def test_a_doubleheader_stays_open_when_the_two_schools_pages_lag_differently(tmp_path, depauw, wabash):
    both = (page("scheduled", "scheduled"), wabash_side(page("scheduled", "scheduled")))
    saved = run(tmp_path, {}, [], *both)
    assert [g["source"] for g in saved["baseball"]["games"]] == ["both", "both"]
    saved = run(tmp_path, saved, [G1], page(*depauw), wabash_side(page(*wabash)))
    assert times(saved) == [("12:00 PM", True), ("Following Game 1", False)]
    windows, phases, result, ahead = read(saved, [G1], "2026-04-28 14:55")
    assert windows == ["Baseball 2026-04-28: 1 of 2 result(s) in"] and phases == ["underway"] and result is False
    assert [g["time_note"] for g in ahead] == ["Following Game 1"]
    saved = run(tmp_path, saved, [G1, G2], page("final", "scheduled"), wabash_side(page("final", "scheduled")))
    assert times(saved) == [("Following Game 1", False)]                         # both pages still list game 2
    assert read(saved, [G1, G2], "2026-04-28 17:45")[:3] == ([], ["final"], True)
    saved = run(tmp_path, saved, [G1, G2], page("final", "final"), wabash_side(page("final", "scheduled")))
    assert saved["baseball"]["games"] == []                                       # one page shows game 2 finished


def test_the_watcher_keeps_dispatching_while_game_2_is_played():
    """The watcher's own decision on the review's state: game 1 in the history, the page marking it final."""
    games = upcoming.parse_schedule(page("final", "scheduled"), opponent_id=215, finished_since=TODAY)
    games = upcoming.settle_days(games, [], history_dates=[DAY], canceled=set(), today=TODAY)
    up, sports = {"baseball": {"games": games}}, {"baseball": {"name": "Baseball", "games": [G1]}}
    now = et("2026-04-28 14:55")
    assert watcher.open_keys(now, up, sports) == {("baseball", DAY)}
    assert watcher.should_watch(now, up, sports)[0] is True
    assert watcher.owed_finals(now, {("baseball", DAY)}, set(), up, sports) == set()
    assert gameday.gameday_sports(now, up, sports) == ["baseball"]


# ---- a schedule changed on game day (S2) ----------------------------------- #

def test_a_start_time_moved_on_game_day_leaves_no_phantom_game(tmp_path):
    saved = run(tmp_path, {}, [], page("scheduled", "gone"))
    assert times(saved) == [("12:00 PM", False)]
    saved = run(tmp_path, saved, [], page("scheduled", "gone", g1_time="1 p.m."))  # moved on the day
    assert times(saved) == [("1:00 PM", False)]
    saved = run(tmp_path, saved, [], page("final", "gone", g1_time="1 p.m."))
    assert times(saved) == [("1:00 PM", True)]
    assert read(saved, [], "2026-04-28 15:00")[0] == ["Baseball 2026-04-28: 0 of 1 result(s) in"]
    saved = run(tmp_path, saved, [G1], page("final", "gone", g1_time="1 p.m."))
    assert saved["baseball"]["games"] == []
    assert read(saved, [G1], "2026-04-28 15:15") == ([], ["final"], True, [])


def test_a_time_given_to_a_tba_game_on_game_day_leaves_no_phantom_game(tmp_path):
    saved = run(tmp_path, {}, [], page("scheduled", "scheduled"))                  # game 2: "Following Game 1"
    saved = run(tmp_path, saved, [], page("scheduled", "scheduled", g2_time="3:30 p.m."))
    assert times(saved) == [("12:00 PM", False), ("3:30 PM", False)]


def test_a_game_postponed_on_game_day_opens_no_window_and_reads_nothing(tmp_path):
    saved = run(tmp_path, {}, [], page("scheduled", "gone"))
    saved = run(tmp_path, saved, [], page("postponed", "gone", g1_time="Postponed"))
    assert [g["status"] for g in saved["baseball"]["games"]] == ["postponed"]
    up = {"baseball": {"games": saved["baseball"]["games"]}}
    sports = {"baseball": {"name": "Baseball", "games": []}}
    now = et("2026-04-28 13:00")
    assert gameday.open_windows(now, up, sports) == [] and gameday.todays_games(now, up, sports) == []
    assert gameday.gameday_sports(now, up, sports) == []
    assert gameday.plan(now, "workflow_dispatch", "", True, None, up, sports)[1] == ""


def test_game_2_of_a_doubleheader_canceled_still_waits_for_game_1s_result(tmp_path):
    saved = run(tmp_path, {}, [], page("scheduled", "scheduled"))
    saved = run(tmp_path, saved, [], page("final", "canceled"))
    assert times(saved) == [("12:00 PM", True)]
    assert read(saved, [], "2026-04-28 14:55")[0] == ["Baseball 2026-04-28: 0 of 1 result(s) in"]
    saved = run(tmp_path, saved, [G1], page("final", "canceled"))
    assert saved["baseball"]["games"] == []
    assert read(saved, [G1], "2026-04-28 15:10")[:3] == ([], ["final"], True)


def test_an_evening_games_result_that_arrives_after_midnight_still_closes_its_window(tmp_path):
    evening = dict(g1_time="7 p.m.")
    saved = run(tmp_path, {}, [], page("scheduled", "gone", **evening))
    saved = run(tmp_path, saved, [], page("final", "gone", **evening), today=TODAY + dt.timedelta(days=1))
    assert times(saved) == [("7:00 PM", True)]
    windows, phases, result, _ = read(saved, [], "2026-04-29 00:30", today=TODAY + dt.timedelta(days=1))
    assert windows == ["Baseball 2026-04-28: 0 of 1 result(s) in"] and phases == [] and result is False
    _, pending = meetings.split_games(saved["baseball"]["games"], [], TODAY + dt.timedelta(days=1))
    assert [g["date"] for g in pending] == [DAY]                                  # "Result pending" on the card
    saved = run(tmp_path, saved, [G1], page("final", "gone", **evening), today=TODAY + dt.timedelta(days=1))
    assert saved["baseball"]["games"] == []
    assert read(saved, [G1], "2026-04-29 00:45", today=TODAY + dt.timedelta(days=1))[:3] == ([], [], True)
    # two days on, a finished game is not kept even if the history never gets it
    later = run(tmp_path, {}, [], page("final", "gone", **evening), today=TODAY + dt.timedelta(days=2))
    assert later["baseball"]["games"] == []


# ---- the stored files ------------------------------------------------------ #

def test_a_damaged_sport_entry_in_the_schedule_file_is_skipped_not_fatal(tmp_path, capsys):
    path = tmp_path / "upcoming.json"
    path.write_text(json.dumps({"schema_version": 1, "sports": {
        "football": None, "baseball": "x", "mens-tennis": {"games": [None, "x", {"date": DAY, "time": None}]}}}),
        encoding="utf-8")
    assert meetings.load_upcoming(path) == {"mens-tennis": {"schedule_url": None, "wabash_schedule_url": None,
                                                            "games": [{"date": DAY, "time": None}]}}
    series = tmp_path / "series.json"
    series.write_text(json.dumps({"sports": {"football": {"name": "Football", "games": []}}}), encoding="utf-8")
    code = gameday.main(["gate", "--event", "workflow_dispatch", "--gameday", "true", "--now", "2026-04-28T15:00:00-04:00",
                         "--upcoming", str(path), "--series", str(series)])
    assert code == 0 and capsys.readouterr().out.startswith("run=true scope=(nothing): game-day update, but no game")


def test_a_finished_game_listed_after_the_one_still_to_play_is_the_one_counted_as_played():
    g1 = {"date": DAY, "time": "12:00 PM", "status": "scheduled", "final": True}
    g2 = {"date": DAY, "time": "3:30 PM", "status": "scheduled"}
    ahead, _ = meetings.split_games([g2, g1], [G1], TODAY)
    assert ahead == [g2]
    assert meetings.split_games([g1, g2], [], TODAY)[0] == [g1, g2]               # nothing in the history yet


def test_the_scraper_skips_a_damaged_entry_in_the_saved_schedule_file_and_writes_the_file_back_without_it(tmp_path):
    fixtures = ROOT / "tests" / "fixtures"
    pages = tmp_path / "pages"
    pages.mkdir()
    for name in ("schedule-football.html", "wabash-schedule-football.html"):
        prefix = "wabash-" if name.startswith("wabash-") else ""
        (pages / f"{prefix}football-schedule.html").write_text((fixtures / name).read_text(encoding="utf-8"),
                                                                encoding="utf-8")
    saved = tmp_path / "upcoming.json"
    saved.write_text(json.dumps({"schema_version": 1, "sports": {
        "baseball": None, "mens-lacrosse": "x",
        "mens-basketball": {"schedule_url": "https://depauwtigers.com/sports/mens-basketball/schedule",
                            "games": [None, {"date": "not a date"}, {"date": "2027-01-06", "time": "7:30 PM"}]},
        "football": None}}), encoding="utf-8")
    code = scrape.main(["--fixtures", str(pages), "--output", str(tmp_path / "series.json"),
                        "--upcoming-output", str(saved), "--only", "football"])
    assert code == 0
    sports = json.loads(saved.read_text(encoding="utf-8"))["sports"]
    assert sorted(sports) == ["football", "mens-basketball"]                      # the damaged entries are gone
    assert [g["date"] for g in sports["football"]["games"]] == ["2026-11-14"]      # read as usual
    assert sports["mens-basketball"]["games"] == [{"date": "2027-01-06", "time": "7:30 PM"}]   # not read: kept, cleaned


def test_a_saved_schedule_file_with_nothing_damaged_comes_back_unchanged():
    doc = {"sports": {"football": {"schedule_url": "u", "games": [{"date": "2026-11-14", "time": "1:07 PM"}]},
                      "baseball": {"schedule_url": "u", "wabash_schedule_url": "w", "games": []}}}
    clean = scrape.saved_schedules(doc)
    assert clean == doc["sports"] and all(clean[k] is doc["sports"][k] for k in clean)
    assert scrape.saved_schedules(None) == scrape.saved_schedules([]) == scrape.saved_schedules({"sports": []}) == {}
