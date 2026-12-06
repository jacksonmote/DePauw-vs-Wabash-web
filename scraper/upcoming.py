"""
Parser for the Sidearm schedule pages of both schools (https://depauwtigers.com/sports/<sport>/schedule and
https://sports.wabash.edu/sports/<slug>/schedule, which share one layout), and the cross-check of the two.

Finds the games against one opponent (matched by the opponent id Sidearm puts on each game, never
by name) that have not been played yet, and returns them as plain dicts for data/upcoming.json.
The yearless schedule URL always serves the current season, so sources.json needs no yearly edit.

The page's embedded JSON is a widget feed cut off after 20 games, so it is not used; everything
comes from the visible game list.

A game is kept when it has no result, is not canceled and its opponent name is not a multi-team event
(is_multi_team: invitationals, relays, championships and the like, in every sport; swimming counts dual meets
only). A finished game is kept too, marked `"final": true`, when the caller asks for the ones dated today or
yesterday (`finished_since`), so the schedule itself says how many games a day has. merge_schedules compares the
two schools' lists (a game on both shows as DePauw lists it, any difference only logs a warning; a game only Wabash
lists is marked as such), and settle_days decides, date by date, which finished games stay in data/upcoming.json:
all of them while the history has fewer games on that date than the schedule lists, so the game-day window stays
open until every result is in (a doubleheader until both are). Whether a game is "upcoming" or "result pending" is
decided when the page is rendered, against today's date, not here.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from typing import Optional

from bs4 import BeautifulSoup

DATE_RE = re.compile(r"^([A-Z][a-z]{2})\w*\.?\s+(\d{1,2})(?:\s*\(([A-Z][a-z]{2})\))?$")
TIME_RE = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?$", re.I)
FULL_DATE_RE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
                          r" (\d{1,2}), (\d{4})\b")
TITLE_YEAR_RE = re.compile(r"\b(20\d{2}|19\d{2})(?:-\d{2})?\b")
CANCELED_RE = re.compile(r"\b(cancell?ed|ccd)\b", re.I)
POSTPONED_RE = re.compile(r"\b(postponed|ppd|suspended)\b", re.I)

MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
FULL_MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class ScheduleError(Exception):
    pass


def _text(el) -> str:
    return " ".join(el.get_text(" ", strip=True).split()) if el else ""


def warn(message: str) -> None:
    print(f"WARN {message}", file=sys.stderr)


def _season_start_year(soup: BeautifulSoup) -> Optional[int]:
    """'2026-27 Men's Basketball Schedule' and '2026 Football Schedule' both start in 2026."""
    title = _text(soup.title)
    m = TITLE_YEAR_RE.search(title)
    return int(m.group(1)) if m else None


def _year_for(month: int, day: int, weekday: Optional[str], li, season_year: Optional[int]) -> Optional[int]:
    """The schedule shows 'Nov 14 (Sat)' with no year. Prefer a full date written in the game's own
    links ('...on November 14, 2026 at 1:07 p.m.'), then the season's start year or the next one,
    whichever puts the weekday right (or, with no weekday, whichever keeps Aug-Dec in the first year)."""
    for el in li.find_all(attrs={"aria-label": True}):
        m = FULL_DATE_RE.search(el["aria-label"])
        if m and FULL_MONTHS[m.group(1)] == month and int(m.group(2)) == day:
            return int(m.group(3))
    if season_year is None:
        return None
    candidates = []
    for year in (season_year, season_year + 1):
        try:
            d = dt.date(year, month, day)
        except ValueError:
            continue
        if weekday is None or WEEKDAYS[d.weekday()] == weekday:
            candidates.append(year)
    if not candidates:
        return None
    if len(candidates) == 2 or weekday is None:
        return season_year if month >= 8 else season_year + 1
    return candidates[0]


def _clock(text: str) -> Optional[str]:
    m = TIME_RE.match(text.strip())
    if not m:
        return None
    hour, minute, half = int(m.group(1)), m.group(2) or "00", m.group(3).upper()
    return f"{hour}:{minute} {half}M"


def _site(li) -> Optional[str]:
    loc = li.select_one(".sidearm-schedule-game-location")
    spans = [_text(s) for s in loc.find_all("span")] if loc else []
    spans = [s for s in spans if s and s.upper() != "TBA"]
    if not spans:
        return None
    # Home games list "Greencastle, Ind." then the facility; neutral sites give "Facility; City, State".
    site = ", ".join(reversed(spans)) if len(spans) > 1 else spans[0]
    return site.replace("; ", ", ")


def _game_date(li, season_year) -> Optional[str]:
    """The ISO date of one schedule row, or None when it cannot be read (the caller decides whether to warn)."""
    spans = [_text(s) for s in li.select(".sidearm-schedule-game-opponent-date > span")]
    m = DATE_RE.match(spans[0]) if spans else None
    if not m or m.group(1) not in MONTHS:
        return None
    month, day = MONTHS[m.group(1)], int(m.group(2))
    year = _year_for(month, day, m.group(3), li, season_year)
    try:
        return dt.date(year, month, day).isoformat() if year else None
    except ValueError:
        return None


# Only a head-to-head game belongs in "Next meeting". A listing whose name says it is a tournament, or that names
# more than one opponent, is a multi-team event even when Sidearm gives it the other school's id (a Wabash-hosted
# invitational on DePauw's page carries Wabash's id). Whole words only, so "Opener" is not "Open".
MULTI_TEAM_RE = re.compile(
    r"\b(invitationals?|relays?|championships?|classic|open|tri|quad|triangular|quadrangular|tri-meet)\b|"
    r"[,/&;]|\band\b", re.I)


def is_multi_team(name: str) -> bool:
    """True for an opponent listing like 'Wabash Invitational', 'Wabash/Franklin', 'Wabash, Franklin and Rose-Hulman'
    or 'NCAC Championships'. A plain school name, with or without '(DH)', is false."""
    return bool(MULTI_TEAM_RE.search(name or ""))


def parse_schedule(html: str, *, opponent_id: int, canceled: Optional[list] = None,
                   finished_since: Optional[dt.date] = None) -> list:
    """The games against one opponent that have no result and are not canceled. When `canceled` is a list,
    the dates of the canceled games are appended to it (settle_days counts a day with a canceled game by the
    schedule's own rows).

    With `finished_since`, a finished game dated on or after it is kept as well, in its place in the page's
    order, with `"final": True` (its `status` is left as the page gives it). Older finished games are left out
    silently, as without it. A game that is not finished never carries the key."""
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one("ul.sidearm-schedule-games-container")
    if container is None:
        raise ScheduleError("schedule list not found (layout changed or wrong page)")
    season_year = _season_start_year(soup)

    games = []
    for li in container.select("li.sidearm-schedule-game"):
        if li.get("data-game-opponent-id") != str(opponent_id):
            continue
        if is_multi_team(_text(li.select_one(".sidearm-schedule-game-opponent-name"))):
            continue

        status = _text(li.select_one(".sidearm-schedule-game-result"))
        header = _text(li.select_one(".sidearm-schedule-game-opponent-date"))
        tail = f"{status} {header} {' '.join(li.get('class', []))}"
        if CANCELED_RE.search(tail):
            if canceled is not None and (when := _game_date(li, season_year)):
                canceled.append(when)
            continue
        # A finished game has a result in the history page; the schedule only repeats it. One dated today or
        # yesterday is kept when asked for, so the day's count of games comes from the schedule itself.
        classes = li.get("class", [])
        finished = "sidearm-schedule-game-completed" in classes or bool(re.match(r"^[WLT],?\s", status))
        if finished:
            when = _game_date(li, season_year) if finished_since is not None else None
            if when is None or when < finished_since.isoformat():
                continue

        spans = [_text(s) for s in li.select(".sidearm-schedule-game-opponent-date > span")]
        m = DATE_RE.match(spans[0]) if spans else None
        if not m or m.group(1) not in MONTHS:
            warn(f"schedule: unreadable date {spans[:1]!r} on game {li.get('data-game-id')}")
            continue
        month, day, weekday = MONTHS[m.group(1)], int(m.group(2)), m.group(3)
        year = _year_for(month, day, weekday, li, season_year)
        if year is None:
            warn(f"schedule: could not work out the year for {spans[0]!r}")
            continue
        try:
            date = dt.date(year, month, day).isoformat()
        except ValueError:
            warn(f"schedule: impossible date {year}-{month}-{day}")
            continue

        clock = _clock(spans[1]) if len(spans) > 1 else None
        time_note = spans[1] if len(spans) > 1 and clock is None and spans[1].lower().startswith("following") else None
        kind = "neutral" if "sidearm-schedule-neutral-game" in classes else \
               "away" if "sidearm-schedule-away-game" in classes else \
               "home" if "sidearm-schedule-home-game" in classes else "unknown"

        game = {
            "date": date,
            "time": clock,
            "time_note": time_note,
            "location": kind,
            "site": _site(li),
            "status": "postponed" if POSTPONED_RE.search(tail) else "scheduled",
            "doubleheader": "(DH)" in _text(li.select_one(".sidearm-schedule-game-opponent-name")),
        }
        if finished:
            game["final"] = True
        games.append(game)
    return sorted(games, key=lambda g: g["date"])  # stable, so a doubleheader stays game 1 then game 2


# --------------------------------------------------------------------------- #
# Cross-checking DePauw's schedule against Wabash's
# --------------------------------------------------------------------------- #

FLIP_LOCATION = {"home": "away", "away": "home"}
SITE_WORDS = re.compile(r"[^a-z0-9 ]")
STATE_FIXES = {"ind": "in", "indiana": "in"}
SCHEDULE_DATE_WINDOW = 3


def flip_location(g: dict) -> dict:
    """A game from Wabash's schedule, written from Wabash's side, as DePauw's point of view."""
    return {**g, "location": FLIP_LOCATION.get(g["location"], g["location"])}


def _site_words(site: Optional[str]) -> set:
    words = SITE_WORDS.sub(" ", (site or "").lower()).split()
    return {STATE_FIXES.get(w, w) for w in words}


def same_site(a: Optional[str], b: Optional[str]) -> bool:
    """'Scheumann Stadium, Muncie, Ind.' and 'Scheumann Stadium, Muncie, IN' are the same place, and
    'Greencastle, IN' is a shorter way to name 'Neal Fieldhouse, Greencastle, Ind.'."""
    wa, wb = _site_words(a), _site_words(b)
    return not wa or not wb or wa <= wb or wb <= wa


def merge_schedules(label: str, depauw: list, wabash: list) -> tuple:
    """DePauw's upcoming games with Wabash's schedule folded in. Returns (games, warnings).

    A game on both schedules is shown as DePauw lists it (source "both"); any difference in date,
    time, site, place or status becomes a warning. A game only Wabash lists is shown too, with source
    "wabash". Games match by date first (a doubleheader pairs in order), then by dates a few days
    apart. A game either school's schedule shows finished is `"final": True`. This never affects the records."""
    warnings = []
    pairs: dict = {}
    used_w: set = set()
    for di, gd in enumerate(depauw):
        for wi, gw in enumerate(wabash):
            if wi not in used_w and gw["date"] == gd["date"] and di not in pairs:
                pairs[di] = wi
                used_w.add(wi)
    edges = sorted((abs((dt.date.fromisoformat(gd["date"]) - dt.date.fromisoformat(gw["date"])).days), di, wi)
                   for di, gd in enumerate(depauw) if di not in pairs
                   for wi, gw in enumerate(wabash) if wi not in used_w)
    for gap, di, wi in edges:
        if gap <= SCHEDULE_DATE_WINDOW and di not in pairs and wi not in used_w:
            pairs[di] = wi
            used_w.add(wi)

    merged = []
    for di, gd in enumerate(depauw):
        game = dict(gd)
        game["source"] = "depauw"
        if di in pairs:
            gw = wabash[pairs[di]]
            game["source"] = "both"
            diffs = []
            if gw["date"] != gd["date"]:
                diffs.append(f"date (Wabash {gw['date']})")
            if gd.get("time") and gw.get("time") and gd["time"] != gw["time"]:
                diffs.append(f"time (Wabash {gw['time']})")
            if not same_site(gd.get("site"), gw.get("site")):
                diffs.append(f"site (Wabash {gw.get('site')})")
            if "unknown" not in (gd["location"], gw["location"]) and gd["location"] != gw["location"]:
                diffs.append(f"home/away (Wabash {gw['location']})")
            if gd["status"] != gw["status"]:
                diffs.append(f"status (Wabash {gw['status']})")
            if diffs:
                warnings.append(f"{label} {gd['date']}: DePauw's schedule and Wabash's differ on "
                                f"{', '.join(diffs)}; showing DePauw's")
            for k in ("time", "site"):
                if not game.get(k) and gw.get(k):
                    game[k] = gw[k]
            if gw.get("final"):
                game["final"] = True
        merged.append(game)
    for wi, gw in enumerate(wabash):
        if wi not in used_w:
            warnings.append(f"{label} {gw['date']}: only on Wabash's schedule; showing it as Wabash's")
            merged.append({**gw, "source": "wabash"})
    return sorted(merged, key=lambda g: g["date"]), warnings


# --------------------------------------------------------------------------- #
# A game that has just finished
# --------------------------------------------------------------------------- #

CARRY_DAYS = 1


def settle_days(new: list, old: list, *, history_dates: list, canceled: set, today: dt.date) -> list:
    """The games for data/upcoming.json: `new` (this run's merged schedule, finished games dated today or yesterday
    included and marked final) with each date settled by counting.

    A school's schedule page can show the final score before its history page does. Without the finished games
    in the file, a game would vanish from it while still missing from the records, and the game-day job (which
    compares the file with the history) would stop checking for the result; for a doubleheader it would read 1 of 1
    as soon as game 1 is in. So for a date that is today or yesterday (Eastern; after CARRY_DAYS nothing lingers):

      * the schedule lists a game on it (finished, still to come or postponed) or marks one canceled: the schedule
        is the day's count. While the history has fewer games on the date than the schedule lists (postponed
        games not counted), every game stays, finished ones included; once it has them all, the finished ones
        go. Nothing from the last run is carried beside the schedule's rows, so a start time moved on the day, a
        TBA that gets a time or a game postponed on the day leaves no phantom game.
      * the schedule lists nothing on it any more (a page that dropped the rows altogether): the last run's games
        on that date are carried by count, as many as the history is still missing, never a postponed one.

    On any other date a finished game is dropped and the rest are kept as listed."""
    reported: dict = {}
    for d in history_dates:
        reported[d] = reported.get(d, 0) + 1
    out = []
    for date in sorted({g["date"] for g in new} | {g["date"] for g in old}):
        listed = [g for g in new if g["date"] == date]
        age = (today - dt.date.fromisoformat(date)).days
        if not 0 <= age <= CARRY_DAYS:
            out.extend(g for g in listed if not g.get("final"))
            continue
        if listed or date in canceled:
            playing = [g for g in listed if g.get("status") != "postponed"]
            done = reported.get(date, 0) >= len(playing)
            out.extend(g for g in listed if not (done and g.get("final")))
            continue
        gone = [g for g in old if g["date"] == date and g.get("status") != "postponed"]
        waiting = len(gone) - reported.get(date, 0)          # dropped off the page and not in the history yet
        if waiting > 0:
            out.extend(gone[len(gone) - waiting:])
    return out
