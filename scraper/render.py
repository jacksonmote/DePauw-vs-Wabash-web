"""
Static site generator for the DePauw vs. Wabash page.

Reads data/series.json and data/upcoming.json (both fetched from the data branch by databranch.py; the render
stops with a message if they are missing) and, if present, the uncommitted .checked-at, plus the
hand-curated data/alumni.json, data/endowment.json, data/bell-heists.json and data/fun-facts.json (and
data/overrides.json, for the counts on the how-it-works page), and writes a finished site to site/:
  index.html                      the athletics home page (one of two pages with a deferred script)
  alumni/index.html               the alumni and endowment page (alumni.py; the other page with the deferred script)
  how-it-works/index.html         landing page; how-it-works/athletics/ and how-it-works/alumni/ (howitworks.py)
  bell-heist/index.html           public, unindexed fictional story, with two sections from the real heist stories (heists.py)
  heist-details/index.html        the sourced Monon Bell heist history (heists.py)
  monon-bell/index.html           the Monon Bell holder after every season since 1932 (belltimeline.py; the one
                                  page that loads bell.css)
  privacy/index.html              the privacy policy (privacy.py; no script, base CSP)
  accessibility/index.html        the accessibility page (accessibility.py; no script, base CSP)
  404.html                       root-relative URLs, noindex
  styles.css, bell.css (the year-by-year page only), the icons, easter-eggs.js (home and alumni only), three
  original easter-egg SVGs,
  fonts/ (the Barlow Condensed woff2 subset and OFL.txt),
  og-image.png and alumni-og-image.png (drawn by images.py), site.webmanifest,
  games.csv, data/series.json, data/alumni.json, data/endowment.json, data/bell-heists.json, robots.txt, sitemap.xml, .nojekyll, .well-known/security.txt
Every page gets its header and nav (site_nav), head tags and footer (site_footer: a page-specific data block,
then shared lines) here. Only the home and alumni pages load the optional deferred easter-eggs script; Pillow is needed only for images.

Every figure on the page comes from the data file. Anything missing or inconsistent
raises DataError and the script exits non-zero, so a bad data file can never produce
a blank or half-true page.

Usage:
  python scraper/render.py                      # data/series.json -> site/
  python scraper/render.py --data FILE --out DIR
  python scraper/render.py --now 2026-11-14T13:30     # preview game-day mode as if it were this Eastern time
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import re
import io
import shutil
import sys
from pathlib import Path
from urllib.parse import quote, urlparse

import accessibility
import bars
import belltimeline
import chart
import databranch
import facts
import gameday
import howitworks
import images
import meetings
import merge
import places
import privacy
import review
import sportpage
import alumni as alumni_page
import funfacts
import heists as heists_page
from timeutil import MONTH_ABBR, from_eastern, to_eastern

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "series.json"
STATIC = ROOT / "static"
OUT = ROOT / "site"
UPCOMING = ROOT / "data" / "upcoming.json"
OVERRIDES = ROOT / "data" / "overrides.json"
CHECKED_AT = ROOT / ".checked-at"  # written by scrape.py after a live run; never committed

SITE_URL = "https://depauwvswabash.com/"
SECURITY_TXT_PATH = ".well-known/security.txt"
SECURITY_TXT_DAYS = 364        # RFC 9116 wants Expires less than a year ahead; every deploy moves it, so it never goes stale
HOW_PATH = "how-it-works/"      # the landing page for the two plain-language pages, relative to the site root
HOW_ATHLETICS_PATH = HOW_PATH + "athletics/"
HOW_ALUMNI_PATH = HOW_PATH + "alumni/"
BASE_PATH = urlparse(SITE_URL).path  # "/" on the custom domain
ALUMNI_PATH = "alumni/"
ALUMNI_DATA = ROOT / "data" / "alumni.json"
ENDOWMENT_DATA = ROOT / "data" / "endowment.json"
HEIST_PATH = "heist-details/"
HEISTS_DATA = ROOT / "data" / "bell-heists.json"
FUNFACTS_DATA = ROOT / "data" / "fun-facts.json"
REPO_URL = "https://github.com/jacksonmote/DePauw-vs-Wabash-web"
SOURCE_HOST = "depauwtigers.com"
WABASH_HOST = "sports.wabash.edu"
SOURCE_HOSTS = (SOURCE_HOST, "www." + SOURCE_HOST, WABASH_HOST)
# Where DePauw's games vs. Wabash are played when the source gives no site (neutral sites are never guessed).
HOME_SITE, AWAY_SITE = places.HOME_SITE, places.AWAY_SITE

TITLE = "DePauw University vs. Wabash College: All-Time Head-to-Head Records"
# What follows a page's own name in its <title>. A <title> is written in Title Case ("Page Not Found"); headings
# and link text are sentence case ("Page not found").
TITLE_SUFFIX = " | DePauw vs. Wabash"
# The line under the site's name on the athletics pages.
SUBTITLE = "Every men’s game between DePauw and Wabash, from both schools’ own records."
# The two "back" links of the how-it-works pages and 404, one wording style (arrow first) everywhere.
BACK_ATHLETICS = "← Back to the head-to-head records"
BACK_ALUMNI = "← Back to the alumni and endowment page"
# The header line of the pages that serve both halves of the site (the how-it-works landing page and 404).
NEUTRAL_SUBTITLE = ("DePauw and Wabash, side by side: head-to-head athletics, notable graduates and endowments.")
# What the home page says is left out, above the cards. The maintainer's own words.
NOT_INCLUDED = ("Cross country, track, and golf aren’t counted: they’re meets with many teams, not head-to-head "
                "games. Swimming counts dual meets only.")
# The same note as the athletics how-it-works page words it, after "Left out:".
LEFT_OUT = ("cross country, track and field, and golf, which are multi-team events rather than "
            "head-to-head games. Swimming and diving counts dual meets only; invitationals and "
            "championships are left out.")
# The footer line of the athletics pages. What is left out is said once, above the cards (NOT_INCLUDED).
MEN_ONLY = "Men’s sports only, since Wabash is a men’s college."
# On every page, required: the site is unofficial and not affiliated.
DISCLAIMER = "An unofficial fan site, not affiliated with DePauw University or Wabash College."
REPO_LINK = "Code and data on GitHub"         # the footer's link to the repository
COPYRIGHT_HOLDER = "Jackson Mote and Joe Haynes"
COPYRIGHT_START = 2026
# The options of the "Which part of the site" dropdown in .github/ISSUE_TEMPLATE/enhancement.yml.
AREA_ATHLETICS, AREA_ALUMNI, AREA_SITE = "Athletics", "Alumni and endowment", "Whole site"

BELL_URL = "https://en.wikipedia.org/wiki/Monon_Bell"
BELL_STORY_LINK = "The Bell’s story"                    # the Bell strip's link to the football card's Bell block
BELL_URL_LINK = "The Monon Bell on Wikipedia"      # a link says where it goes; none opens with "Read"
# The one name for the link to the heist history page, wherever it appears (the football card, the year-by-year
# page, the joke page): the page's own name.
HEIST_LINK = heists_page.TITLE
# The one name for the links that open a correction form (the cards, every footer block).
CORRECTION_LINK = "Suggest a correction"
# The year overtime came to college football, so a Bell game can no longer end in a tie (DePauw Athletics'
# "Rivalry Facts" page; the tiger fact both-tie-rule in data/fun-facts.json says the same).
OVERTIME_START = 1996
# The Bell's weight as both schools' athletics pages give it (the tiger fact both-bell-weight says the same).
BELL_WEIGHT_POUNDS = 300
# Written in our own words. It holds no record, streak or other figure that changes: those come from the data.
# tests/test_tiger_facts.py keeps the weight and the tie rule here in step with the tiger facts.
BELL_HISTORY = (
    f"The Monon Bell is a {BELL_WEIGHT_POUNDS}-pound locomotive bell that once rode on a Monon Railroad engine. "
    f"Starting with the {facts.BELL_START} season it became the traveling trophy for the DePauw–Wabash "
    "football game, an idea credited to a DePauw alumnus. The winner takes the Bell home until the next "
    f"meeting. Before overtime came to college football in {OVERTIME_START}, a tied game left the Bell with "
    "the team that already had it. Students from both "
    "schools have also stolen and hidden the Bell many times over the years, which is now part of the lore."
)

# font-src 'self' lets the one bundled web font (static/fonts, served from this site) load; nothing is fetched
# from anywhere else.
CSP = ("default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; manifest-src 'self'; "
       "base-uri 'none'; form-action 'none'; object-src 'none'")
# The one web font, a Latin subset of Barlow Condensed Bold (SIL OFL; the license text is published beside it).
# Headings and big numbers use it; all body text is the system font. Preloaded because every page's title shows it.
WEB_FONT = "fonts/BarlowCondensed-Bold-latin.woff2"
FONT_LICENSE = "fonts/OFL.txt"

# The Bell-week box replaces the plain next-meeting box when the next meeting is the football game and it is this
# many days away or fewer (counted in Eastern calendar days, so it never shows hours).
BELL_WEEK_DAYS = 7

KEY_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
STREAK_RE = re.compile(r"^([WLT])(\d+)$")


class DataError(Exception):
    """The data file is missing, empty or inconsistent."""


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

def esc(value) -> str:
    return html.escape(str(value), quote=True)


UNSAFE_URL_CHARS = re.compile(r"[\\\s\x00-\x1f\x7f\"'<>`]")


def safe_url(url) -> str | None:
    """Only link to https pages on the two source sites; drop anything else (javascript:, http:, other hosts).

    Also dropped: a backslash (a browser reads it as a slash, so https://evil.example\\@depauwtigers.com/ goes to
    evil.example), any whitespace, control character or quote, a login (user:pass@), a port, and an uppercase
    scheme or host, none of which a source page uses. A link that passes is returned exactly as given."""
    if not isinstance(url, str) or UNSAFE_URL_CHARS.search(url) or not url.startswith("https://"):
        return None
    try:
        parts = urlparse(url)
        port = parts.port
    except ValueError:
        return None
    if parts.hostname not in SOURCE_HOSTS or parts.username is not None or parts.password is not None or port is not None:
        return None
    if parts.netloc != parts.netloc.lower() or "@" in parts.netloc or ":" in parts.netloc:
        return None
    return url


# Visible text uses the curly apostrophe (’) everywhere; the data files, sources.json, URLs, ids and games.csv
# keep the sources' straight one. The conversion happens once, when each page is written (curly_html), so
# every renderer can keep working with the sources' own spelling.
APOSTROPHE = re.compile(r"&#x27;|&#39;|'")
READ_ATTR = re.compile(r'(?<![\w-])(alt|aria-label|title|placeholder)="([^"]*)"')
# Meta tags whose content a reader sees (a link preview card, a search result), by name or property.
READ_META = {"description", "twitter:title", "twitter:description", "twitter:image:alt",
             "og:title", "og:description", "og:image:alt", "og:site_name"}


def curly(text: str) -> str:
    """The text with every straight apostrophe, plain or HTML-escaped, written as a curly one."""
    return APOSTROPHE.sub("\u2019", text)


def curly_html(page: str) -> str:
    """A finished page with the curly apostrophe in everything a reader sees or hears: text, the <title>, the
    description and share-card meta tags, and alt, aria-label, title and placeholder attributes. Links, ids,
    classes and every other attribute are left exactly as they were."""
    parts = re.split(r"(<[^>]*>)", page)
    for i, part in enumerate(parts):
        if not part.startswith("<") or part.startswith("<!"):
            parts[i] = curly(part) if not part.startswith("<!") else part
            continue
        if part.startswith("<meta"):
            label = re.search(r'(?<![\w-])(?:name|property)="([^"]*)"', part)
            if label and label.group(1) in READ_META:
                part = re.sub(r'(?<![\w-])content="([^"]*)"', lambda m: f'content="{curly(m.group(1))}"', part)
        parts[i] = READ_ATTR.sub(lambda m: f'{m.group(1)}="{curly(m.group(2))}"', part)
    return "".join(parts)


def report_url(sport_name: str | None = None) -> str:
    """Opens the data-correction issue form, with the sport filled in when the link comes from a card."""
    query = "template=data-correction.yml"
    if sport_name:
        query += f"&title={quote(curly('Data correction: ' + sport_name))}&sport={quote(curly(sport_name))}"
    return f"{REPO_URL}/issues/new?{query}"


def link_label(text: str, context: str | None) -> str:
    """An aria-label attribute (with its leading space) for a link whose text repeats on every card: the visible
    text first, then what it is about ("DePauw history: football"), so the accessible name still starts with what
    a sighted visitor reads (WCAG 2.5.3 Label in Name). Empty when there is no context to add."""
    return f' aria-label="{esc(text)}: {esc(context)}"' if context else ""


def sport_label(name: str) -> str:
    """A sport's name inside a label or a caption: "men's basketball", "football"."""
    return name.lower()


def report_link(sport_name: str | None = None) -> str:
    """The link to the data-correction form, under the one name every correction link has (CORRECTION_LINK)."""
    label = link_label(CORRECTION_LINK, sport_label(sport_name) if sport_name else None)
    return f'<a href="{esc(report_url(sport_name))}"{label}>{esc(CORRECTION_LINK)}</a>'


def enhancement_url(area: str) -> str:
    """Opens the enhancement issue form with "Which part of the site" filled in; `area` is one of its options."""
    return f"{REPO_URL}/issues/new?template=enhancement.yml&area={quote(area)}"


def enhancement_link(area: str) -> str:
    return f'<a href="{esc(enhancement_url(area))}">Suggest an enhancement</a>'


def fmt_num(x) -> str:
    """A score, margin or total for display: 4,459.5 and 147.5, but 4,612 and 153 (never 147.50 or 153.0)."""
    return f"{facts.num(x):,}"


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def fmt_date(iso: str) -> str:
    """'Oct 29, 2026', 'Sep 19, 1993': the month from timeutil.MONTH_ABBR."""
    d = dt.date.fromisoformat(iso)
    return f"{MONTH_ABBR[d.month - 1]} {d.day}, {d.year}"


def date_known(g: dict) -> bool:
    """False for a game whose only date was a placeholder (Wabash's oldest games sit on Jan 1)."""
    return g.get("date_known", True)


def undated_label(g: dict) -> str:
    """What stands in for a date: the season when it spans two years ("1954-55"), else the year."""
    season = str(g.get("season") or "")
    return season if "-" in season else facts.game_year(g)


def date_text(g: dict) -> str:
    """The game's date for display. A game with no usable date shows its season or year and says so, never a made-up day."""
    return fmt_date(g["date"]) if date_known(g) else f"{undated_label(g)} (date not recorded)"


def date_html(g: dict) -> str:
    if date_known(g):
        return f'<time datetime="{esc(g["date"])}">{esc(fmt_date(g["date"]))}</time>'
    label = esc(undated_label(g))
    shown = f'<time datetime="{label}">{label}</time>' if label.isdigit() else f"<span>{label}</span>"
    return f'{shown} <span class="date-note">(date not recorded)</span>'


def game_words(s: dict) -> tuple:
    """(singular, plural) for what a sport plays: games, or matches for tennis (from sources.json)."""
    one, many = s.get("unit") or ("game", "games")
    return one, many


def count_noun(n: int, words: tuple) -> str:
    return f"{n:,} {words[0] if n == 1 else words[1]}"


def copyright_line(now: dt.datetime | None = None) -> str:
    """'© 2026 Jackson Mote and Joe Haynes', or '© 2026–2027 Jackson Mote and Joe Haynes' once the build year (Eastern) is later."""
    year = to_eastern(now or dt.datetime.now(dt.timezone.utc))[0].year
    years = str(COPYRIGHT_START) if year <= COPYRIGHT_START else f"{COPYRIGHT_START}–{year}"
    return f"© {years} {COPYRIGHT_HOLDER}"


def fmt_stamp(iso: str, now: dt.datetime) -> str:
    """Short Eastern-time stamp for the footer: 'Oct 27, 11:48 PM', with the year only when it isn't this year."""
    local, _ = to_eastern(dt.datetime.fromisoformat(iso))
    hour = local.hour % 12 or 12
    year = f", {local.year}" if local.year != to_eastern(now)[0].year else ""
    return f"{MONTH_ABBR[local.month - 1]} {local.day}{year}, {hour}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def read_checked(path: Path | None) -> str | None:
    """The time of the last successful scrape, or None when there is no (valid) record of one.
    A build without a recorded check (a PR check, or a run where every sport failed) simply
    leaves 'Last checked' off the page instead of showing the build time."""
    if path is None:
        return None
    try:
        text = Path(path).read_text(encoding="utf-8").strip()
        stamp = dt.datetime.fromisoformat(text)
    except (OSError, ValueError):
        return None
    return text if stamp.tzinfo is not None else None


def streak_text(code: str, noun: str = "") -> str:
    """`noun` (a sport's own word, "meets" or "matches") follows "straight": "has won 3 straight meets"."""
    kind, n = STREAK_RE.match(code).groups()
    n = int(n)
    tail = f" {noun}" if noun else ""
    if kind == "W":
        return "DePauw won the last meeting" if n == 1 else f"DePauw has won {n} straight{tail}"
    if kind == "L":
        return "Wabash won the last meeting" if n == 1 else f"Wabash has won {n} straight{tail}"
    return "The last meeting ended in a tie" if n == 1 else f"The last {n} meetings ended in ties"


def derive_streak(games: list) -> str:
    last = games[-1]["result"]
    n = 0
    for g in reversed(games):
        if g["result"] != last:
            break
        n += 1
    return f"{last}{n}"


NBSP = "\u00a0"    # a no-break space: written as &nbsp; in the game rows' result (result_html)


def score_text(g: dict, keep_together: bool = False) -> str:
    """Winner first: 'DePauw 41, Wabash 20', 'Wabash 24, DePauw 17', 'Tie 7–7'. With keep_together each team's
    name and its score (and "Tie" and the tie's score) are joined by a no-break space, so a line can break only
    after the comma, and a result with no score keeps "score not recorded" together, so it can break only before
    "score"; only the game rows ask for it (result_html), and every other use keeps ordinary spaces."""
    sp = NBSP if keep_together else " "
    if not facts.has_score(g):
        winner = {"W": "DePauw won", "L": "Wabash won", "T": "Tie"}[g["result"]]
        return f"{winner} · score{sp}not{sp}recorded"
    d, w = fmt_num(g["depauw"]), fmt_num(g["wabash"])
    if g["result"] == "W":
        return f"DePauw{sp}{d}, Wabash{sp}{w}"
    if g["result"] == "L":
        return f"Wabash{sp}{w}, DePauw{sp}{d}"
    tie = facts.TIE_FORMAT.format(depauw=d, wabash=w)
    return tie.replace(" ", NBSP) if keep_together else tie


NO_SITE = "Site not recorded"
CSV_NO_SITE = "not recorded"        # the same thing in the `location` column of games.csv


def no_site(g: dict) -> bool:
    """A game only Wabash lists, marked neutral with no site: Wabash's page listing no place (merge.no_place)."""
    return g.get("source") == "wabash" and merge.no_place(g)


def where_text(g: dict) -> str:
    """'Home · Greencastle, Ind.' and so on. A game with no recorded place (no_site) reads 'Site not recorded',
    never 'Neutral'."""
    if no_site(g):
        return NO_SITE
    label = {"home": "Home", "away": "Away", "neutral": "Neutral"}.get(g["location"], "Site unknown")
    site = places.ap_place(g.get("site")) or {"home": HOME_SITE, "away": AWAY_SITE}.get(g["location"])
    return f"{label} · {site}" if site else label


PLACE_WORDS = {"home": "at DePauw", "away": "at Wabash", "neutral": "at a neutral site"}


def place_words(place: dict) -> str:
    """A school's place for a game, in a note: 'at Wabash (Crawfordsville, Ind.)', 'at a neutral site'."""
    site = places.ap_place(place.get("site"))
    return PLACE_WORDS[place["location"]] + (f" ({site})" if site else "")


WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def fmt_when(g: dict, today: dt.date) -> str:
    """'Sat, Nov 14 · 1:07 PM'. The year appears only when the game is not in this year."""
    d = dt.date.fromisoformat(g["date"])
    year = f", {d.year}" if d.year != today.year else ""
    day = f"{WEEKDAYS[d.weekday()]}, {MONTH_ABBR[d.month - 1]} {d.day}{year}"
    if g.get("status") == "postponed":
        return f"{day} · Postponed"
    return f"{day} · {g.get('time') or g.get('time_note') or 'Time TBA'}"


def meeting_site(g: dict, *, mark_neutral: bool = True) -> str:
    """Where the next meeting is played; a neutral-site game says so before the stadium: 'Neutral site · Lucas Oil'."""
    site = places.ap_place(g.get("site")) or {"home": HOME_SITE, "away": AWAY_SITE}.get(g.get("location"))
    if g.get("location") == "neutral":
        return f"Neutral site · {site}" if site and mark_neutral else site or "Neutral site"
    return site or "Site TBA"


def join_and(items: list) -> str:
    """'a', 'a and b', 'a, b, and c': a serial comma whenever there are three or more items."""
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def fmt_when_group(games: list, today: dt.date) -> str:
    """fmt_when for one meeting, which may be several games on one date:
    'Wed, Apr 28, 2027 · Doubleheader · 12:00 PM and 3:30 PM'. A game without a time says TBA."""
    first = games[0]
    if len(games) == 1 or first.get("status") == "postponed":
        return fmt_when(first, today)
    day = fmt_when({**first, "time": "x"}, today).split(" · ")[0]
    label = "Doubleheader" if len(games) == 2 else f"{len(games)} games"
    return f"{day} · {label} · {join_and([g.get('time') or 'TBA' for g in games])}"


def meeting_html(games: list, today: dt.date) -> str:
    """The next meeting as HTML. `games` is one meeting's games (meetings.next_group), all on one date."""
    sites = list(dict.fromkeys(meeting_site(g) for g in games))
    html = (f'<time datetime="{esc(games[0]["date"])}">{esc(fmt_when_group(games, today))}</time>'
            f' · {esc(" / ".join(sites))}')
    if all(g.get("source") == "wabash" for g in games):
        html += ' <span class="date-note">(from Wabash’s schedule)</span>'
    return html


def tidy_note(note) -> str:
    """A source's note on a game without its brackets and with a space in "2OT": "(1ot)" -> "1 OT", "2OT" -> "2 OT",
    "(7 inn.)" -> "7 inn.". This is what games.csv holds; the pages go one step further (fmt_note)."""
    text = str(note or "").strip()
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    return re.sub(r"(?i)\b(\d+)\s*ot\b", r"\1 OT", text)


def fmt_note(note) -> str:
    """A game's note as a page shows it. The schools type overtime and innings several ways ("(1ot)", "OT",
    "2OT", "OT 2", "16 inn.", "7 innings"); the pages write each one way, for display only, as they do places:
    "OT" for one overtime, "2 OT" for more, and "16 innings". Any other note is shown as the school wrote it. The
    data files keep the schools' own wording, and games.csv holds what it always did (tidy_note)."""
    text = tidy_note(note)
    text = re.sub(r"(?i)\bot\s*(\d+)\b", r"\1 OT", text)                  # "OT 2" -> "2 OT"
    text = re.sub(r"\b1 OT\b", "OT", text)                                # one overtime is just "OT"
    return re.sub(r"(?i)\b(\d+)\s*inn(?:ings?\b|\.|\b)", r"\1 innings", text)


# --------------------------------------------------------------------------- #
# Loading and validation
# --------------------------------------------------------------------------- #

GAME_FIELDS = ("date", "location", "result", "depauw", "wabash")


def load(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DataError(f"{path} not found") from None
    except json.JSONDecodeError as exc:
        raise DataError(f"{path} is not valid JSON: {exc}") from None

    if not isinstance(data, dict):
        raise DataError("data file is not a JSON object")
    sports = data.get("sports")
    if not isinstance(sports, dict) or not sports:
        raise DataError("data file has no sports")
    totals = data.get("totals")
    if not isinstance(totals, dict):
        raise DataError("data file has no totals")
    try:
        dt.datetime.fromisoformat(str(data.get("updated_at")))
    except ValueError:
        raise DataError("data file has no valid updated_at timestamp") from None

    sums = {"depauw_wins": 0, "wabash_wins": 0, "ties": 0, "games_played": 0}
    for key, s in sports.items():
        if not KEY_RE.match(str(key)):
            raise DataError(f"unsafe sport key {key!r}")
        games = s.get("games") if isinstance(s, dict) else None
        if not games:
            raise DataError(f"{key}: no games")
        for g in games:
            required = GAME_FIELDS if g.get("score_known", True) else ("date", "location", "result")
            missing = [f for f in required if g.get(f) is None]
            if missing:
                raise DataError(f"{key}: game {g.get('date')} is missing {missing}")
            if g["result"] not in ("W", "L", "T"):
                raise DataError(f"{key}: game {g['date']} has result {g['result']!r}")
            try:
                dt.date.fromisoformat(g["date"])
            except ValueError:
                raise DataError(f"{key}: bad date {g['date']!r}") from None
        for field in ("name", "source_url", "record", "games_played", "points"):
            if s.get(field) in (None, ""):
                raise DataError(f"{key}: missing {field}")
        if s["games_played"] != len(games):
            raise DataError(f"{key}: games_played {s['games_played']} but {len(games)} games listed")
        rec = s["record"]
        by_result = {r: sum(1 for g in games if g["result"] == r) for r in "WLT"}
        if (rec["depauw_wins"], rec["wabash_wins"], rec["ties"]) != (by_result["W"], by_result["L"], by_result["T"]):
            raise DataError(f"{key}: record does not match the game list")
        sums["depauw_wins"] += rec["depauw_wins"]
        sums["wabash_wins"] += rec["wabash_wins"]
        sums["ties"] += rec["ties"]
        sums["games_played"] += s["games_played"]
    if {k: totals.get(k) for k in sums} != sums:
        raise DataError("totals do not match the sum of the sports")
    return data


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #

# Icon files written to the site root (see build()): link tag attributes and the manifest entries.
# The browser's own chrome (address bar, splash screen) takes these from the meta tags and the manifest. They are
# the header and page colors in static/styles.css (--color-header and --color-page, light and dark); a test reads
# the stylesheet and fails if they drift apart.
THEME_LIGHT, THEME_DARK = "#f4f1e8", "#0f0f0f"   # the header band's color in each mode
BACKGROUND = "#f4f1e8"                           # the page's light-mode background


def preview_info(data: dict, label: str | None = None) -> dict:
    """What the share card shows, all from the data: the totals and the current Monon Bell holder. The
    image URL carries a version that changes only when those do, so chat apps refetch a new picture."""
    t = data["totals"]
    football = data["sports"].get("football")
    bell = facts.bell(football["games"]) if football else None
    holder = bell["holder"] if bell else None
    alt = (f"DePauw vs. Wabash all-time totals: DePauw {t['depauw_wins']:,} wins, "
           f"Wabash {t['wabash_wins']:,} wins" + (f", {plural(t['ties'], 'tie')}" if t["ties"] else "") + "."
           + (f" {holder} holds the Monon Bell." if holder else "") + (f" {label}." if label else ""))
    return {"image": f"{SITE_URL}og-image.png?v={images.og_version(t, holder, label)}", "alt": alt,
            "holder": holder, "label": label}


def alumni_preview_info(endowment: dict) -> dict:
    """The alumni share card shows the endowment per student for each school (no overall alumni score). The
    image URL carries a version that changes only when a drawn figure does."""
    per = alumni_page.per_student(endowment)
    even = alumni_page.about_even(endowment)
    values = [("DePauw", f"${per['depauw']:,}"), ("Wabash", f"${per['wabash']:,}")]
    alt = (f"DePauw vs. Wabash alumni and endowment: endowment per student is {values[0][1]} at DePauw "
           f"and {values[1][1]} at Wabash on the same basis" + (", about even." if even else "."))
    return {"image": f"{SITE_URL}alumni-og-image.png?v={images.alumni_og_version(values, even)}", "alt": alt,
            "values": values, "even": even}


MANIFEST_DESCRIPTION = ("DePauw vs. Wabash, side by side: head-to-head athletics records, notable graduates and "
                        "endowments.")
NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
                10: "ten", 11: "eleven", 12: "twelve"}


def number_word(n: int) -> str:
    """A small count as a word inside a sentence ("seven sports", "the other five"); a larger one as digits."""
    return NUMBER_WORDS.get(n, f"{n:,}")


def alumni_description(data: dict) -> str:
    """The alumni page's meta description; the category count is read from the data."""
    n = len(data["categories"])
    return (f"Notable DePauw and Wabash graduates in {NUMBER_WORDS.get(n, str(n))} award and public-service "
            f"categories, plus endowment per student, with a source for every name.")


def render_manifest() -> str:
    icons = [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
             {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
             {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]
    return json.dumps({"name": "DePauw vs. Wabash", "short_name": "DePauw v Wabash",
                       "description": MANIFEST_DESCRIPTION, "start_url": BASE_PATH, "scope": BASE_PATH,
                       "display": "browser", "theme_color": THEME_LIGHT, "background_color": BACKGROUND,
                       "icons": icons}, indent=2) + "\n"


def head(title: str, description: str, *, prefix: str, canonical: str | None, noindex: bool = False,
         preview: dict | None = None, easter_eggs: bool = False, styles: tuple = ()) -> str:
    """preview is the share-card image and alt text; easter_eggs opts in to the title script (home and alumni pages)
    and its CSP rule; styles names a page's own stylesheets (same origin, so the base policy's style-src 'self'
    already allows them), loaded after the shared one."""
    policy = CSP + "; script-src 'self'" if easter_eggs else CSP
    lines = [
        '<!DOCTYPE html>',
        '<html lang="en">',
        '<head>',
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<meta http-equiv="Content-Security-Policy" content="{esc(policy)}">',
        '<meta name="referrer" content="strict-origin-when-cross-origin">',
        f'<title>{esc(title)}</title>',
        f'<meta name="description" content="{esc(description)}">',
        '<meta name="color-scheme" content="light dark">',
        f'<meta name="theme-color" content="{THEME_LIGHT}" media="(prefers-color-scheme: light)">',
        f'<meta name="theme-color" content="{THEME_DARK}" media="(prefers-color-scheme: dark)">',
    ]
    if noindex:
        lines.append('<meta name="robots" content="noindex">')
    if canonical:
        lines += [
            f'<link rel="canonical" href="{esc(canonical)}">',
            '<meta property="og:type" content="website">',
            '<meta property="og:site_name" content="DePauw vs. Wabash">',
            f'<meta property="og:title" content="{esc(title)}">',
            f'<meta property="og:description" content="{esc(description)}">',
            f'<meta property="og:url" content="{esc(canonical)}">',
        ]
    if canonical and preview:
        lines += [
            f'<meta property="og:image" content="{esc(preview["image"])}">',
            '<meta property="og:image:type" content="image/png">',
            f'<meta property="og:image:width" content="{images.OG_SIZE[0]}">',
            f'<meta property="og:image:height" content="{images.OG_SIZE[1]}">',
            f'<meta property="og:image:alt" content="{esc(preview["alt"])}">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:title" content="{esc(title)}">',
            f'<meta name="twitter:description" content="{esc(description)}">',
            f'<meta name="twitter:image" content="{esc(preview["image"])}">',
            f'<meta name="twitter:image:alt" content="{esc(preview["alt"])}">',
        ]
    elif canonical:
        lines.append('<meta name="twitter:card" content="summary">')
    lines += [
        f'<link rel="icon" href="{esc(prefix)}favicon.svg" type="image/svg+xml">',
        f'<link rel="icon" href="{esc(prefix)}favicon-32.png" type="image/png" sizes="32x32">',
        f'<link rel="apple-touch-icon" href="{esc(prefix)}apple-touch-icon.png" sizes="180x180">',
        f'<link rel="manifest" href="{esc(prefix)}site.webmanifest">',
        f'<link rel="preload" href="{esc(prefix)}{WEB_FONT}" as="font" type="font/woff2" crossorigin>',
        f'<link rel="stylesheet" href="{esc(prefix)}styles.css">',
        *[f'<link rel="stylesheet" href="{esc(prefix + name)}">' for name in styles],
        *([f'<script src="{esc(prefix)}easter-eggs.js" defer></script>'] if easter_eggs else []),
        '</head>',
    ]
    return "\n".join(lines)


def title_entrance_html() -> str:
    """The title block of the home and alumni pages. The h1 is plain text, so a screen reader announces the title as
    a heading; the tiger-entrance button sits after it, hidden until the script (static/easter-eggs.js) runs, and
    covers the title as a transparent tap target. Without the script only the plain title shows, and the empty
    status line takes no room. The hint carries `hidden`: it is read only as the button's description
    (aria-describedby still reads a hidden element), never as loose text in the header."""
    return "\n".join([
        '<div class="entrance-wrap"><h1>DePauw vs. Wabash</h1>'
        '<button id="tiger-entrance" class="entrance-button" type="button" hidden aria-label="Tiger entrance" '
        'aria-describedby="entrance-hint"></button></div>',
        '<span id="entrance-hint" class="sr-only" hidden>Activate five times, with no speed requirement, to unlock a message.</span>',
        '<p id="entrance-status" class="entrance-status" role="status" aria-live="polite"></p>',
    ])


def tiger_note_html(facts_data: dict, today: dt.date) -> str:
    """The home page's tiger easter egg. Every fact is in the page, each hidden except one; static/easter-eggs.js shows
    a different random one each time the disclosure opens. The one visible without JavaScript is picked from the
    Eastern date (funfacts.fallback_index), never at random, so a build is predictable."""
    facts = facts_data["facts"]
    shown = funfacts.fallback_index(len(facts), today)
    items = []
    for i, fact in enumerate(facts):
        # the source line reads like every other one on the site: "Sources:" and each source's own label as its
        # link, a dot between them (so a link's name is the text a visitor sees, WCAG 2.5.3 Label in Name)
        links = SOURCE_SEPARATOR.join(
            f'<a href="{esc(src["url"])}">{esc(src["label"])}</a>' for src in fact["sources"])
        items.append(f'<li class="tiger-fact"{"" if i == shown else " hidden"}>'
                     f'<span class="tiger-fact-school">{esc(funfacts.SCHOOL_LABELS[fact["school"]])}</span> '
                     f'{esc(fact["text"])} <span class="tiger-fact-source">{SOURCES_LABEL} {links}</span></li>')
    return ('<details class="tiger-note"><summary><img src="easter-tiger.svg" width="80" height="80" alt="">'
            '<span>A tiger with something to say</span></summary>'
            f'<ul class="tiger-facts">{"".join(items)}</ul></details>')


# How a source line reads outside the how-it-works pages, which keep their own form: "Sources: A · B" ("Sources:" even for one, a dot between them, no
# closing period), on the cards, the game rows' ruling notes, the tiger, the Bell pages and the heist history.
SOURCES_LABEL = "Sources:"
SOURCE_SEPARATOR = " · "


def heading(level: int, anchor: str, text: str) -> str:
    """A heading whose text is the permalink to its own section, so a visitor can copy a direct link
    without devtools. The link carries the heading's id, so the section is announced as just 'Football'."""
    return f'<h{level}><a class="permalink" id="{esc(anchor)}-h" href="#{esc(anchor)}">{esc(text)}</a></h{level}>'


UNITS = {"points": ("point", "points"), "runs": ("run", "runs"), "goals": ("goal", "goals"),
         "individual matches": ("match", "matches")}


def unit(n, label: str) -> str:
    one, many = UNITS.get(label, (label, label))
    return f"{fmt_num(n)} {one if n == 1 else many}"


def year_span(first: str, last: str) -> str:
    return first if first == last else f"{first}–{last}"


def game_line(g: dict) -> str:
    return f"{score_text(g)} · {date_text(g)}"


def times_text(n: int) -> str:
    return "twice" if n == 2 else f"{n} times"


def repeat_text(found: list) -> str:
    """" (34 times, most recently Apr 14, 2022)" for a record several games share, else nothing. The date is
    the newest game that has one; games with no recorded date never count as the most recent."""
    if len(found) < 2:
        return ""
    return f" ({times_text(len(found))}, most recently {date_text(facts.most_recent(found))})"


def fun_facts(key: str, s: dict) -> list:
    """[(label, text)] worked out from the game list. A fact that makes no sense for the sport is left out."""
    games, label = s["games"], s.get("total_label") or "points"
    out = []
    for who, result in (("DePauw", "W"), ("Wabash", "L")):
        g = facts.biggest_win(games, result)
        if g:
            found = facts.biggest_wins(games, result)
            lead = score_text(g) if len(found) > 1 else game_line(g)
            out.append((f"Biggest {who} win", f"{lead} · by {unit(facts.margin(g), label)}{repeat_text(found)}"))
    for who, result in (("DePauw", "W"), ("Wabash", "L")):
        run = facts.longest_streak(games, result)
        if run:
            span = year_span(run["first"], run["last"])
            text = (f"{run['games']} straight ({times_text(run['times'])}, most recently {span})"
                    if run["times"] > 1 else f"{run['games']} straight · {span}")
            out.append((f"Longest {who} win streak", text))
    close = facts.one_score_games(key, games)
    if close:
        limit = facts.ONE_SCORE[key]
        margin = unit(limit, label) + (" or fewer" if limit > 1 else "")
        one, many = game_words(s)
        scored_in = UNITS.get(label, (label, label))[0]      # what the sport scores in: a run, a goal, a match
        recent = f"most recent: {game_line(facts.most_recent(close))}"
        if key in facts.MARGIN_IN_LABEL:        # "Close games (8 points or fewer): 59 · most recent: ..."
            out.append((f"{facts.CLOSE_WORD[key]} {many} ({margin})", f"{len(close):,} · {recent}"))
        elif limit == 1 and key not in facts.CLOSE_WORD:
            # a sport decided by single runs, goals or matches names its own unit, and the label then says the
            # margin: "One-run games: 87 · most recent: ...". Tennis is scored in matches and plays matches, so
            # its label is "Decided by 1 match", never "One-match matches".
            name = f"Decided by {margin}" if scored_in == one else f"One-{scored_in} {many}"
            out.append((name, f"{len(close):,} · {recent}"))
        else:
            out.append((f"{facts.CLOSE_WORD.get(key, 'One-score')} {many}",
                        f"{len(close):,} decided by {margin} · {recent}"))
    # nine matches are always played, so a tennis total never varies
    tops = facts.highest_scoring_games(games) if label != "individual matches" else []
    if tops:
        top = facts.most_recent(tops)
        lead = score_text(top) if len(tops) > 1 else game_line(top)
        out.append((f"Highest-scoring {game_words(s)[0]}",
                    f"{lead} · {unit(top['depauw'] + top['wabash'], label)} combined{repeat_text(tops)}"))
    for title, found in (("Overtime games", facts.overtime_games(games)),
                         ("Extra-inning games", facts.extra_inning_games(games))):
        if found:
            last = facts.most_recent(found)
            out.append((title, f"{len(found):,} · most recent: {game_line(last)} ({fmt_note(last.get('note'))})"))
    return out


def bell_heist_fact(prefix: str = "") -> str:
    """The football card's last "Records and streaks" bullet: a short blurb and the link to the heist history page.
    `prefix` is the way from the card's page back to the site root ("" on the home page)."""
    return ('<li><span class="fun-label">Bell heists:</span> Students from both schools have tried to steal the '
            f'Bell for decades. <a href="{esc(prefix + HEIST_PATH)}">{esc(HEIST_LINK)}</a></li>')


# The heading over each card's computed facts (biggest wins, streaks, close games). "Fun facts" is the tiger's
# name (data/fun-facts.json), and these are the series' records.
FACTS_HEADING = "Records and streaks"


def fun_facts_html(items: list, extra_items: tuple = ()) -> str:
    """A card's "Records and streaks" list. extra_items are finished <li> lines (already escaped) that go after the
    computed facts."""
    if not items and not extra_items:
        return ""
    lis = "\n".join([f'<li><span class="fun-label">{esc(k)}:</span> {esc(v)}</li>' for k, v in items]
                    + list(extra_items))
    return f'<div class="fun-facts">\n<h3>{esc(FACTS_HEADING)}</h3>\n<ul>\n{lis}\n</ul>\n</div>'


def series_html(rows: list) -> str:
    if not rows:
        return ""
    lis = "\n".join(f'<li><strong>{esc(season)}:</strong> {esc(text)}</li>' for season, text in rows)
    return f'<h3 class="series-h">Season by season</h3>\n<ul class="series">\n{lis}\n</ul>\n'


# A note on one game, shown beside it in the list. Keyed by sport and date; it only appears while
# both schools still list the game the same way, so it never outlives the facts it states.
FOOTNOTES = {("mens-basketball", "1954-12-04"): "Listed as a tie by both schools."}


# How a school's page lists a place, in a row note about a found ruling (from DePauw's side, like the rows).
LISTED_PLACE = {"home": "a home game", "away": "an away game", "neutral": "a neutral-site game"}


def source_words(sources: list) -> str:
    """' Sources: A' or ' Sources: A · B' for a ruling's sources, by their labels (the links are on the
    how-it-works page, which lists every sourced ruling), worded like the source lines on the cards
    (SOURCES_LABEL, SOURCE_SEPARATOR). Nothing when there is no source."""
    if not sources:
        return ""
    return f" {SOURCES_LABEL} {SOURCE_SEPARATOR.join(s['label'] for s in sources)}"


def versus_score(depauw, wabash) -> str:
    """A score in a note, DePauw's number first with an en dash, as every score in prose is written: "28–0"."""
    return f"{fmt_num(depauw)}{facts.RECORD_DASH}{fmt_num(wabash)}"


def ruled_flags(g: dict) -> list:
    """A row note for each thing a ruling in data/overrides.json set on this game (its "ruled" list): a date
    or a place found in another source, a score, or a note. Each says what the school's page lists instead,
    so a ruling never silently replaces a school's record."""
    out = []
    for r in g.get("ruled", []):
        if r["kind"] == "note":
            out.append(r["note"] + source_words(r["sources"]))
        elif r["kind"] == "score":
            listed = r["listed"]
            out.append(f"Score from a ruling; {r['school']}’s page lists "
                       f"{versus_score(listed['depauw'], listed['wabash'])} (DePauw–Wabash)." + source_words(r["sources"]))
        elif r["kind"] == "found":
            listed, has = r["listed"], []
            if "date" in r["what"]:
                has.append("no date")           # a found date is only ever for a row whose page lists no usable date
            if "place" in r["what"]:
                place = LISTED_PLACE.get(listed["location"]) if listed.get("site") or listed["location"] != "neutral" else None
                has.append((place + (f" at {places.ap_place(listed['site'])}" if listed.get("site") else ""))
                           if place else "no place")
            what = " and ".join(r["what"]).capitalize()
            lists = "neither" if has == ["no date", "no place"] else " and ".join(has)
            out.append(f"{what} from a ruling; {r['school']}’s page lists {lists}." + source_words(r["sources"]))
    return out


def game_flags(key: str, g: dict, merged: bool) -> list:
    """Short notes for one row: whose record it comes from, a disputed score, a date mismatch, a ruling."""
    flags = []
    if merged and g.get("source") == "wabash":
        flags.append("Wabash record only")
    elif merged and g.get("source") == "depauw":
        flags.append("DePauw record only")
    if g.get("date_differs") and g.get("wabash_date"):
        flags.append(f"Wabash’s record lists this game on {fmt_date(g['wabash_date'])}")
    if g.get("date_differs") and g.get("depauw_date"):
        flags.append(f"DePauw’s record lists this game on {fmt_date(g['depauw_date'])}")
    if g.get("place_differs") and g.get("wabash_place"):
        theirs = g["wabash_place"]
        if places.ap_place(theirs.get("site")) == places.ap_place(g.get("site")):
            theirs = {**theirs, "site": None}       # the same town on both rows: only home or away differs
        flags.append(f"Wabash’s record lists this game {place_words(theirs)}")
    v = g.get("wabash_version")
    if g.get("disputed") and v:
        flags.append(f"{record_version('DePauw', g)} · {record_version('Wabash', v)}")
    if g.get("score_known") is False:
        flags.append("Score not recorded; the result counts in the record but not in the point totals.")
    if g.get("score_order_reversed"):
        names = g["score_order_reversed"]
        one = len(names) == 1
        who = join_and([f"{n}’s" for n in names])
        flags.append(f"{who} {'page lists' if one else 'pages list'} these scores the other way around. "
                     f"The win or loss is as {names[0] if one else 'they'} {'has' if one else 'have'} it.")
    if g.get("sessions"):
        days = join_and([f"{fmt_date(x['date'])} (DePauw {fmt_num(x['depauw'])}, Wabash {fmt_num(x['wabash'])})"
                         for x in g["sessions"]])
        flags.append(f"One meet over several days. Wabash’s record also lists {days} as separate meets; "
                     f"they are running scores of this meet, so they aren’t counted.")
    flags += ruled_flags(g)
    note = FOOTNOTES.get((key, g["date"]))
    if note and g["result"] == "T" and g.get("source") == "both" and not g.get("disputed"):
        flags.append(note)
    return flags


VERSION_WINNER = {"W": "DePauw won", "L": "Wabash won", "T": "a tie"}


def version_scored(x: dict) -> bool:
    """Does one school's version of a game (the game itself for DePauw's, its wabash_version for Wabash's) list a
    score? DePauw's says so with score_known; Wabash's version has null scores when its page lists none."""
    return facts.has_score(x) and x.get("depauw") is not None and x.get("wabash") is not None


def record_version(who: str, x: dict) -> str:
    """One school's version of a disputed game: its score, DePauw-Wabash, or, when that school's page lists no
    score (a dispute can then only be about the winner), its result in words."""
    if not version_scored(x):
        return f"{who}’s record: {VERSION_WINNER[x['result']]}, score not recorded"
    return f"{who}’s record (DePauw–Wabash): {versus_score(x['depauw'], x['wabash'])}"


def result_html(g: dict) -> str:
    """A game row's result, DePauw's version (the one that counts; a dispute is spelled out in the notes), with a
    no-break space between each team and its score, so a result that wraps breaks only after its comma: never a
    score alone on the second line ("Wabash 5, DePauw" / "2") and never a team's name apart from its score
    ("W DePauw" / "9, Wabash 7"). A result with no score keeps "score not recorded" together ("W DePauw won ·" /
    "score not recorded")."""
    return esc(score_text(g, keep_together=True)).replace(NBSP, "&nbsp;")


# The every-game list on a card (games_table): one disclosure per decade, a table in each. The columns are the same
# five at every width; on a phone the stylesheet lays each row out as two lines and places the cells by their
# position in the row, so the order here is also the order static/styles.css counts on.
GAME_COLUMNS = ("Date", "Site", "Result", "Notes", "Box score")
UNDATED_GROUP = "Date not recorded"      # the last group's name: games whose date neither school recorded
# Added to the hint above a list that has that group. A decade's summary counts only the games dated in it, so
# "1900s · 1 game" can sit above a last group that holds ten more games of those years; this says why. It opens
# with what the sport plays ("Games", "Matches").
UNDATED_HINT = "with no recorded date are in the last group and aren’t included in any decade’s count."
# The result letter that leads the result on a phone, from DePauw's side like "Home" and "Away"; the winner is
# always named in the words after it, so the letter is never the only cue.
RESULT_LETTERS = {"W": "win", "L": "loss", "T": "tie"}
RESULT_CLASSES = {"W": "win-depauw", "L": "win-wabash", "T": "tied"}
# The closing line under each list's oldest games. {unit} is what the sport plays ("game", or "match" for tennis and
# "meet" for swimming and diving, from game_words), so a card never calls a match or a meet a game.
HISTORY_REWARD = "You’ve reached the first {unit}. Every rivalry starts somewhere."


def game_row(key: str, g: dict, merged: bool = False) -> str:
    """One game as a table row: its date (the row's header), site, result, notes and box-score link. The result
    cell opens with the result letter in an <abbr>, which the stylesheet shows only in the phone layout."""
    box = safe_url(g.get("boxscore"))
    box_html = f'<a href="{esc(box)}">Box score</a>' if box else ""
    notes = [esc(fmt_note(g.get("note")))] if g.get("note") else []
    notes += [f'<span class="game-flag">{esc(f)}</span>' for f in game_flags(key, g, merged)]
    return ("<tr>"
            f'<th scope="row">{date_html(g)}</th>'
            f'<td>{esc(where_text(g))}</td>'
            f'<td class="{RESULT_CLASSES[g["result"]]}"><abbr>{g["result"]}</abbr> {result_html(g)}</td>'
            f'<td>{"<br>".join(notes)}</td>'
            f'<td>{box_html}</td>'
            "</tr>")


def decade_label(decade: int | None) -> str:
    """A group's name: "2020s", or UNDATED_GROUP for the games with no recorded date (decade None)."""
    return UNDATED_GROUP if decade is None else f"{decade}s"


def decade_summary(decade: int | None, games: list, words: tuple = ("game", "games")) -> str:
    """What a decade's closed disclosure shows: its name, how many games and its record, leader first with ties
    last when there are any ("2020s · 6 games · DePauw 5–1", "1950s · 10 games · Wabash 6–3–1"), all counted
    from the group's own games. The record reads like the season-by-season list's (facts.record_words)."""
    return facts.SEPARATOR.join([decade_label(decade), count_noun(len(games), words),
                                 facts.record_words(facts.tally(games))])


def games_table(key: str, games: list, words: tuple = ("game", "games"), merged: bool = False,
                name: str | None = None, opened: bool = False) -> str:
    """One card's every-game list: the games grouped by decade (facts.by_decade), newest decade first and newest
    game first inside it, each decade a native <details> holding its own table. The newest decade is open and the
    rest are closed; games with no recorded date are one last group, closed, and the hint above the list then
    says they are in no decade's count (UNDATED_HINT). Nothing here needs a script. `name` is the sport's name
    for each table's hidden caption ("men's basketball"); without it the caption falls back to the key with its
    hyphens removed. `opened` starts the outer disclosure ("All 132 games") open instead of closed; it changes
    nothing else, and the decades inside are open and closed as above either way."""
    captioned = sport_label(name) if name else key.replace("-", " ")
    groups = facts.by_decade(games)
    columns = "".join(f'<th scope="col">{c}</th>' for c in GAME_COLUMNS)
    blocks = []
    for i, (decade, group) in enumerate(groups):
        which = "with no recorded date" if decade is None else f"of the {decade_label(decade)}"
        blocks.append(
            f'<details{" open" if i == 0 and decade is not None else ""}>\n'
            f'<summary>{esc(decade_summary(decade, group, words))}</summary>\n'
            '<table>\n'
            f'<caption class="sr-only">Every {esc(captioned)} {esc(words[0])} {which}, newest first</caption>\n'
            f'<thead><tr>{columns}</tr></thead>\n'
            '<tbody>\n' + "\n".join(game_row(key, g, merged) for g in group) + '\n</tbody>\n</table>\n'
            # the closing line waits at the very bottom: under the oldest games, inside the last group
            + (f'<p class="history-reward">{HISTORY_REWARD.format(unit=esc(words[0]))}</p>\n'
               if i == len(groups) - 1 else '')
            + '</details>\n')
    letters = join_and([f"{letter} ({word})" for letter, word in RESULT_LETTERS.items()])
    undated = f" {esc(words[1].capitalize())} {UNDATED_HINT}" if groups and groups[-1][0] is None else ""
    return (
        f'<details class="games"{" open" if opened else ""}>\n<summary>All {count_noun(len(games), words)}</summary>\n'
        f'{series_html(facts.season_series(games))}'
        # the letters show only in the phone layout, and so does the part of the hint that explains them
        f'<p class="hint">Newest first, by decade. Home and away<span class="wl">, {letters}</span> are from '
        f'DePauw’s point of view.{undated}</p>\n'
        + "".join(blocks) + '</details>'
    )


def bell_held_text(b: dict) -> str:
    wins, ties = b["held_wins"], b["held_ties"]
    if not ties:
        return f"{wins} straight wins" if wins > 1 else "1 win"
    return f'{plural(b["held_games"], "game")}: {plural(wins, "win")} and {plural(ties, "tie")}'


def bell_run_text(b: dict) -> str:
    """"5 straight wins, since 2022": the holder's run and the season it began, under "DePauw holds the Bell"."""
    return f'{bell_held_text(b)}, since {b["since"]}'


def bell_since_text(b: dict) -> str:
    """The Bell-era record as the home page's Bell strip says it: "Since 1932: 44 wins each, 6 ties." when the
    schools have won as often, "Since 1932: DePauw leads 45–44, 6 ties." when one leads (the leader's number
    first). The ties are left off when there are none."""
    depauw, wabash, ties = b["depauw"], b["wabash"], b["ties"]
    if depauw == wabash:
        text = f'{plural(depauw, "win")} each'
    else:
        text = (f'{"DePauw" if depauw > wabash else "Wabash"} leads '
                f'{max(depauw, wabash)}{facts.RECORD_DASH}{min(depauw, wabash)}')
    return f"Since {facts.BELL_START}: {text}" + (f', {plural(ties, "tie")}' if ties else "") + "."


def bell_record_text(b: dict) -> str:
    """"DePauw 44 · Wabash 44 · 6 ties", each school's count in its own color (the names are in the text)."""
    return (f'<span class="t-d">DePauw {b["depauw"]}</span> · <span class="t-w">Wabash {b["wabash"]}</span>'
            + (f' · {esc(plural(b["ties"], "tie"))}' if b["ties"] else ""))


def bell_block(games: list, prefix: str = "") -> str:
    """The Monon Bell section of the football card: holder, Bell-era record and short history. The last and
    next games are the football card's own "Most recent" and "Next meeting" stats. `prefix` is the way from the
    card's page back to the site root ("" on the home page), for the Bell icon and its link."""
    b = facts.bell(games)
    if b is None:
        return ""
    rows = []
    if b["holder"]:
        # The words of the home page's Bell strip (bell_now_html), on one line here, so as two visible sentences.
        rows.append(f'<p class="bell-holder"><strong>{esc(b["holder"])} holds the Bell.</strong>'
                    f' <span class="bell-note">{esc(bell_run_text(b))}.</span></p>')
    record = (record_bar(b["depauw"], b["ties"], b["wabash"])
              + f'<p class="bell-rec">{bell_record_text(b)}</p>')
    return "\n".join([
        '<section class="bell" id="monon-bell" aria-labelledby="monon-bell-h">',
        heading(3, "monon-bell", "The Monon Bell"),
        *rows,
        f'<dl class="facts bell-facts">\n<div><dt>Bell record since {facts.BELL_START}</dt><dd>{record}</dd></div>\n</dl>',
        f'<p class="bell-history">{esc(BELL_HISTORY)} <a href="{esc(BELL_URL)}">{esc(BELL_URL_LINK)}</a></p>',
        f'<a class="bell-heist-link" href="{esc(prefix)}bell-heist/" aria-label="A little Bell business">'
        f'<img src="{esc(prefix)}easter-bell.svg" width="28" height="28" alt=""></a>',
        '</section>',
    ])


def coverage_text(c: dict, school: str) -> str:
    """What follows "The other 173 are on Wabash’s page only" when the other school's page starts in a later
    season (merge.coverage): ", 172 of them from before 1978, where DePauw’s page starts", or ", all from before
    1996-97, ..." when every one of them is that old (", from before 1967, ..." for a single game). "" when the
    two pages start together, or when none of `school`'s one-school games is older than the other page. All of it
    comes from the merge stats: the later page's first season, and how many of `school`'s one-school games fall
    before it and since. `school` is the key ("depauw", "wabash") of the school whose page alone lists them."""
    later = c.get("later_start")
    if later not in merge.SCHOOL_NAMES or later == school:
        return ""
    only = c[f"{school}_only"]
    before = only - c.get("only_since_later_start", 0)
    if before <= 0:
        return ""
    share = "" if only == 1 else "all " if before == only else f"{before:,} of them "
    return f", {share}from before {c['first_season'][later]}, where {merge.SCHOOL_NAMES[later]}’s page starts"


def provenance_text(s: dict) -> str:
    """Where a sport's record comes from, when both schools' pages were merged: how many games both pages list,
    the games only one page lists (and how many of those are older than the other page: coverage_text), what the
    two pages differ on in the games they share, and the rows a ruling left out. Every number is a merge stat, and
    a count of zero is not printed."""
    c = s.get("sources")
    if not c:
        return ""
    words = game_words(s)
    one, many = words
    only = [(key, c[f"{key}_only"]) for key in ("wabash", "depauw") if c[f"{key}_only"]]
    differs = [plural(n, word) for n, word in ((c["disputed"], "score"), (c["date_differs"], "date"),
                                                (c.get("place_differs", 0), "place")) if n]
    if not (only or differs or c.get("session_rows") or c.get("rows_set_aside")):
        return f"Both schools list all {count_noun(c['both'], words)}, and their records agree."
    if not only:
        text = f"Both schools list all {count_noun(c['both'], words)}."
    else:
        text = f"Both schools list {c['both']:,} of these {many}."
        if len(only) == 1:
            key, n = only[0]
            text += (f" The other {one} is" if n == 1 else f" The other {n:,} are")
            text += f" on {merge.SCHOOL_NAMES[key]}’s page only{coverage_text(c, key)}."
        else:
            parts = []
            for key, n in only:                 # both schools have games the other lacks (no sport does today)
                old = coverage_text(c, key)[2:]
                parts.append(f"{n:,} on {merge.SCHOOL_NAMES[key]}’s" + (f" ({old})" if old else ""))
            text += f" The others are on one page only: {join_and(parts)}."
    if differs:
        text += f" {f'On the shared {many} they' if only else 'They'} differ on {join_and(differs)}."
    if rows := c.get("session_rows"):       # running scores a ruling set aside (see session_of in overrides.json)
        text += (f" {plural(rows, 'row')} listed as {'a separate ' + one if rows == 1 else 'separate ' + many} "
                 f"{'is a running score' if rows == 1 else 'are running scores'} of a multi-day {one} that is "
                 f"already counted, so {'it isn’t' if rows == 1 else 'they aren’t'} counted again.")
    if rows := c.get("rows_set_aside"):     # rows a set_aside ruling took out (overrides.json)
        text += (f" A ruling sets {plural(rows, 'row')} aside (not a {one} between the two teams, or a "
                 f"repeat), so {'it isn’t' if rows == 1 else 'they aren’t'} counted; “How the numbers work” lists "
                 f"{'it' if rows == 1 else 'them'}.")
    return text


def page_links(s: dict, up: dict | None) -> list:
    """[(label, url)] for both schools' history and schedule pages that this sport has."""
    up = up or {}
    pairs = [("DePauw history", s.get("source_url")), ("Wabash history", s.get("wabash_source_url")),
             ("DePauw schedule", up.get("schedule_url")), ("Wabash schedule", up.get("wabash_schedule_url"))]
    return [(label, u) for label, raw in pairs if raw and (u := safe_url(raw))]


def card(key: str, s: dict, ahead: list, pending: list, up: dict | None, today: dt.date, *,
         prefix: str = "", opened: bool = False) -> str:
    """One sport's card. `prefix` is the way from the card's page back to the site root ("" on the home page,
    "../" one folder down): it goes in front of the card's links and images within the site (the Bell icon and
    its link, the heist history) and of nothing else, so a link to a place on the same page (#football) or to
    another site stays as it is. `opened` starts the game list's outer disclosure open (games_table)."""
    games = s["games"]               # stored oldest first; games with no usable date come first in their season
    rec = s["record"]
    code = s.get("current_streak")
    if not (isinstance(code, str) and STREAK_RE.match(code)):
        code = derive_streak(games)
    last = facts.most_recent(games)
    words = game_words(s)
    since = facts.game_year(games[0])
    series_rows = [
        ("Current streak", esc(streak_text(code, words[1] if s.get("unit") else ""))),
        ("Records since", esc(since)),
        (f"{words[1].capitalize()} played", esc(f"{len(games):,}")),
        (f"Total {s.get('total_label') or 'points'}",
         f'DePauw {fmt_num(s["points"]["depauw"])}, Wabash {fmt_num(s["points"]["wabash"])}'),
    ]
    latest_rows = [("Most recent", f'{date_html(last)} · {esc(score_text(last))}')]
    if ahead:
        latest_rows.append(("Next meeting", meeting_html(meetings.next_group(ahead), today)))
    if pending:
        day = fmt_when(pending[0], today).split(" · ")[0]
        latest_rows.append(("Result pending", esc(day) + " · not on the history page yet"))
    def dl(rows):
        return '<dl class="facts">\n' + "\n".join(f'<div><dt>{esc(k)}</dt><dd>{v}</dd></div>' for k, v in rows) + '\n</dl>'
    merged = bool(s.get("sources"))
    links = [f'<a href="{esc(u)}"{link_label(label, sport_label(s["name"]))}>{esc(label)}</a>'
             for label, u in page_links(s, up)]
    links.append(report_link(s["name"]))
    provenance = provenance_text(s)
    source = (f'<p class="provenance">{esc(provenance)}</p>\n' if provenance else "") + \
             f'<p class="source">Sources: {" · ".join(links)}</p>'
    k = esc(key)
    lead = rec["depauw_wins"] - rec["wabash_wins"]
    lead_line = ("The series is tied." if not lead else
                 f'{"DePauw" if lead > 0 else "Wabash"} leads by {abs(lead):,}.')
    unit_many = UNITS.get(s.get("total_label") or "points", ("", s.get("total_label") or "points"))[1]
    return (
        f'<article class="sport" id="{k}" aria-labelledby="{k}-h">\n'
        f'{heading(2, key, s["name"])}\n'
        f'{board_html(rec["depauw_wins"], rec["wabash_wins"], rec["ties"], "board-sport")}\n'
        f'<p class="lead-line">{esc(lead_line)}</p>\n'
        '<div class="groups">\n'
        f'<div><h3 id="{k}-latest-h" class="eyebrow">Latest and next</h3>\n{dl(latest_rows)}</div>\n'
        f'<div><h3 id="{k}-series-h" class="eyebrow">The series</h3>\n{dl(series_rows)}</div>\n'
        '</div>\n'
        f'{bell_block(games, prefix) if key == "football" else ""}\n'
        f'{chart.series_chart(key, s["name"], games, unit_many, words)}\n'
        f'{fun_facts_html(fun_facts(key, s), (bell_heist_fact(prefix),) if key == "football" and facts.bell(games) else ())}\n'
        f'{source}\n'
        f'{games_table(key, games, words, merged, s["name"], opened)}\n</article>'
    )


def updated_line(updated: str, checked: str | None, now: dt.datetime) -> str:
    def stamp(iso):
        return f'<time datetime="{esc(iso)}">{esc(fmt_stamp(iso, now))}</time>'
    parts = [f"Data last changed {stamp(updated)}"]
    if checked:
        parts.append(f"Last checked {stamp(checked)}")
    return f'<p>{" · ".join(parts)} (Eastern time).</p>'


def next_meeting_section(per_sport: dict, pending: dict, sports: dict, today: dt.date) -> str:
    """The soonest meeting across all sports, near the top. Empty string (no box at all) when there is none."""
    best = meetings.next_overall(per_sport)
    lines = []
    if best:
        key, g = best
        rest = per_sport[key][per_sport[key].index(g):]      # starts at the game picked, past any postponed one
        lines.append(f'<p class="next-line"><strong>{esc(sports[key]["name"])}</strong>, '
                     f'{meeting_html(meetings.next_group(rest), today)}</p>')
    for key, games in pending.items():
        if games:
            lines.append(f'<p class="next-pending">{esc(sports[key]["name"])}: result pending</p>')
    if not lines:
        return ""
    played = sports["football"]["games"] if "football" in sports else []
    others = [*played, *pending.get("football", []),
              *(g for g in per_sport.get("football", []) if g.get("status") != "postponed")]
    countdown = bell_week_countdown(best, today, others)
    if countdown:
        lines.insert(0, countdown)
    cls = "next-meeting next-meeting-bell" if countdown else "next-meeting"
    return "\n".join([f'<section class="{cls}" id="next-meeting" aria-labelledby="next-meeting-h">',
                      heading(2, "next-meeting", "Next meeting"), *lines, '</section>'])


def bell_week_days(best: tuple | None, today: dt.date, football: list = ()) -> int | None:
    """Days from `today` (the Eastern date) to the next meeting when that meeting is the Monon Bell game and is at
    most BELL_WEEK_DAYS away, else None. `football` holds the football games played, waiting for a result or ahead:
    a second game in a season is not the Bell game (facts.is_bell_game). Postponed games never get here
    (next_overall skips them)."""
    if not best or best[0] != "football" or not facts.is_bell_game(best[1], football):
        return None
    days = (dt.date.fromisoformat(best[1]["date"]) - today).days
    return days if 0 <= days <= BELL_WEEK_DAYS else None


def bell_week_countdown(best: tuple | None, today: dt.date, football: list = ()) -> str:
    """The Bell-week line: "N days to the Bell game", or "Today" on game day. The dated meeting line always
    follows it, because the page can be up to one run old."""
    days = bell_week_days(best, today, football)
    if days is None:
        return ""
    if days == 0:
        return '<p class="countdown"><span class="cd-num">Today</span> <span class="cd-unit">is the Bell game</span></p>'
    return (f'<p class="countdown"><span class="cd-num">{days}</span> '
            f'<span class="cd-unit">{"day" if days == 1 else "days"} to the Bell game</span></p>')


record_widths = bars.record_widths
record_bar = bars.record_bar


def board_html(depauw: int, wabash: int, ties: int, css_class: str = "") -> str:
    """The scoreboard: wins, ties, wins on a dark board with the record bar as its bottom strip. A card uses the
    same board, one size down (css_class board-sport)."""
    def side(cls, name, n, label):
        return (f'<div class="board-side {cls}"><span class="board-name">{esc(name)}</span>'
                f'<span class="board-num">{n:,}</span><span class="board-label">{esc(label)}</span></div>')
    parts = [side("board-d", "DePauw", depauw, "wins" if depauw != 1 else "win")]
    if ties:
        parts.append(side("board-t", "Ties", ties, "tie" if ties == 1 else "ties"))
    parts.append(side("board-w", "Wabash", wabash, "wins" if wabash != 1 else "win"))
    return (f'<div class="board{" " + css_class if css_class else ""}">'
            f'<div class="board-score{" has-ties" if ties else ""}">{"".join(parts)}</div>'
            f'{record_bar(depauw, ties, wabash, "rbar-board")}</div>')


def bell_now_html(b: dict) -> str:
    """"DePauw holds the Bell" with "5 straight wins, since 2022" under it: the holder line of the home page's
    Bell strip and of the year-by-year page, from one place so the two always read the same. On screen it is a
    headline with a smaller line under it and no full stop; each line ends with one in visually hidden text, so a
    screen reader says two sentences ("DePauw holds the Bell. 5 straight wins, since 2022.")."""
    stop = '<span class="sr-only">.</span>'
    return (f'<p class="bell-now"><strong>{esc(b["holder"])} holds the Bell{stop}</strong> '
            f'<span class="bell-since">{esc(bell_run_text(b))}{stop}</span></p>')


def bell_strip(games: list) -> str:
    """The Monon Bell holder near the top of the home page. The full block stays on the football card
    (it keeps the id monon-bell, which this strip links to); the year-by-year page is linked beside it."""
    b = facts.bell(games)
    if b is None or not b["holder"]:
        return ""
    return "\n".join([
        '<section class="bell-strip" id="bell-strip" aria-label="Current Monon Bell holder">',
        '<h2 id="bell-strip-h">The Monon Bell</h2>',
        bell_now_html(b),
        f'<p class="bell-rec">{esc(bell_since_text(b))}</p>',
        f'<p class="bell-rec"><a href="#monon-bell">{esc(BELL_STORY_LINK)}</a>'           # the links, on a line of their own
        f' · <a href="{esc(belltimeline.PATH)}">{esc(belltimeline.STRIP_LINK)}</a></p>',
        '</section>',
    ])


def lead_label(rec: dict) -> str:
    if rec["depauw_wins"] == rec["wabash_wins"]:
        return "Tied"
    return "DePauw leads" if rec["depauw_wins"] > rec["wabash_wins"] else "Wabash leads"


def jump_rows(sports: dict, *, pages: bool = False, prefix: str = "") -> list:
    """One <li> per sport: a link with the sport's name, its record, a proportional bar and who leads. Each goes
    to that sport's card on the same page (its id, #football) or, with `pages`, to the sport's own page
    (sportpage.path, after `prefix`, the way from this page back to the site root)."""
    rows = []
    for key, s in sports.items():
        r = s["record"]
        spoken = f'DePauw {r["depauw_wins"]}, Wabash {r["wabash_wins"]}' + (f', {plural(r["ties"], "tie")}' if r["ties"] else "")
        href = prefix + sportpage.path(key) if pages else f"#{key}"
        rows.append(
            f'<li><a class="jump" href="{esc(href)}"><span class="jn">{esc(s["name"])}</span>'
            f'<span class="jr" aria-hidden="true">{r["depauw_wins"]}–{r["wabash_wins"]}–{r["ties"]}</span>'
            f'<span class="sr-only">{esc(spoken)}</span>'
            f'{record_bar(r["depauw_wins"], r["ties"], r["wabash_wins"], "rbar-sm")}'
            f'<span class="jl">{esc(lead_label(r))}</span></a></li>')
    return rows


def jump_list(sports: dict) -> str:
    """"Jump to a sport": one row per sport (jump_rows). Each goes to that sport's card (its id), so every existing
    #sport link still lands where it did."""
    rows = jump_rows(sports)
    return "\n".join(['<nav class="jumps" aria-labelledby="jump-h">', '<h2 id="jump-h">Jump to a sport</h2>',
                      '<p class="jump-hint">Records show DePauw wins, Wabash wins, ties.</p>',
                      '<ul class="jump-list">', *rows, '</ul>', '</nav>'])


def sport_word(name: str) -> str:
    """"Men's Basketball" -> "basketball": the short, lower-case name used inside a sentence."""
    return re.sub(r"^Men[’']s\s+", "", name).lower()


def series_summary(sports: dict) -> str:
    """Who leads which sports, in short sentences worked out from the merged records (never hardcoded): "Wabash
    leads in football and baseball. DePauw leads the other five. The Bell era is dead even."

    A sport is led by whoever has more wins, and a sport with no games is left out. The school that leads fewer
    sports comes first, with its sports by name (when both lead as many, the school whose first sport comes first
    on the page). Tied sports come next ("Soccer is tied."). The other school then "leads the other five"; it is
    named with its sport when it leads only one, or when no sentence comes before it. A school that leads every
    sport "leads in all seven sports" ("both sports" when there are two). Sports keep the page order (sources.json). When the football card has a
    Monon Bell era (facts.bell), a last sentence says who leads it, or that it "is dead even"."""
    leads: dict = {"DePauw": [], "Wabash": []}
    tied = []
    for key, s in sports.items():
        r = s["record"]
        if r["depauw_wins"] == r["wabash_wins"]:
            if s["games"]:
                tied.append(key)
        else:
            leads["DePauw" if r["depauw_wins"] > r["wabash_wins"] else "Wabash"].append(key)

    def named(keys: list) -> str:
        return join_and([sport_word(sports[k]["name"]) for k in keys])

    def every(keys: list) -> str:
        return "both" if len(keys) == 2 else f"all {number_word(len(keys))}"

    order = list(sports)
    schools = sorted((k for k in leads if leads[k]), key=lambda k: (len(leads[k]), order.index(leads[k][0])))
    sentences = []
    if len(schools) == 1 and not tied:
        school, keys = schools[0], leads[schools[0]]
        sentences.append(f"{school} leads in {named(keys)}." if len(keys) == 1 else
                         f"{school} leads in {every(keys)} sports.")
    elif schools:
        for school in schools[:-1]:
            sentences.append(f"{school} leads in {named(leads[school])}.")
        if tied:
            sentences.append(f"{named(tied).capitalize()} {'is' if len(tied) == 1 else 'are'} tied.")
        last = schools[-1]
        if len(leads[last]) > 1:
            sentences.append(f"{last} leads the other {number_word(len(leads[last]))}.")
        else:
            sentences.append(f"{last} leads in {named(leads[last])}.")
    elif tied:
        sentences.append(f"{named(tied).capitalize()} is tied." if len(tied) == 1 else
                         f"{every(tied).capitalize()} sports are tied.")

    bell = facts.bell(sports["football"]["games"]) if "football" in sports else None
    if bell:
        sentences.append("The Bell era is dead even." if bell["depauw"] == bell["wabash"] else
                         f'{"DePauw" if bell["depauw"] > bell["wabash"] else "Wabash"} leads the Bell era.')
    return " ".join(sentences)


def game_day_text(e: dict, sports: dict, several: bool) -> str:
    """One banner line for a sport playing today. `several` is true when the banner covers more than one
    sport, which is when a final score needs the sport's name to be understood."""
    name = e["name"]
    if e["phase"] == gameday.FINAL:
        scores = " and ".join(score_text(g) for g in e["results"])
        return f"Final, {name}: {scores}" if several else f"Final: {scores}"
    if e["phase"] == gameday.UNDERWAY:
        return (f"{name} vs. Wabash is underway or just finished. "
                "The result will appear here soon after it's posted.")
    games = e["games"]
    sites = " / ".join(dict.fromkeys(meeting_site(g, mark_neutral=False) for g in games))
    if len(games) == 1:
        when = games[0].get("time") or "time TBA"
        what = ""
    else:
        when = join_and([g.get("time") or "TBA" for g in games])
        what = " (doubleheader)" if len(games) == 2 else f" ({len(games)} games)"
    return f"Game day: {name} vs. Wabash today{what}, {when} · {sites}"


def bell_holder_sentence(e: dict, sports: dict) -> str:
    """After the Bell game's final, who holds the Monon Bell now ("" for any other sport, and for a football game
    that was not for the Bell: beside its score the line would read as if it had been)."""
    if e["key"] != "football" or not facts.is_bell_game(e, sports["football"]["games"]):
        return ""
    b = facts.bell(sports["football"]["games"])
    return f"{b['holder']} holds the Monon Bell." if b and b["holder"] else ""


def game_day_html(entries: list, sports: dict) -> str:
    """The game-day banner above everything else; empty (nothing at all) when no game is being played today.
    A final score links to its sport's card."""
    if not entries:
        return ""
    several = len(entries) > 1
    lines = []
    for e in entries:
        text = esc(game_day_text(e, sports, several))
        if e["phase"] == gameday.FINAL:
            bell = bell_holder_sentence(e, sports)
            text = f'<a href="#{esc(e["key"])}">{text}</a>' + (f" · {esc(bell)}" if bell else "")
        lines.append(f'<p class="game-day-line">{text}</p>')
    return "\n".join(['<section class="game-day" id="game-day" aria-label="Game day">', *lines, '</section>'])


def game_day_label(entries: list) -> str | None:
    """The small line on the share image while the banner shows: "Final" once every game today has its
    result, "Game day" until then, nothing when there is no banner."""
    if not entries:
        return None
    return "Final" if all(e["phase"] == gameday.FINAL for e in entries) else "Game day"


def footer_source(key: str, s: dict, up: dict | None) -> str:
    links = page_links(s, up)
    if not s.get("wabash_source_url"):                  # one school's page only: the older, shorter form
        first = safe_url(s["source_url"])
        return f'<li><a href="{esc(first)}">{esc(s["name"])}</a></li>' if first else ""
    return (f'<li>{esc(s["name"])}: '
            + " · ".join(f'<a href="{esc(u)}"{link_label(label, sport_label(s["name"]))}>{esc(label)}</a>'
                         for label, u in links) + '</li>')


def athletics_footer_block(now: dt.datetime, prefix: str, data: dict, checked: str | None,
                           upcoming: dict | None) -> list:
    """The athletics part of the footer: update and check times, downloads, the error report, the sources."""
    upcoming = upcoming or {}
    sources = "\n".join(footer_source(k, s, upcoming.get(k)) for k, s in data["sports"].items())
    return [
        updated_line(data["updated_at"], checked, now),
        f'<p class="downloads">Download the data: <a href="{esc(prefix)}data/series.json">series.json</a> '
        f'(every game, as JSON) · <a href="{esc(prefix)}games.csv">games.csv</a> (one row per game, for '
        f'spreadsheets).</p>',
        f'<p class="feedback">{report_link()}. {enhancement_link(AREA_ATHLETICS)}.</p>',
        '<details class="sources-details"><summary>Data sources</summary>',
        '<p>Data from <a href="https://depauwtigers.com/">depauwtigers.com</a> and '
        '<a href="https://sports.wabash.edu/">sports.wabash.edu</a>. Source pages:</p>',
        f'<ul class="sources">\n{sources}\n</ul>',
        '</details>',
    ]


def alumni_verified_date(alumni_data: dict, endowment: dict) -> str:
    """The newest verified_at of the two curated files: the footer's date and the sitemap's lastmod."""
    return max(alumni_data["verified_at"], endowment["verified_at"])


def curated_notice(noun: str, verified: str, correction: str) -> str:
    """The first line of a hand-curated page's footer block (alumni, heist history): that the data is kept by
    hand, when it was last verified, that it may be incomplete, and the correction form."""
    return (f'<p>Updated by hand, not automatically. {esc(noun)} last verified <time datetime="{esc(verified)}">'
            f'{esc(fmt_date(verified))}</time> and may be incomplete or out of date. See something missing or '
            f'wrong? <a href="{esc(correction)}">{esc(CORRECTION_LINK)}</a>.</p>')


def alumni_footer_block(prefix: str, alumni_data: dict, endowment: dict) -> list:
    """The alumni part of the footer: the hand-curated notice (when the named graduates were last verified, with
    the correction form), downloads, the enhancement link and the sources (the two audited statements and the two
    College Navigator pages). The date is the names' own, and says so: the endowment card carries the date of its
    figures ("Endowment and enrollment figures verified ..."), so each date on the page says what it covers."""
    verified = alumni_data["verified_at"]
    fy = endowment["fiscal_year"]
    sources = "\n".join(
        f'<li>{esc(name)}: <a href="{esc(endowment["schools"][key]["source_url"])}">{esc(fy)} audited financial '
        f'statements</a> · <a href="{esc(endowment["schools"][key]["enrollment"]["source_url"])}">College '
        f'Navigator (IPEDS)</a></li>' for key, name in alumni_page.SCHOOLS.items())
    return [
        curated_notice("Named graduates", verified, alumni_page.correction_url()),
        f'<p class="downloads">Download the data: <a href="{esc(prefix)}data/alumni.json">alumni.json</a> '
        f'(named graduates and their sources) · <a href="{esc(prefix)}data/endowment.json">endowment.json</a> '
        f'(endowment, enrollment and basis).</p>',
        f'<p class="feedback">{enhancement_link(AREA_ALUMNI)}.</p>',
        '<details class="sources-details"><summary>Data sources</summary>',
        f'<p>Data from: DePauw and Wabash audited {esc(fy)} financial statements, the U.S. Department of '
        f'Education’s College Navigator (IPEDS), and the sources listed with each name. Source pages:</p>',
        f'<ul class="sources">\n{sources}\n</ul>',
        '</details>',
    ]


def heists_footer_block(prefix: str, heists_data: dict) -> list:
    """The heist page's part of the footer: the hand-curated notice (when the stories were last verified, with the
    correction form), the download and the enhancement link."""
    verified = heists_data["verified_at"]
    return [
        curated_notice("Stories", verified, heists_page.correction_url()),
        f'<p class="downloads">Download the data: <a href="{esc(prefix)}data/bell-heists.json">bell-heists.json</a> '
        f'(every story and its sources).</p>',
        f'<p class="feedback">{enhancement_link(AREA_ATHLETICS)}.</p>',
        '<p>Data from: the sources listed with each story.</p>',
    ]


def site_footer(now: dt.datetime, *, prefix: str = "", data: dict | None = None, checked: str | None = None,
                upcoming: dict | None = None, alumni: tuple | None = None, link_how: bool = True,
                heists: dict | None = None, privacy_self: bool = False, accessibility_self: bool = False) -> list:
    """The footer of every page: one function with a page-specific data block and the same structure and
    lines after it. `prefix` reaches the site root from the page ("" on the home page, "../" one folder
    down, the root path on 404.html). With `data` the block is the athletics one, with `alumni` (the alumni
    and endowment data) the alumni one, with `heists` the heist history's one; with none (404, the how-it-works
    landing, Bell-heist, privacy and accessibility pages) the block is only the enhancement line, then the shared lines.
    "How the numbers work" links to the matching page, and the men's head-to-head note shows only on the
    athletics pages (it is about athletics, so the alumni and the neutral pages leave it out). The
    how-it-works landing page passes link_how=False: a link from that page to itself would go nowhere. Every
    footer links to the privacy page and then the accessibility page, except that each of those two shows its own
    name (privacy_self=True, accessibility_self=True) as plain text marked aria-current="page"."""
    def own_or_link(label: str, path: str, own: bool) -> str:
        return f'<span aria-current="page">{label}</span>' if own else f'<a href="{esc(prefix + path)}">{label}</a>'
    block, how, men_note = [], HOW_PATH, False
    if heists:                                      # athletics-side, but its data block is the curated stories
        block, how, men_note = heists_footer_block(prefix, heists), HOW_ATHLETICS_PATH, True
    elif alumni:
        block, how = alumni_footer_block(prefix, *alumni), HOW_ALUMNI_PATH
    elif data:
        block, how, men_note = athletics_footer_block(now, prefix, data, checked, upcoming), HOW_ATHLETICS_PATH, True
    else:                                           # the neutral pages: the feedback line is their whole data block
        block = [f'<p class="feedback">{enhancement_link(AREA_SITE)}.</p>']
    return [
        '<footer class="site-footer">', '<div class="wrap">',
        *block,
        '<p class="footer-links">' + (f'<a href="{esc(prefix + how)}">How the numbers work</a> · ' if link_how else "") +
        own_or_link("Privacy", privacy.PATH, privacy_self) + ' · ' +
        own_or_link("Accessibility", accessibility.PATH, accessibility_self) + ' · ' +
        f'<a href="{esc(REPO_URL)}">{esc(REPO_LINK)}</a></p>',
        *([f'<p>{esc(MEN_ONLY)}</p>'] if men_note else []),
        f'<p>{esc(DISCLAIMER)}</p>',
        f'<p class="copyright">{esc(copyright_line(now))}</p>',
        '</div>',
        '</footer>',
    ]


def site_nav(prefix: str, current: str) -> str:
    """Two real links, with only the current top-level destination marked current."""
    athletics_current = ' aria-current="page"' if current == "athletics" else ""
    alumni_current = ' aria-current="page"' if current == "alumni" else ""
    athletics_href = prefix or "./"
    return (f'<nav class="site-nav" aria-label="Main navigation">'
            f'<a href="{esc(athletics_href)}"{athletics_current}>Athletics</a> '
            f'<a href="{esc(prefix + ALUMNI_PATH)}"{alumni_current}>Alumni</a></nav>')


SKIP_LINK = '<a class="skip-link" href="#main">Skip to content</a>'


def site_header(prefix: str, current: str, subtitle: str, *, title_html: str = "<h1>DePauw vs. Wabash</h1>") -> str:
    """The top of every page: the skip link, then the header (title, the two nav links, the subtitle). Pages with
    the title entrance (home and alumni) pass title_html from title_entrance_html()."""
    return "\n".join([
        SKIP_LINK,
        '<header class="site-header">',
        '<div class="wrap">',
        title_html,
        site_nav(prefix, current),
        f'<p class="subtitle">{esc(subtitle)}</p>',
        '</div>',
        '</header>',
    ])


def first_year(sports: dict) -> str | None:
    """The year of the oldest game in any sport ("1888"), or None when there is no game: a game's year is its
    date's, or the year its season ended when it has no date (facts.game_year)."""
    years = [int(facts.game_year(g)) for s in sports.values() for g in s["games"]]
    return str(min(years)) if years else None


def home_description(t: dict, n_sports: int, since: str | None) -> str:
    """The home page's meta description, what a search result or a link preview shows: "Every men’s game DePauw
    and Wabash have played since 1888, in seven sports. DePauw leads 538–357–20." The record is wins, losses
    and ties with the leader's wins first ("Wabash leads 540–538–20."); level on wins, "The series is tied
    538–538–20." Every number is read from the data."""
    depauw, wabash = t["depauw_wins"], t["wabash_wins"]
    record = facts.RECORD_DASH.join(f"{n:,}" for n in (max(depauw, wabash), min(depauw, wabash), t["ties"]))
    standing = (f"The series is tied {record}." if depauw == wabash else
                f'{"DePauw" if depauw > wabash else "Wabash"} leads {record}.')
    return (f"Every men’s game DePauw and Wabash have played" + (f" since {since}" if since else "") +
            f', in {number_word(n_sports)} {"sport" if n_sports == 1 else "sports"}. {standing}')


def overall_meta(t: dict, n_sports: int, since: str | None) -> str:
    """The line under the scoreboard: "915 games · 7 sports · since 1888"."""
    return " · ".join([plural(t["games_played"], "game"), plural(n_sports, "sport")]
                      + ([f"since {since}"] if since else []))


def render_index(data: dict, checked: str | None = None, now: dt.datetime | None = None,
                 upcoming: dict | None = None, fun_facts_data: dict | None = None) -> str:
    t = data["totals"]
    sports = data["sports"]
    n_sports = len(sports)
    since = first_year(sports)
    description = home_description(t, n_sports, since)
    updated = data["updated_at"]
    now = now or dt.datetime.now(dt.timezone.utc)
    today = to_eastern(now)[0].date()
    upcoming = upcoming or {}
    if fun_facts_data is None:
        fun_facts_data = funfacts.validate(funfacts.load_json(FUNFACTS_DATA))
    ahead, pending = {}, {}
    for key, s in sports.items():
        ahead[key], pending[key] = meetings.split_games(
            upcoming.get(key, {}).get("games", []), s["games"], today)

    today_games = gameday.todays_games(now, upcoming, sports)
    sports_cards = []
    paw_start = max(0, n_sports - 3)
    for i, (key, sport) in enumerate(sports.items()):
        sports_cards.append(card(key, sport, ahead[key], pending[key], upcoming.get(key), today))
        if i >= paw_start:
            side = "paw-left" if (i - paw_start) % 2 == 0 else "paw-right"
            sports_cards.append(f'<div class="paw-trail {side}" aria-hidden="true"><img src="easter-paw.svg" width="32" height="32" alt=""></div>')

    return "\n".join([
        head(TITLE, description, prefix="", canonical=SITE_URL,
             preview=preview_info(data, game_day_label(today_games)), easter_eggs=True),
        '<body>',
        site_header("", "athletics", SUBTITLE, title_html=title_entrance_html()),
        '<main class="wrap" id="main">',
        game_day_html(today_games, sports),
        '<section class="totals" aria-labelledby="overall-h">',
        '<h2 id="overall-h">All head-to-head sports</h2>',
        board_html(t["depauw_wins"], t["wabash_wins"], t["ties"]),
        f'<p class="overall-meta">{esc(overall_meta(t, n_sports, since))}</p>',
        '</section>',
        bell_strip(sports["football"]["games"]) if "football" in sports else '',
        next_meeting_section(ahead, pending, sports, today),
        f'<p class="series-summary">{esc(series_summary(sports))}</p>' if series_summary(sports) else '',
        jump_list(sports),
        f'<p class="not-included">{esc(NOT_INCLUDED)}</p>',
        *sports_cards,
        tiger_note_html(fun_facts_data, today),
        '</main>',
        *site_footer(now, data=data, checked=checked, upcoming=upcoming),
        '</body>',
        '</html>',
        '',
    ])


def athletics_preview(data: dict, now: dt.datetime, upcoming: dict) -> dict:
    """The athletics share card (totals, Bell holder, game-day label) for any athletics-side page."""
    return preview_info(data, game_day_label(gameday.todays_games(now, upcoming, data["sports"])))


def how_page(title: str, description: str, *, prefix: str, path: str, current: str, preview: dict,
             back: tuple | list, body: list, footer: list, subtitle: str = SUBTITLE) -> str:
    """The shell the three how-it-works pages share: header, nav, back link, the body, a footer."""
    return "\n".join([
        head(title, description, prefix=prefix, canonical=SITE_URL + path, preview=preview),
        '<body>',
        site_header(prefix, current, subtitle),
        '<main class="wrap" id="main">',
        '<p class="back">' + " · ".join(f'<a href="{esc(href)}">{esc(label)}</a>' for href, label in
                                        ([back] if isinstance(back, tuple) else back)) + '</p>',
        *body,
        '</main>',
        *footer,
        '</body>',
        '</html>',
        '',
    ])


def render_how_athletics(data: dict, rules: dict, kept: int, checked: str | None = None,
                         now: dt.datetime | None = None, upcoming: dict | None = None) -> str:
    """/how-it-works/athletics/: the plain-language page about the records. Two folders down, so every URL
    it uses is relative to ../../."""
    now = now or dt.datetime.now(dt.timezone.utc)
    upcoming = upcoming or {}
    sports = data["sports"]
    sources = "\n".join(footer_source(k, s, upcoming.get(k)) for k, s in sports.items())
    t = data["totals"]
    description = (f"How the DePauw vs. Wabash records are built: {plural(t['games_played'], 'game')} in "
                   f"{plural(len(sports), 'sport')} from both schools’ records, with disputes and rulings shown openly.")
    return how_page(
        howitworks.TITLE, description, prefix="../../", path=HOW_ATHLETICS_PATH, current="athletics",
        preview=athletics_preview(data, now, upcoming), back=("../../", BACK_ATHLETICS),
        body=howitworks.content(data, rules, kept, sources_html=sources, not_included=LEFT_OUT, repo_url=REPO_URL,
                                bell_rules=belltimeline.rules_lines(
                                    facts.bell_seasons(data["sports"].get("football", {}).get("games", []),
                                                       to_eastern(now)[0].year),
                                    OVERTIME_START, f"../../{belltimeline.PATH}")),
        footer=site_footer(now, prefix="../../", data=data, checked=checked, upcoming=upcoming))


def render_how_alumni(alumni_data: dict, endowment: dict, now: dt.datetime | None = None) -> str:
    """/how-it-works/alumni/: who counts, how names were sourced, how the endowment per student is made."""
    now = now or dt.datetime.now(dt.timezone.utc)
    description = ("Who counts as a notable DePauw or Wabash graduate, how names were sourced and checked, and "
                   "how endowment per student is worked out on one common basis.")
    return how_page(
        howitworks.ALUMNI_TITLE, description, prefix="../../", path=HOW_ALUMNI_PATH, current="alumni",
        preview=alumni_preview_info(endowment), back=("../../alumni/", BACK_ALUMNI),
        body=howitworks.alumni_content(alumni_data, endowment, repo_url=REPO_URL),
        footer=site_footer(now, prefix="../../", alumni=(alumni_data, endowment)), subtitle=alumni_page.SUBTITLE)


def render_how_landing(data: dict, now: dt.datetime | None = None, upcoming: dict | None = None) -> str:
    """/how-it-works/: the address that was already shared, now a short page that points to the two."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return how_page(
        howitworks.LANDING_TITLE, howitworks.LANDING_DESCRIPTION, prefix="../", path=HOW_PATH, current="",
        preview=athletics_preview(data, now, upcoming or {}),
        back=[("../", BACK_ATHLETICS), ("../alumni/", BACK_ALUMNI)],
        body=howitworks.landing_content(), footer=site_footer(now, prefix="../", link_how=False), subtitle=NEUTRAL_SUBTITLE)


def render_404(now: dt.datetime | None = None) -> str:
    # GitHub Pages serves this file for any missing path, including nested ones, so relative
    # URLs would break. It is the one page that uses root-relative URLs, built from BASE_PATH.
    return "\n".join([
        head("Page Not Found" + TITLE_SUFFIX, "That page does not exist.",
             prefix=BASE_PATH, canonical=None, noindex=True),
        '<body>',
        site_header(BASE_PATH, "", NEUTRAL_SUBTITLE),
        '<main class="wrap" id="main">',
        '<h2>Page not found</h2>',
        f'<p class="back"><a href="{esc(BASE_PATH)}">{esc(BACK_ATHLETICS)}</a> · '
        f'<a href="{esc(BASE_PATH + ALUMNI_PATH)}">{esc(BACK_ALUMNI)}</a></p>',
        '</main>',
        *site_footer(now or dt.datetime.now(dt.timezone.utc), prefix=BASE_PATH),
        '</body>',
        '</html>',
        '',
    ])


def render_heist_details(data: dict, heists_data: dict, now: dt.datetime | None = None,
                         upcoming: dict | None = None) -> str:
    """/heist-details/: the curated, sourced history of attempts on the Monon Bell. One folder down."""
    now = now or dt.datetime.now(dt.timezone.utc)
    football = data["sports"].get("football", {}).get("games", [])
    counts = heists_page.tally(heists_data)
    description = f"{heists_page.tally_text(counts)}. A sourced timeline of the attempts on the Monon Bell."
    back = f'<p class="back"><a href="../">{esc(BACK_ATHLETICS)}</a></p>'
    timeline = f'<a href="../{esc(belltimeline.PATH)}">{esc(belltimeline.HOME_LINK)}</a>'
    main = heists_page.render_main(heists_data, football, back_html=back, game_href="../#football",
                                   timeline_html=timeline)
    return "\n".join([
        head(heists_page.PAGE_TITLE + TITLE_SUFFIX, description, prefix="../",
             canonical=SITE_URL + HEIST_PATH, preview=athletics_preview(data, now, upcoming or {})),
        '<body>',
        site_header("../", "athletics", SUBTITLE),
        '<main class="wrap prose heist-page" id="main">',
        *main,
        '</main>',
        *site_footer(now, prefix="../", heists=heists_data),
        '</body>',
        '</html>',
        '',
    ])


def render_monon_bell(data: dict, heists_data: dict | None = None, checked: str | None = None,
                      now: dt.datetime | None = None, upcoming: dict | None = None) -> str:
    """/monon-bell/: who held the Monon Bell after every season since it became the trophy, as a decade-by-year
    grid with a summary above it (belltimeline.py). One folder down, athletics side (the nav marks Athletics, the
    footer is the athletics one), base CSP and no script; it alone loads bell.css. The seasons come from
    facts.bell_seasons, the list the home page's Bell strip and block read through facts.bell, and the holder line
    and the record are the home page's own (bell_now_html, bell_record_text). The season of the Eastern year of the
    build reads "not yet played" until its result is in."""
    now = now or dt.datetime.now(dt.timezone.utc)
    upcoming = upcoming or {}
    football = data["sports"].get("football", {}).get("games", [])
    seasons = facts.bell_seasons(football, to_eastern(now)[0].year)
    b = facts.bell(football)
    back = f'<a href="../">{esc(BACK_ATHLETICS)}</a>'
    main = belltimeline.render_main(
        seasons, heists_data, back_html=f'<p class="back">{back}</p>', back_link=back, heist_href=f"../{HEIST_PATH}",
        holder_html=bell_now_html(b) if b and b["holder"] else "", record_html=bell_record_text(b) if b else "",
        overtime_start=OVERTIME_START)
    return "\n".join([
        head(belltimeline.PAGE_TITLE + TITLE_SUFFIX, belltimeline.description(seasons, b), prefix="../",
             canonical=SITE_URL + belltimeline.PATH, preview=athletics_preview(data, now, upcoming),
             styles=(belltimeline.STYLESHEET,)),
        '<body>',
        site_header("../", "athletics", SUBTITLE),
        '<main class="wrap bell-page" id="main">',
        *[line for line in main if line],
        '</main>',
        *site_footer(now, prefix="../", data=data, checked=checked, upcoming=upcoming),
        '</body>',
        '</html>',
        '',
    ])


def render_privacy(data: dict, now: dt.datetime | None = None, upcoming: dict | None = None) -> str:
    """/privacy/: the privacy policy. One folder down, base CSP (no script), neutral header, no nav item current."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return how_page(
        privacy.TITLE, privacy.DESCRIPTION, prefix="../", path=privacy.PATH, current="",
        preview=athletics_preview(data, now, upcoming or {}),
        back=[("../", BACK_ATHLETICS), ("../alumni/", BACK_ALUMNI)],
        body=privacy.content(repo_url=REPO_URL, correction_url=alumni_page.correction_url()),
        footer=site_footer(now, prefix="../", privacy_self=True), subtitle=NEUTRAL_SUBTITLE)


def render_accessibility(data: dict, now: dt.datetime | None = None, upcoming: dict | None = None) -> str:
    """/accessibility/: what the site aims for (WCAG 2.2 AA), what was tested and how to report a problem. Built
    like the privacy page: one folder down, base CSP (no script), neutral header, no nav item current."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return how_page(
        accessibility.TITLE, accessibility.DESCRIPTION, prefix="../", path=accessibility.PATH, current="",
        preview=athletics_preview(data, now, upcoming or {}),
        back=[("../", BACK_ATHLETICS), ("../alumni/", BACK_ALUMNI)],
        body=accessibility.content(repo_url=REPO_URL, suggestion_url=enhancement_url(AREA_SITE)),
        footer=site_footer(now, prefix="../", accessibility_self=True), subtitle=NEUTRAL_SUBTITLE)


def render_bell_heist(now: dt.datetime | None = None, heists_data: dict | None = None) -> str:
    """/bell-heist/: the fictional mission, then, in one card under a "Back to reality" label, two sections worked
    out from the real heist stories (`heists_data`): the classic tactics with how each real attempt ended, and the
    odds as of the Eastern date of the build. Both say only what happened to past attempts, never how the Bell is
    kept or guarded now. No script, base CSP."""
    now = now or dt.datetime.now(dt.timezone.utc)
    history = f"../{HEIST_PATH}"
    sections = [heists_page.reality_html(heists_data, to_eastern(now)[0].date(), history)] if heists_data else []
    return "\n".join([
        head("Mission Accomplished" + TITLE_SUFFIX, "An entirely fictional Monon Bell mission.",
             prefix="../", canonical=None, noindex=True),
        '<body>',
        site_header("../", "", NEUTRAL_SUBTITLE),
        '<main class="wrap prose bell-heist" id="main"><h2>Mission accomplished</h2>',
        '<p>You’ve successfully relocated the Monon Bell to Greencastle. Your alumni association has no knowledge of this operation.</p>',
        '<p>An entirely fictional mission.</p>',
        *[section for section in sections if section],
        '<p><a href="../#monon-bell">Check the real Bell holder</a></p>',
        f'<p><a href="{history}">{esc(HEIST_LINK)}</a></p>',
        f'<p class="back"><a href="../">{esc(BACK_ATHLETICS)}</a> · <a href="../alumni/">{esc(BACK_ALUMNI)}</a></p>',
        '</main>', *site_footer(now, prefix="../"),
        '</body>', '</html>', '',
    ])


def render_sitemap(data: dict, checked: str | None = None, alumni_verified: str | None = None,
                   heists_verified: str | None = None) -> str:
    """lastmod is the Eastern date of the newest time the page states: when the data last changed or,
    when there is one, when they were last checked."""
    newest = max(dt.datetime.fromisoformat(s) for s in (data["updated_at"], checked) if s)
    lastmod = to_eastern(newest)[0].date().isoformat()
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f'  <url><loc>{esc(SITE_URL)}</loc><lastmod>{lastmod}</lastmod></url>\n'
            f'  <url><loc>{esc(SITE_URL + HOW_PATH)}</loc><lastmod>{lastmod}</lastmod></url>\n'
            f'  <url><loc>{esc(SITE_URL + HOW_ATHLETICS_PATH)}</loc><lastmod>{lastmod}</lastmod></url>\n'
            f'  <url><loc>{esc(SITE_URL + belltimeline.PATH)}</loc><lastmod>{lastmod}</lastmod></url>\n'
            + (f'  <url><loc>{esc(SITE_URL + ALUMNI_PATH)}</loc><lastmod>{esc(alumni_verified)}</lastmod></url>\n'
               f'  <url><loc>{esc(SITE_URL + HOW_ALUMNI_PATH)}</loc><lastmod>{esc(alumni_verified)}</lastmod></url>\n'
               if alumni_verified else '') +
            (f'  <url><loc>{esc(SITE_URL + HEIST_PATH)}</loc><lastmod>{esc(heists_verified)}</lastmod></url>\n'
             if heists_verified else '') +
            f'  <url><loc>{esc(SITE_URL + privacy.PATH)}</loc><lastmod>{esc(privacy.UPDATED)}</lastmod></url>\n'
            f'  <url><loc>{esc(SITE_URL + accessibility.PATH)}</loc><lastmod>{esc(accessibility.UPDATED)}</lastmod></url>\n'
            '</urlset>\n')


CSV_COLUMNS = ["sport", "date", "season", "location", "site", "depauw_score", "wabash_score",
               "result", "note", "boxscore_url", "source", "date_recorded", "disputed", "date_differs",
               "wabash_record_date", "depauw_record_score", "wabash_record_score", "ruling_notes",
               "place_differs", "wabash_record_location", "wabash_record_site"]
RESULT_WORDS = {"W": "DePauw win", "L": "Wabash win", "T": "Tie"}


CSV_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")


def csv_text(value) -> str:
    """Text for a spreadsheet cell. A value that starts with =, +, -, @, a tab or a carriage return (or a line
    feed) would run as a formula in Excel or Sheets, so it gets a leading apostrophe."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in CSV_FORMULA_STARTS else text


def fmt_csv_num(x) -> str:
    """A score for a spreadsheet: no thousands separator, halves as 147.5, whole scores as 147."""
    return str(facts.num(x))


def render_csv(data: dict) -> str:
    """One row per game, oldest first within each sport, in the order the sports appear on the page. The location
    says what the page says: a game the page shows as 'Site not recorded' is `not recorded` here, never `neutral`
    (series.json, the merged data as it is, keeps Wabash's `neutral`)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for s in data["sports"].values():
        for g in s["games"]:
            v = g.get("wabash_version")
            writer.writerow([csv_text(s["name"]), g["date"] if date_known(g) else "", csv_text(g.get("season")),
                             csv_text(CSV_NO_SITE if no_site(g) else g["location"]), csv_text(g.get("site")),
                             fmt_csv_num(g["depauw"]) if facts.has_score(g) else "",
                             fmt_csv_num(g["wabash"]) if facts.has_score(g) else "",
                             RESULT_WORDS[g["result"]], csv_text(tidy_note(g.get("note"))),
                             safe_url(g.get("boxscore")) or "", csv_text(g.get("source", "depauw")),
                             "yes" if date_known(g) else "no", "yes" if g.get("disputed") else "no",
                             "yes" if g.get("date_differs") else "no", csv_text(g.get("wabash_date")),
                             f"{fmt_csv_num(g['depauw'])}-{fmt_csv_num(g['wabash'])}"
                             if g.get("disputed") and v and version_scored(g) else "",
                             f"{fmt_csv_num(v['depauw'])}-{fmt_csv_num(v['wabash'])}"
                             if g.get("disputed") and v and version_scored(v) else "",
                             csv_text(" ".join(ruled_flags(g))),
                             "yes" if g.get("place_differs") else "no",
                             csv_text((g.get("wabash_place") or {}).get("location")),
                             csv_text((g.get("wabash_place") or {}).get("site"))])
    return buf.getvalue()


def build(data_path: Path, out: Path, *, checked_at: str | None = None,
          now: dt.datetime | None = None, upcoming_path: Path | None = None,
          overrides_path: Path | None = None, alumni_path: Path | None = None,
          endowment_path: Path | None = None, heists_path: Path | None = None,
          fun_facts_path: Path | None = None) -> None:
    data = load(data_path)
    sportpage.check(data["sports"])     # a sport key that is a top-level name the site publishes stops the build
    fun_facts_data = funfacts.validate(funfacts.load_json(fun_facts_path or FUNFACTS_DATA))
    heists_data = heists_page.validate(heists_page.load_json(heists_path or HEISTS_DATA))
    # Validate all curated input and render every page before removing the previous output.
    alumni_data = alumni_page.validate_alumni(alumni_page.load_json(alumni_path or ALUMNI_DATA, "alumni"))
    endowment_data = alumni_page.validate_endowment(alumni_page.load_json(endowment_path or ENDOWMENT_DATA, "endowment"))
    alumni_preview = alumni_preview_info(endowment_data)
    alumni_head = head("Alumni and Endowment | DePauw vs. Wabash",
                        alumni_description(alumni_data),
                        prefix="../", canonical=SITE_URL + ALUMNI_PATH, preview=alumni_preview, easter_eggs=True)
    when = now or dt.datetime.now(dt.timezone.utc)
    alumni_html = alumni_page.render_page(
        alumni_data, endowment_data, head_html=alumni_head,
        header_html=site_header("../", "alumni", alumni_page.SUBTITLE, title_html=title_entrance_html()),
        footer_html="\n".join(site_footer(when, prefix="../", alumni=(alumni_data, endowment_data))))
    upcoming = meetings.load_upcoming(upcoming_path)
    overrides_path = overrides_path or OVERRIDES
    rules = merge.load_overrides(overrides_path, sports=merge.sport_keys())    # an unknown sport key stops the build
    kept = sum(len(r) for r in review.load_keep_previous(overrides_path).values())
    pages = {
        "index.html": render_index(data, checked_at, now, upcoming, fun_facts_data),
        HOW_PATH + "index.html": render_how_landing(data, now, upcoming),
        HOW_ATHLETICS_PATH + "index.html": render_how_athletics(data, rules, kept, checked_at, now, upcoming),
        HOW_ALUMNI_PATH + "index.html": render_how_alumni(alumni_data, endowment_data, now),
        ALUMNI_PATH + "index.html": alumni_html,
        "404.html": render_404(now),
        "bell-heist/index.html": render_bell_heist(now, heists_data),
        HEIST_PATH + "index.html": render_heist_details(data, heists_data, now, upcoming),
        belltimeline.PATH + "index.html": render_monon_bell(data, heists_data, checked_at, now, upcoming),
        privacy.PATH + "index.html": render_privacy(data, now, upcoming),
        accessibility.PATH + "index.html": render_accessibility(data, now, upcoming),
        "games.csv": render_csv(data),
        "site.webmanifest": render_manifest(),
        "sitemap.xml": render_sitemap(data, checked_at, alumni_verified_date(alumni_data, endowment_data),
                                   heists_data["verified_at"]),
        "robots.txt": f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n",
        ".nojekyll": "",
        SECURITY_TXT_PATH: render_security_txt(when),
    }
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name, text in pages.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(curly_html(text) if name.endswith(".html") else text, encoding="utf-8", newline="\n")
    for asset in ("styles.css", belltimeline.STYLESHEET, "favicon.svg", "easter-eggs.js", "easter-bell.svg", "easter-paw.svg", "easter-tiger.svg",
                  WEB_FONT, FONT_LICENSE):
        (out / asset).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STATIC / asset, out / asset)
    # Images are drawn at build time from the bundled font, so every deploy has a card that matches the data.
    info = preview_info(data, game_day_label(gameday.todays_games(when, upcoming, data["sports"])))
    (out / "og-image.png").write_bytes(images.og_image(data["totals"], info["holder"], info["label"]))
    (out / "alumni-og-image.png").write_bytes(images.alumni_og_image(alumni_preview["values"], alumni_preview["even"]))
    (out / "apple-touch-icon.png").write_bytes(images.icon_png(180))
    (out / "favicon-32.png").write_bytes(images.icon_png(32))
    (out / "icon-192.png").write_bytes(images.icon_png(192))
    (out / "icon-512.png").write_bytes(images.icon_png(512))
    (out / "icon-maskable-512.png").write_bytes(images.icon_png(512, maskable=True))
    (out / "data").mkdir()
    shutil.copyfile(data_path, out / "data" / "series.json")  # the data file as-is
    shutil.copyfile(alumni_path or ALUMNI_DATA, out / "data" / "alumni.json")
    shutil.copyfile(endowment_path or ENDOWMENT_DATA, out / "data" / "endowment.json")
    shutil.copyfile(heists_path or HEISTS_DATA, out / "data" / "bell-heists.json")


def render_security_txt(now: dt.datetime) -> str:
    """/.well-known/security.txt (RFC 9116): where to report a security problem. The contact is GitHub's private
    vulnerability reporting for the repo, never an email address; the policy is SECURITY.md."""
    expires = (now.astimezone(dt.timezone.utc).date() + dt.timedelta(days=SECURITY_TXT_DAYS)).isoformat()
    return (
        "# Security contact for depauwvswabash.com, an unofficial fan site (not affiliated with DePauw or Wabash).\n"
        f"Contact: {REPO_URL}/security/advisories/new\n"
        f"Expires: {expires}T00:00:00Z\n"
        "Preferred-Languages: en\n"
        f"Canonical: {SITE_URL}{SECURITY_TXT_PATH}\n"
        f"Policy: {REPO_URL}/blob/main/SECURITY.md\n"
    )


def parse_now(text: str | None) -> dt.datetime | None:
    """The --now value as an aware UTC time: a time with an offset is taken as given, one without as
    Eastern. None (the default) means the real clock."""
    if not text:
        return None
    t = dt.datetime.fromisoformat(text)
    return t.astimezone(dt.timezone.utc) if t.tzinfo else from_eastern(t)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--upcoming", type=Path, default=UPCOMING,
                    help="upcoming meetings from the schedule pages (optional)")
    ap.add_argument("--overrides", type=Path, default=OVERRIDES,
                    help="the rulings file, for the counts on the how-it-works page")
    ap.add_argument("--alumni", type=Path, default=ALUMNI_DATA, help="curated alumni records")
    ap.add_argument("--endowment", type=Path, default=ENDOWMENT_DATA, help="matched-year endowment records")
    ap.add_argument("--heists", type=Path, default=HEISTS_DATA, help="curated Monon Bell heist history")
    ap.add_argument("--fun-facts", type=Path, default=FUNFACTS_DATA, help="curated facts for the tiger easter egg")
    ap.add_argument("--checked-file", type=Path, default=CHECKED_AT,
                    help="file holding the time of the last successful scrape (optional)")
    ap.add_argument("--now", help="pretend it is this time, for local previews and tests only (never used by "
                                  "the workflow): an ISO time, with an offset or, without one, Eastern, "
                                  "e.g. 2026-11-14T09:00")
    args = ap.parse_args(argv)
    # series.json and upcoming.json live on the data branch (see databranch.py): say so, not "file not found".
    gone = [p.name for p in (args.data, args.upcoming) if p in (DATA, UPCOMING) and not p.is_file()]
    if gone:
        print(f"render failed: {databranch.missing_message(gone)}", file=sys.stderr)
        return 1
    try:
        build(args.data, args.out, checked_at=read_checked(args.checked_file),
              upcoming_path=args.upcoming, now=parse_now(args.now), overrides_path=args.overrides,
              alumni_path=args.alumni, endowment_path=args.endowment, heists_path=args.heists,
              fun_facts_path=args.fun_facts)
    except (merge.MergeError, DataError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(f"render failed: {exc!r}", file=sys.stderr)
        return 1
    print(f"Wrote site to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
