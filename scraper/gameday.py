"""
Game-day mode: when is a DePauw vs. Wabash game being played, and has its result arrived?

Three things use this, and all need only the stored data (data/upcoming.json and data/series.json, fetched from the data branch):

  * the gate (`python scraper/gameday.py gate`), the first and fastest job of the workflow. It decides which
    sports the run reads (`plan`):
      one of the two daily schedules,              every sport
        a hand-started manual run
      game-day run (one the watcher started, or    only the sports whose window is open (when none is, the
        a manual run with gameday ticked)          sports whose game today has started or finished): `gameday_sports`
      push to main                                 nothing (stored data, re-merged), unless the push changed the
                                                   scraper, sources.json or the locked Python packages
                                                   (requirements.txt; SCRAPE_ON_PUSH): then every sport
      any other schedule                           the run stops at the gate (a schedule the workflow no longer
                                                   has, say: never a full read the workflow did not ask for)
    Game days rely on the game-day watcher (watcher.py), which starts an update every 15 minutes; the workflow
    has no frequent schedule of its own (the 30-minute one was removed in December 2026).
  * the game-day watcher (watcher.py), which reuses the window rules below.
  * the page banner (render.py), which asks for the phase of each game being played today.

Standard library only (the gate job installs nothing), and nothing here reads the clock: "now" is passed in.

The gate reads sport keys from series.json on the data branch, and a game-day scope is made of them. It keeps
only the keys scraper/sources.json names (`known_sports`) before it plans, so no other sport key from the data
branch reaches the run's outputs, its plan line or the scraper's arguments; a key it leaves out is named in the log with
repr(), on one line.

The window for a game (a sport's games on one date)
  starts   at the first game's scheduled start, or noon Eastern when no game on that date has a time;
  ends     when the history has as many games on that date as the schedule lists (the result is in, on
           either school's history page), or at 3 AM Eastern the next day, whichever comes first.
A postponed game opens no window. A game the schedule shows finished stays in data/upcoming.json (marked
final) until the history has every game of its day (upcoming.settle_days), which is what keeps the window open
until the last result arrives: a doubleheader whose game 1 is in reads 1 of 2, never 1 of 1.

Phases shown by the banner, for games dated today (Eastern):
  pregame   before the start
  underway  after the start, result not in yet (also when only some of a doubleheader is in)
  final     the history has every game on the date
The banner is for the calendar day only: after midnight Eastern it is gone at the next deploy, even
though the window can stay open until 3 AM so the result still gets scraped.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import meetings
from timeutil import from_eastern, parse_clock, to_eastern

ROOT = Path(__file__).resolve().parent.parent
UPCOMING = ROOT / "data" / "upcoming.json"
SERIES = ROOT / "data" / "series.json"
SOURCES = ROOT / "scraper" / "sources.json"

# The workflow's two daily schedules (UTC), at jittered minutes (not :00 or :30, when GitHub is busiest). They are
# its only schedules: a test checks that the workflow's cron lines are exactly these, in this order.
DAILY_CRONS = ("19 10 * * *", "47 3 * * *")

# A push to main reads nothing from the schools unless it changed one of these (a parser fix or a new sport
# should go live with fresh data, not wait for the next daily run). requirements.txt is here so a change to the
# locked Python packages (a Dependabot pip update, say a new HTML parser) is tested against the live pages as
# soon as it merges; requirements.in only changes together with it, and the npm lock (the HTML validator) does
# not affect scraping.
SCRAPE_ON_PUSH = ("scraper/scrape.py", "scraper/upcoming.py", "scraper/merge.py", "scraper/politeness.py",
                  "scraper/sources.json", "requirements.txt")
ALL = "all"     # the scope that reads every sport

NOON = dt.time(12, 0)
WINDOW_END = dt.time(3, 0)        # Eastern, on the day after the game

PREGAME, UNDERWAY, FINAL = "pregame", "underway", "final"


def games_on(date: str, scheduled: list, history: list) -> tuple[list, list]:
    """(games still on the schedule for `date`, games the history has on `date`). A postponed game is not
    being played, and a history game with no usable date can never be on a game day."""
    sched = [g for g in scheduled if g["date"] == date and g.get("status") != "postponed"]
    hist = [g for g in history if g["date"] == date and g.get("date_known", True)]
    return sched, hist


def start_of(sched: list, date: dt.date) -> dt.datetime:
    """When the first game on `date` starts, as an aware UTC time: the earliest start time any game lists,
    or noon Eastern when none has one (TBA)."""
    known = [t for t in (parse_clock(g.get("time")) for g in sched) if t]
    return from_eastern(dt.datetime.combine(date, min(known) if known else NOON))


def window_end(date: dt.date) -> dt.datetime:
    return from_eastern(dt.datetime.combine(date + dt.timedelta(days=1), WINDOW_END))


def todays_games(now: dt.datetime, upcoming: dict, sports: dict) -> list:
    """What is being played today (Eastern), one entry per sport that has a game on the date:
    {key, name, date, games (the schedule's), results (the history's), start, phase}."""
    today = to_eastern(now)[0].date()
    out = []
    for key, s in sports.items():
        sched, hist = games_on(today.isoformat(), upcoming.get(key, {}).get("games", []), s["games"])
        expected = max(len(sched), len(hist))
        if not expected:
            continue
        start = start_of(sched, today) if sched else None
        if len(hist) >= expected:
            phase = FINAL
        elif start is not None and now < start and not hist:
            phase = PREGAME
        else:
            phase = UNDERWAY
        out.append({"key": key, "name": s["name"], "date": today.isoformat(), "games": sched, "results": hist,
                    "start": start, "phase": phase})
    return out


def open_windows(now: dt.datetime, upcoming: dict, sports: dict) -> list:
    """Why a game-day window is open right now, one reason per sport whose window is open (the watcher's status
    line). Games dated yesterday are looked at too, because a window runs until 3 AM the next day."""
    today = to_eastern(now)[0].date()
    reasons = []
    for date in (today - dt.timedelta(days=1), today):
        for key, s in sports.items():
            sched, hist = games_on(date.isoformat(), upcoming.get(key, {}).get("games", []), s["games"])
            if not sched or len(hist) >= len(sched):
                continue                      # nothing scheduled, or every result is already in
            if start_of(sched, date) <= now < window_end(date):
                reasons.append(f"{s['name']} {date.isoformat()}: {len(hist)} of {len(sched)} result(s) in")
    return reasons


def gameday_sports(now: dt.datetime, upcoming: dict, sports: dict) -> list:
    """The sports a game-day run reads. While any window is open: only the sports whose window is open (a game
    later today is not read before it starts, and one already finished is not read again). When none is open:
    the sports whose game today (or yesterday, until 3 AM) has started or finished, so the watcher's last update
    after the final result still reads what was played. A game with no start time counts from noon, like its
    window. Games not yet started are never read."""
    today = to_eastern(now)[0].date()
    open_keys, begun = set(), set()
    for date in (today - dt.timedelta(days=1), today):
        if date != today and now >= window_end(date):
            continue
        for key, s in sports.items():
            sched, hist = games_on(date.isoformat(), upcoming.get(key, {}).get("games", []), s["games"])
            if not (sched or hist):
                continue
            if sched and now < start_of(sched, date):
                continue                      # not started yet: nothing new on its pages
            begun.add(key)
            if sched and len(hist) < len(sched):
                open_keys.add(key)
    keys = open_keys or begun
    return [k for k in sports if k in keys]


def plan(now: dt.datetime, event: str, schedule: str, gameday_input: bool, changed,
         upcoming: dict | None, sports: dict | None) -> tuple[bool, str, str]:
    """(run?, scope, why). Scope is ALL, "" (read nothing: stored data only) or comma-separated sport keys.
    `changed` is the list of files a push changed, or None when it could not be worked out (then the push
    reads everything, the safe side for correctness). The only run that stops here is one started by a schedule
    that is not one of DAILY_CRONS (GitHub firing a schedule after it was taken out of the workflow, say): it
    reads nothing rather than every sport, so no schedule the workflow does not have can add requests to the
    schools' sites."""
    if event == "schedule" and schedule not in DAILY_CRONS:
        return False, "", f"a schedule this workflow does not have ({schedule or 'none named'}), so it reads nothing"
    if event == "workflow_dispatch" and gameday_input:
        keys = gameday_sports(now, upcoming, sports)
        return True, ",".join(keys), ("game-day update: reads " + ", ".join(keys) if keys
                                      else "game-day update, but no game today: reads nothing")
    if event == "push":
        if changed is None:
            return True, ALL, "push: could not tell which files changed, so it reads every sport"
        hits = [f for f in changed if f in SCRAPE_ON_PUSH]
        if hits:
            return True, ALL, "push changed " + ", ".join(hits) + ", so it reads every sport"
        return True, "", "push: reads nothing from the schools (stored data, re-merged)"
    return True, ALL, "a daily or hand-started run reads every sport"


def load_inputs(upcoming_path: Path = UPCOMING, series_path: Path = SERIES) -> tuple[dict, dict]:
    """(upcoming games per sport, sports from series.json). A missing schedule file is an empty schedule;
    a missing or unreadable series file raises, because the gate cannot judge a result without it."""
    upcoming = meetings.load_upcoming(upcoming_path)
    sports = json.loads(Path(series_path).read_text(encoding="utf-8"))["sports"]
    return upcoming, sports


def known_sports(sports: dict, sources_path: Path = SOURCES) -> tuple[dict, list]:
    """(the sports whose key scraper/sources.json names, the keys left out). series.json lives on the data branch,
    so its keys are not trusted as they are: a key with a space, a comma or a line break would otherwise reach the
    gate's outputs and the scraper's --only argument. Raises if sources.json cannot be read."""
    names = {s["key"] for s in json.loads(Path(sources_path).read_text(encoding="utf-8"))["sports"]}
    return {k: v for k, v in sports.items() if k in names}, [k for k in sports if k not in names]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gate", help="print run= and scope= (and write them to $GITHUB_OUTPUT when set)")
    g.add_argument("--schedule", default="", help="the cron string that started the run (empty for other triggers)")
    g.add_argument("--event", default="", help="what started the run (github.event_name)")
    g.add_argument("--gameday", default="", help="'true' when the game-day watcher started this run")
    g.add_argument("--changed", type=Path, help="for a push: a file listing the changed paths, one per line "
                                                "(missing: the changes are unknown and every sport is read)")
    g.add_argument("--now", help="ISO time with an offset, for local checks only (default: the real time)")
    g.add_argument("--upcoming", type=Path, default=UPCOMING)
    g.add_argument("--series", type=Path, default=SERIES)
    g.add_argument("--sources", type=Path, default=SOURCES)
    args = ap.parse_args(argv)

    now = dt.datetime.fromisoformat(args.now).astimezone(dt.timezone.utc) if args.now \
        else dt.datetime.now(dt.timezone.utc)
    event = args.event or ("schedule" if args.schedule else "")
    gameday_input = args.gameday == "true"
    changed = None
    if args.changed is not None and args.changed.is_file():
        changed = [line.strip() for line in args.changed.read_text(encoding="utf-8").splitlines() if line.strip()]
    try:
        needs_data = event == "workflow_dispatch" and gameday_input
        upcoming, sports = load_inputs(args.upcoming, args.series) if needs_data else (None, None)
        if sports is not None:
            sports, unknown = known_sports(sports, args.sources)
            if unknown:
                print("gate: left out sport keys in series.json that scraper/sources.json does not name: "
                      + ", ".join(repr(k) for k in unknown), file=sys.stderr)
        run, scope, why = plan(now, event, args.schedule, gameday_input, changed, upcoming, sports)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"gate could not read the data files: {exc!r}", file=sys.stderr)
        _output(False, "")
        return 1
    print(f"run={'true' if run else 'false'} scope={scope or '(nothing)'}: {why}")
    _output(run, scope)
    return 0


def _output(run: bool, scope: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"run={'true' if run else 'false'}\nscope={scope}\n")


if __name__ == "__main__":
    sys.exit(main())
