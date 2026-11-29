"""The top of the home page: the scoreboard with its record bar, the Monon Bell strip, the next meeting with the
Bell-week countdown, the summary and the "Jump to a sport" list.

Exact numbers come from the small made-up series in test_render.py and a fixed `now`; the real data is used only for
rules that always hold."""

import datetime as dt
import itertools
import re
import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
from test_meetings import entry, page, sched  # noqa: E402
from test_render import build, football, lacrosse  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
EST = dt.timezone(dt.timedelta(hours=-5))            # Eastern standard time, in effect for every date below


def eastern(y, m, d, hh=12, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=EST).astimezone(dt.timezone.utc)


def soup(html):
    return BeautifulSoup(html, "html.parser")


# --- the lines the maintainer wrote, and what they say for other records -------------------------------------------

def totals(depauw, wabash, ties):
    return {"depauw_wins": depauw, "wabash_wins": wabash, "ties": ties, "games_played": depauw + wabash + ties}


@pytest.mark.parametrize("record, standing", [
    ((538, 357, 20), "DePauw leads 538–357–20."), ((357, 538, 20), "Wabash leads 538–357–20."),
    ((400, 400, 20), "The series is tied 400–400–20."), ((12, 0, 0), "DePauw leads 12–0–0."),
    ((1204, 357, 20), "DePauw leads 1,204–357–20.")])
def test_the_home_description_names_the_leader_with_the_leaders_wins_first(record, standing):
    text = render.home_description(totals(*record), 7, "1888")
    assert text == f"Every men’s game DePauw and Wabash have played since 1888, in seven sports. {standing}"
    assert len(text) <= 155                                     # a search result shows it whole


def test_the_home_description_counts_the_sports_in_words_and_never_types_a_number_in():
    assert render.home_description(totals(2, 1, 0), 1, "2015").startswith(
        "Every men’s game DePauw and Wabash have played since 2015, in one sport. ")
    assert ", in twelve sports. " in render.home_description(totals(2, 1, 0), 12, "1888")
    assert ", in 13 sports. " in render.home_description(totals(2, 1, 0), 13, "1888")
    assert render.home_description(totals(0, 0, 0), 2, None) == (
        "Every men’s game DePauw and Wabash have played, in two sports. The series is tied 0–0–0.")


def test_the_line_under_the_scoreboard_is_games_sports_and_the_first_year():
    assert render.overall_meta(totals(538, 357, 20), 7, "1888") == "915 games · 7 sports · since 1888"
    assert render.overall_meta(totals(1, 0, 0), 1, "2015") == "1 game · 1 sport · since 2015"
    assert render.overall_meta(totals(0, 0, 0), 2, None) == "0 games · 2 sports"


def test_the_first_year_is_the_oldest_game_of_any_sport_and_an_undated_game_counts_by_its_season():
    dated = {"games": [{"date": "1890-11-22", "season": "1890"}, {"date": "2026-11-14", "season": "2026"}]}
    undated = {"games": [{"date": "1888-01-01", "season": "1887-88", "date_known": False}]}
    assert render.first_year({"football": dated}) == "1890"
    assert render.first_year({"football": dated, "baseball": undated}) == "1888"       # the year the season ended
    assert render.first_year({"football": {"games": []}}) is None


def bell_counts(depauw, wabash, ties, **more):
    return {"depauw": depauw, "wabash": wabash, "ties": ties, "holder": "DePauw", "since": 2022, "held_games": 5,
            "held_wins": 5, "held_ties": 0, **more}


@pytest.mark.parametrize("counts, text", [
    ((44, 44, 6), "Since 1932: 44 wins each, 6 ties."), ((44, 44, 0), "Since 1932: 44 wins each."),
    ((1, 1, 1), "Since 1932: 1 win each, 1 tie."), ((45, 44, 6), "Since 1932: DePauw leads 45–44, 6 ties."),
    ((44, 46, 1), "Since 1932: Wabash leads 46–44, 1 tie."), ((3, 1, 0), "Since 1932: DePauw leads 3–1.")])
def test_the_bell_strip_says_the_record_as_a_sentence(counts, text):
    assert render.bell_since_text(bell_counts(*counts)) == text
    assert text.startswith(f"Since {render.facts.BELL_START}: ")


@pytest.mark.parametrize("held, text", [
    ({"held_games": 5, "held_wins": 5, "held_ties": 0}, "5 straight wins, since 2022"),
    ({"held_games": 1, "held_wins": 1, "held_ties": 0}, "1 win, since 2022"),
    ({"held_games": 6, "held_wins": 5, "held_ties": 1}, "6 games: 5 wins and 1 tie, since 2022")])
def test_the_holders_run_reads_the_same_on_the_strip_and_the_football_card(held, text):
    b = bell_counts(44, 44, 6, **held)
    assert render.bell_run_text(b) == text
    strip = soup(render.bell_now_html(b))
    assert strip.get_text() == f"DePauw holds the Bell. {text}."               # what a screen reader says: two sentences
    for hidden in strip.select(".sr-only"):
        hidden.decompose()
    assert strip.get_text(" ", strip=True) == f"DePauw holds the Bell {text}"   # what is on screen: a headline and a line


# --- record bar widths --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("counts", [[541, 20, 357], [59, 9, 63], [12, 0, 0], [0, 0, 5], [1, 1, 1], [3, 0, 7]])
def test_bar_widths_sum_to_exactly_100(counts):
    widths = render.record_widths(counts)
    assert sum(widths) == 100 and all(0 <= w <= 100 for w in widths)
    assert all(c > 0 or w == 0 for w, c in zip(widths, counts))                 # an empty count never gets a share


def test_bar_widths_for_the_real_totals_and_for_empty_and_single_cases():
    assert render.record_widths([541, 20, 357]) == [59, 2, 39]
    assert render.record_widths([12, 0, 0]) == [100, 0, 0]
    assert render.record_widths([0, 0, 0]) == [0, 0, 0]


def test_bar_widths_always_sum_to_100_over_a_grid_of_records():
    for a, b, c in itertools.product([0, 1, 2, 7, 59, 133, 541], repeat=3):
        if a + b + c:
            assert sum(render.record_widths([a, b, c])) == 100, (a, b, c)


def test_a_record_bar_uses_only_width_classes_in_order_and_omits_empty_segments():
    bar = render.record_bar(541, 20, 357)
    assert bar.count("<span") == 3 and 'aria-hidden="true"' in bar and "style" not in bar
    assert re.findall(r'class="seg (seg-[dtw]) (w-\d+)"', bar) == [("seg-d", "w-59"), ("seg-t", "w-2"), ("seg-w", "w-39")]
    assert re.findall(r'class="seg (seg-[dtw]) (w-\d+)"', render.record_bar(12, 0, 0)) == [("seg-d", "w-100")]
    assert render.record_bar(0, 0, 0) == '<div class="rbar" aria-hidden="true"></div>'


def test_every_width_class_from_0_to_100_is_defined_once_and_nothing_inline_is_needed():
    for n in range(101):
        assert len(re.findall(rf"\.w-{n}\{{width:{n}%\}}", CSS)) == 1, n
    assert ".w-101" not in CSS


# --- the board ----------------------------------------------------------------------------------------------------

def test_the_board_reads_wins_ties_wins_with_the_record_bar_as_its_bottom_strip(tmp_path):
    _, html = build(tmp_path, {"football": football(), "mens-lacrosse": lacrosse()})
    board = soup(html).select_one("section.totals .board")
    assert [s.get_text(" ") for s in board.select(".board-side")] == ["DePauw 5 wins", "Ties 1 tie", "Wabash 1 win"]
    assert board.select_one(".board-num").get_text() == "5"
    assert board.find_all(recursive=False)[-1]["class"][0] == "rbar"                 # the bar closes the board
    assert re.findall(r"w-(\d+)", str(board.select_one(".rbar"))) == ["72", "14", "14"]
    assert '<p class="overall-meta">7 games · 2 sports · since 1999</p>' in html and '<h2 id="overall-h">All head-to-head sports</h2>' in html


def test_the_board_has_no_ties_column_when_there_are_no_ties():
    html = render.board_html(5, 3, 0)
    assert "board-t" not in html and "has-ties" not in html and html.count("board-side") == 2


# --- order and ids ----------------------------------------------------------------------------------------------------

def test_the_home_top_order_is_board_bell_next_meeting_summary_jump_list_note_then_the_cards(tmp_path):
    html = page(tmp_path, {"football": entry(sched("2026-11-14"))})
    main = soup(html).find("main")
    kids = [(c.name, c.get("id") or " ".join(c.get("class", []))) for c in main.find_all(recursive=False)]
    names = [k[1] for k in kids]
    assert names[:6] == ["totals", "bell-strip", "next-meeting", "series-summary", "jumps",
                         "not-included"]
    assert [k[0] for k in kids[6:9]] == ["article", "article", "div"] or kids[6][0] == "article"


def test_the_game_day_banner_stays_above_the_board(tmp_path):
    up = {"football": entry(sched("2026-11-14"))}
    html = page(tmp_path, up, now=eastern(2026, 11, 14, 13, 30))
    assert html.index('id="game-day"') < html.index('id="overall-h"') < html.index('id="bell-strip"') < html.index('id="next-meeting"')
    first = soup(html).find("main").find_all(recursive=False)[0]
    assert first.get("id") == "game-day"


def test_ids_stay_unique_and_the_full_bell_block_keeps_monon_bell(tmp_path):
    html = page(tmp_path, {"football": entry(sched("2026-11-14"))})
    ids = [e["id"] for e in soup(html).find_all(id=True)]
    assert len(ids) == len(set(ids))
    assert ids.count("monon-bell") == 1 and "bell-strip" in ids
    assert soup(html).find(id="monon-bell").find_parent("article")["id"] == "football"    # still on the football card
    assert soup(html).select_one('.bell-strip a[href="#monon-bell"]')


def test_the_bell_strip_names_the_holder_the_run_and_the_record(tmp_path):
    _, html = build(tmp_path, {"football": football(), "mens-lacrosse": lacrosse()})
    strip = soup(html).select_one("section.bell-strip")
    text = strip.get_text(" ", strip=True)
    assert strip.h2.get_text() == "The Monon Bell"
    lines = [p.get_text() for p in strip.find_all("p")]                            # the five made-up games, all Bell era
    assert lines == ["DePauw holds the Bell. 3 straight wins, since 2002.", "Since 1932: DePauw leads 3–1, 1 tie.",
                     "The Bell’s story · Year by year"]
    assert [s.get_text() for s in strip.select(".bell-now .sr-only")] == [".", "."]   # the two full stops are for screen readers


def test_no_bell_strip_without_a_football_bell_era(tmp_path):
    _, html = build(tmp_path, {"mens-lacrosse": lacrosse()})
    assert 'id="bell-strip"' not in html and soup(html).select_one("section.bell-strip") is None


# --- the jump list ---------------------------------------------------------------------------------------------------

def test_the_jump_list_has_one_row_per_sport_linking_to_its_card(tmp_path):
    _, html = build(tmp_path, {"football": football(), "mens-lacrosse": lacrosse()})
    doc = soup(html)
    rows = doc.select("nav.jumps a.jump")
    assert [r["href"] for r in rows] == ["#football", "#mens-lacrosse"]
    for r in rows:
        assert doc.find("article", id=r["href"][1:])                                 # every link lands on a card
    football_row = rows[0]
    assert football_row.select_one(".jn").get_text() == "Football"
    assert football_row.select_one(".jr").get_text() == "3–1–1" and football_row.select_one(".jr")["aria-hidden"] == "true"
    assert football_row.select_one(".sr-only").get_text() == "DePauw 3, Wabash 1, 1 tie"
    assert football_row.select_one(".jl").get_text() == "DePauw leads"
    assert rows[1].select_one(".jr").get_text() == "2–0–0" and "w-100" in str(rows[1])
    assert doc.select_one("nav.jumps .jump-hint").get_text() == "Records show DePauw wins, Wabash wins, ties."


def test_an_even_sport_says_even():
    assert render.lead_label({"depauw_wins": 4, "wabash_wins": 4, "ties": 1}) == "Tied"
    assert render.lead_label({"depauw_wins": 4, "wabash_wins": 5, "ties": 0}) == "Wabash leads"


def test_the_jump_list_covers_every_sport_on_the_real_data():
    data = render.load(ROOT / "data" / "series.json")
    doc = soup(render.render_index(data, now=eastern(2026, 11, 1), upcoming={}))
    assert [r["href"][1:] for r in doc.select("nav.jumps a.jump")] == list(data["sports"])
    assert all(doc.find("article", id=k) and doc.find(id=k + "-h") for k in data["sports"])      # old #sport links still land
    assert all("style=" not in str(r) for r in doc.select("nav.jumps"))


# --- the Bell-week countdown -------------------------------------------------------------------------------------------

def countdown(html):
    node = soup(html).select_one("#next-meeting .countdown")
    return node.get_text(" ", strip=True) if node else None


FOOTBALL_NOV14 = {"football": entry(sched("2026-11-14"))}


@pytest.mark.parametrize("today,expected", [
    ((2026, 11, 7), "7 days to the Bell game"),         # the first day of Bell week
    ((2026, 11, 13), "1 day to the Bell game"),         # singular
    ((2026, 11, 14), "Today is the Bell game"),         # game day, when the banner shows too
    ((2026, 11, 10), "4 days to the Bell game"),
])
def test_the_countdown_shows_for_the_football_game_within_seven_days(tmp_path, today, expected):
    html = page(tmp_path, FOOTBALL_NOV14, now=eastern(*today))
    assert countdown(html) == expected
    assert "next-meeting-bell" in soup(html).find(id="next-meeting")["class"]
    assert "Sat, Nov 14 · 1:07 PM" in soup(html).find(id="next-meeting").get_text()        # the date is always shown
    assert "hour" not in soup(html).find(id="next-meeting").get_text().lower()


def test_no_countdown_eight_days_out_or_when_there_is_no_game_ahead(tmp_path):
    for today in ((2026, 11, 6), (2026, 11, 1)):
        html = page(tmp_path, FOOTBALL_NOV14, now=eastern(*today))
        assert countdown(html) is None and soup(html).find(id="next-meeting")["class"] == ["next-meeting"]
        assert "Sat, Nov 14 · 1:07 PM" in html
    html = page(tmp_path, {}, now=eastern(2026, 11, 12))                              # no schedule at all
    assert 'id="next-meeting"' not in html and countdown(html) is None


def test_the_countdown_counts_eastern_calendar_days_not_hours(tmp_path):
    # 10:30 PM Nov 13 Eastern is already Nov 14 in UTC: still 1 day to go, and 12:30 AM Nov 14 Eastern is game day.
    assert countdown(page(tmp_path, FOOTBALL_NOV14, now=eastern(2026, 11, 13, 22, 30))) == "1 day to the Bell game"
    assert countdown(page(tmp_path, FOOTBALL_NOV14, now=eastern(2026, 11, 14, 0, 30))) == "Today is the Bell game"
    assert countdown(page(tmp_path, FOOTBALL_NOV14, now=eastern(2026, 11, 7, 0, 5))) == "7 days to the Bell game"


def test_the_countdown_is_only_for_a_football_game_that_is_the_next_meeting(tmp_path):
    basketball_first = {"football": entry(sched("2026-11-14")),
                        "mens-basketball": entry(sched("2026-11-12", "7:00 PM", "home", "Neal Fieldhouse, Greencastle, Ind."))}
    html = page(tmp_path, basketball_first, now=eastern(2026, 11, 10))
    assert countdown(html) is None and "Men’s Basketball, Thu, Nov 12" in soup(html).find(id="next-meeting").get_text()
    only_basketball = {"mens-basketball": entry(sched("2026-11-12", "7:00 PM", "home", "Neal Fieldhouse, Greencastle, Ind."))}
    assert countdown(page(tmp_path, only_basketball, now=eastern(2026, 11, 10))) is None
    postponed = {"football": entry(sched("2026-11-14", status="postponed"))}
    assert countdown(page(tmp_path, postponed, now=eastern(2026, 11, 10))) is None


def test_there_is_no_countdown_to_a_second_game_in_a_season(tmp_path):
    """Only a season's first football game is the Bell game (facts.is_bell_game): in the week of a playoff rematch the
    plain next-meeting box shows, whether the first game is in the history, waits for its result or is still ahead."""
    first, again = sched("2027-11-13"), sched("2027-11-27", "12:00 PM")
    both = {"football": entry(first, again)}
    assert countdown(page(tmp_path, both, now=eastern(2027, 11, 10))) == "3 days to the Bell game"     # the first one
    for schedule, now in ((both, (2027, 11, 22)), (both, (2027, 11, 27))):                              # result pending
        html = page(tmp_path, schedule, now=eastern(*now))
        assert countdown(html) is None and soup(html).find(id="next-meeting")["class"] == ["next-meeting"]
        assert "Nov 27 · 12:00 PM" in soup(html).find(id="next-meeting").get_text()
    best = ("football", again)
    assert render.bell_week_days(best, dt.date(2027, 11, 24), [{"date": "2027-11-13"}, again]) is None  # in the history
    assert render.bell_week_days(best, dt.date(2027, 11, 24), [{"date": "2026-11-14"}, again]) == 3     # last year's is
    january = ("football", sched("2028-01-09"))
    assert render.bell_week_days(january, dt.date(2028, 1, 5), [{"date": "2027-11-13"}]) is None


def test_a_postponed_first_game_leaves_the_countdown_to_the_next_one(tmp_path):
    """A postponed game was not played, so the game after it is the season's first."""
    schedule = {"football": entry(sched("2027-11-13", status="postponed"), sched("2027-11-20"))}
    assert countdown(page(tmp_path, schedule, now=eastern(2027, 11, 13))) == "7 days to the Bell game"


def test_the_countdown_window_is_one_named_constant():
    assert render.BELL_WEEK_DAYS == 7
    best = ("football", {"date": "2026-11-14"})
    assert render.bell_week_days(best, dt.date(2026, 11, 7)) == 7
    assert render.bell_week_days(best, dt.date(2026, 11, 6)) is None
    assert render.bell_week_days(best, dt.date(2026, 11, 15)) is None                 # the game has been played
    assert render.bell_week_days(None, dt.date(2026, 11, 7)) is None
