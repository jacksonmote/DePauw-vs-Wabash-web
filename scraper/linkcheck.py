"""
The monthly check of the site's outbound links (.github/workflows/link-check.yml).

It reads the rendered site/ folder and the hand-curated data files, checks every outbound http(s) link once, and
writes a report. It never changes the site or the data: broken links are reported through one GitHub issue
(label broken-links), never fixed here and never by failing the run.

  python scraper/linkcheck.py check [--site site] [--out link-check]   # the live check, writes the report
  python scraper/linkcheck.py issue --report link-check/link-report.json [--run-url URL]   # sync the issue (gh)

What is checked: every <a href> to http(s) on every rendered page, plus every http(s) string in the curated data
files (DATA_FILES). A URL is fetched once (without its #fragment), and the report lists every page and data entry
that uses it. Left out on purpose, and counted in the report (distinct URLs per group):
  * email addresses (mailto:), links to this site, and this repository's own links (issue forms, security
    advisories, source files);
  * every box score on the schools' athletics sites: there are hundreds, they come from the schools' own pages,
    and checking them would send far more traffic to those sites than the scraper's normal page fetches;
  * the opponent-history and schedule pages the scraper already fetches (from sources.json).

How a link is checked, politely: one request at a time, a TIMEOUT-second timeout, the scraper's own User-Agent
(naming the site, the repository and the privacy contact; politeness.USER_AGENT), and robots.txt on every host,
read with politeness.Pacer once per run, before any page on that host (one extra request per host):
  * on the schools' athletics sites (SOURCE_HOSTS), the scraper's own rules: requests at least the host's
    Crawl-delay apart (30 seconds on both sites; 30 when robots.txt sets none or cannot be read; never under 3),
    and a robots.txt that cannot be read lets the check go ahead (the scraper reads those hosts every day);
  * on every other host, at least HOST_GAP seconds between requests, or the host's Crawl-delay if that is longer
    (www.loc.gov asks for 5, and LOC_GAP keeps 5 there even when its robots.txt cannot be read), and the rule of
    RFC 9309 for a host we know nothing about: a robots.txt that answers a 4xx allows everything (a 429 excepted:
    the host asked us to slow down), and one that cannot be read (a 429, a 5xx, a timeout, a failed connection)
    lets no page on that host be requested (others_robots_reader reads those, following up to MAX_REDIRECTS
    redirects). Two failures are not "cannot be read": a host name that does not exist and a TLS (certificate)
    failure. No server answers either way, and a visitor hits the same dead end, so the link is requested as usual
    and its own failure says broken, as the statuses below say.
A page robots.txt disallows is never requested: it is not checked (robots.txt disallows), a status of its own,
and so is a link that redirects to one. Any page on a host whose robots.txt could not be read is never requested
either: it is couldn't check, with the reason, and so is a link that redirects to one. Gaps are counted from the
end of the last request to the host, robots.txt included. HEAD first; a GET only if HEAD did not answer 2xx
(405/501, an error status or no answer: many servers mishandle HEAD); one retry of that GET after RETRY_WAIT seconds for a
timeout, a connection error, a temporary DNS failure or a 5xx. Redirects are followed by hand, at most
MAX_REDIRECTS, each hop paced like any request and checked against robots.txt. A GET never reads the body, so no
link costs more than one page.

A YouTube video (a watch link, youtube_oembed) is checked differently, because its watch page answers 200 even for
a video that does not exist: one GET of YouTube's oEmbed address for that video instead (no HEAD, no retry; the
same pacing and User-Agent; robots.txt on www.youtube.com allows /oembed). 200 is OK; 400 and 404 are broken
(YouTube answered 400 for two made-up video ids on 2026-11-21); 401 and 403 (a private video, or one that may not
be embedded), 429, a 5xx and a request that gets no answer are couldn't check, never broken (see check_youtube).

A newspaper page on www.loc.gov (a /resource/ or /item/ address, loc_json) is checked through the Library's
data address for the same page instead (the address with fo=json added to its query), because the page itself
answers 403 to an automated request: one GET, no HEAD and no retry, at the host's Crawl-delay (5 seconds), which
also keeps the check under the Library's published limit for that interface (20 requests a minute), and with a
longer timeout, LOC_TIMEOUT seconds (that interface is slow at times; SILENT_LINKS still applies). Its answer
is classified like any page's, with four differences (check_loc): only a 404 or a 410 is broken there, and any
other 4xx is couldn't check (the maintainer's rule, 2026-12-08, until a page the Library has really removed shows
what that address answers); a 200 that is not JSON is couldn't check (the Library warns that it may answer with a
CAPTCHA page); a permanent redirect is other, never moved or probably broken (the report must not offer the data
address as the link's new one); and the result is listed under the page's address.

Two limits keep one bad day from costing the run its report (a request that gets no answer takes TIMEOUT seconds,
LOC_TIMEOUT on loc.gov's data address, and the report is written only after the last link). When SILENT_LINKS links in a row to one host end with no
answer (a timeout or a failed connection, the retry included), the check stops asking that host: the rest of its
links are not requested. And DEADLINE_MINUTES after the check starts it stops requesting altogether, including
a request whose turn (the host's gap) would come after that time. A link left unrequested either way is couldn't
check, never broken, and
says why; the report counts those links (not_requested), the run summary and a warning on the run say the run was
incomplete, and such a run never closes the open issue. Neither limit adds a request.

Statuses (the maintainer's rule, 2026-12-04: broken means a visitor would hit a dead end too; couldn't check
means only the check was blocked or the server was busy):
  * broken: 404, 410 and any other 4xx except 401, 403, 407 and 429; a host name that does not exist (DNS "not
    found", on both tries); a TLS (certificate) failure; and "probably broken": a 301 or 308 on the way to a
    working homepage or top-level section page from a more specific address (see general_redirect);
  * moved: a 301 or 308 on the way to any other working page at a different URL; the report gives the new one, so
    the link can be updated once the new page is checked to say the same thing;
  * couldn't check: 401, 403, 407, 429 or another bot-protection answer; any 5xx; a timeout, a failed connection or
    a temporary DNS failure (on both tries); a page on a host whose robots.txt could not be read; a redirect to a
    page whose query sends the visitor back to the address asked for (?next=, ?return_to= and the like: a bot check or
    sign-in page, see bot_check_redirect); and a link that was not requested (the two limits above). These are
    reported but never counted as broken and never open the issue;
  * not checked (robots.txt disallows): a page robots.txt disallows for our user agent, and a link that redirects
    to one; never requested, reported on a line of its own (the maintainer's rule, 2026-12-08), never counted as
    broken or couldn't check, and never opens the issue;
  * other: anything unexpected, with the status; and OK.

Links within the site are checked separately, from the built files alone (internal_problems): every link between
pages must reach a page or file that was built, and every #fragment an id on its target page. That needs no
network, so the tests run it on a full build on every pull request and before every deploy, rather than monthly.

A redirect's address is the other site's text, so the report and the issue never put it in Markdown as it is:
a web address is written as a link with spaces, angle brackets and control characters encoded, and anything that
is not an http or https address as a code span (mdtext.url); a redirect to such an address is described in our
own words.

Standard library only at import time (requests is imported only by the live check), so the issue job can run
this with the runner's own python3.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import socket
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, quote, urldefrag, urljoin, urlparse

import mdtext                      # other sites' text made safe for the report and the issue; standard library only
import politeness                  # robots.txt and the crawl delay on the schools' sites; standard library only
from politeness import USER_AGENT  # the scraper's user agent (the watcher sends it too; snapshot.py has its own)
from timeutil import to_eastern   # standard library only, like this module

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = ROOT / "data"
SOURCES = Path(__file__).resolve().parent / "sources.json"
OUT = ROOT / "link-check"   # git-ignored; the workflow writes to RUNNER_TEMP instead

# The same values as in render.py (a test keeps them equal); not imported, so the issue job needs no packages.
SITE_URL = "https://depauwvswabash.com/"
REPO_URL = "https://github.com/jacksonmote/DePauw-vs-Wabash-web"
SOURCE_HOSTS = ("depauwtigers.com", "www.depauwtigers.com", "sports.wabash.edu")

# The hand-curated files on main. The bot-managed files hold only the schools' own pages and box scores.
DATA_FILES = ("alumni.json", "endowment.json", "bell-heists.json", "fun-facts.json", "overrides.json")

HOST_GAP = 2.0          # seconds between requests to the same host, at least (the schools' sites: their Crawl-delay)
TIMEOUT = 20            # seconds, per request
MAX_REDIRECTS = 5
RETRY_WAIT = 10         # seconds before the one retry
SILENT_LINKS = 2        # links in a row to one host that end with no answer before the check stops asking that host
DEADLINE_MINUTES = 45   # the check stops requesting this long after it starts; the job's own limit leaves room (a test)
REDIRECTS = {301, 302, 303, 307, 308}
PERMANENT = {301, 308}
BROKEN_CODES = {404, 410}             # and every other 4xx that is not in BLOCKED_CODES
BLOCKED_CODES = {401, 403, 407, 429, 999}   # 999: what some sites send automated clients
# A request that got no HTTP answer, by kind (LinkError): "dns" is a name that does not exist (broken, on both
# tries), "dns-temp" a lookup that failed for now (couldn't check), and every one of them is retried once.
TRANSIENT_ERRORS = {"timeout", "connection", "dns", "dns-temp", "tls"}
NO_ANSWER = {"timeout", "connection"}   # what counts toward SILENT_LINKS (a DNS or TLS failure is quick)
# Why a link was not requested (Pacer.stopped), with the words the report uses for each.
NOT_REQUESTED = {"silent": "on a host that had stopped answering", "deadline": "after the run’s time limit"}
GENERAL_SEGMENT_MAX = 20   # characters: a lone path segment this short (/company, /about, /news) is a section page
GENERAL_DETAIL = "probably broken (redirects to a general page)"
BOT_CHECK_DETAIL = "redirects to a bot check or sign-in page (the site blocks automated checks)"
ROBOTS_DETAIL = "redirects to a page robots.txt disallows (not requested)"
ROBOTS_UNREAD_DETAIL = "redirects to a host whose robots.txt could not be read (not requested)"
# A redirect to an address that is not a web page (another scheme). The address is shown as "ended at", in a code span.
BAD_REDIRECT_DETAIL = "redirects to an address that is not a web page"
# Query keys a bot check or sign-in page uses to send the visitor on to the page they asked for (lowercase).
RETURN_KEYS = {"next", "return", "return_to", "returnto", "returnurl", "return_url", "redirect", "redirect_to",
               "redirect_uri", "continue", "destination"}
# A YouTube watch page answers 200 even for a video that does not exist, so a watch link is checked through
# YouTube's oEmbed address for the video instead (check_youtube). robots.txt on www.youtube.com allows /oembed for
# every user agent (read 2026-11-21).
YOUTUBE_HOSTS = {"www.youtube.com", "youtube.com", "m.youtube.com"}
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
OEMBED = "https://www.youtube.com/oembed?url={watch}&format=json"
OEMBED_WORDS = "from YouTube’s oEmbed address"
# A newspaper page on loc.gov answers 403 to an automated request, so it is checked through the Library's data
# address for the same page (check_loc). robots.txt on www.loc.gov allows both addresses for every user agent and
# sets Crawl-delay: 5 (read 2026-12-07); the Library's page on limits gives 20 requests a minute for the JSON
# interface, with a one-hour block above it (read 2026-12-07).
LOC_HOSTS = {"www.loc.gov", "loc.gov"}
LOC_PATHS = ("/resource/", "/item/")
LOC_GAP = 5.0   # seconds between requests to LOC_HOSTS whatever robots.txt says or fails to say (60 / 5.5 < 20)
# Seconds a request to loc.gov may take while a page is checked through its data address, where TIMEOUT applies
# everywhere else (the maintainer's rule, 2026-12-08: on the branch runs of 2026-12-07 and 2026-12-08 that address
# timed out at TIMEOUT on 4 of 36 pages, and on 2 in a row, which stopped the check asking loc.gov). SILENT_LINKS
# still stops asking a silent loc.gov after two links, so it costs at most two of these.
LOC_TIMEOUT = 60
LOC_WORDS = "from the Library’s data address"
# The only answers that make a loc.gov page broken (the maintainer's rule, 2026-12-08): any other 4xx there is
# couldn't check until a page the Library has really removed shows what its data address answers.
LOC_BROKEN_CODES = {404, 410}
# Hosts that put the cited pages behind a bot check an automated client cannot pass, each checked by hand. There a
# timeout or a failed connection means "couldn't check", not broken (a DNS or TLS failure is still broken). Add or
# remove a host only through a pull request, with what was seen and when.
BOT_CHECK_HOSTS = {
    "digital.library.unt.edu": "2026-11-02: every page redirects to /dam/?next=<the page>, a bot check; the "
                               "monthly run on GitHub Actions timed out twice, a browser passes",
}

# Skip groups, in report order, with how each is described.
SKIP_GROUPS = {
    "box-scores": ("box score on the schools’ athletics sites", "box scores on the schools’ athletics sites"),
    "scraped-pages": ("opponent-history or schedule page the scraper already fetches",
                      "opponent-history and schedule pages the scraper already fetches"),
    "repository": ("link to this repository (issue forms, security advisories, source files)",
                   "links to this repository (issue forms, security advisories, source files)"),
    "own-site": ("link to this site", "links to this site"),
    "mailto": ("email address (mailto:)", "email addresses (mailto:)"),
}
# Why robots.txt kept a link from being requested (Pacer.robots_reason), with the words the report uses for each.
# A "disallowed" link has a status of its own ("robots"); an "unreadable" one is couldn't check. A complete run can
# have both (unlike NOT_REQUESTED).
ROBOTS_REASONS = {"disallowed": "robots.txt disallows", "unreadable": "on a host whose robots.txt could not be read"}
# Status keys, in report order, with their headings.
STATUSES = {"broken": "Broken", "moved": "Moved permanently", "other": "Other",
            "blocked": "Couldn’t check", "robots": "Not checked (robots.txt disallows)", "ok": "OK"}
ISSUE_STATUSES = ("broken", "moved", "other")   # any of these keeps the issue open; "blocked" or "robots" never do

LABEL = "broken-links"
LABEL_COLOR, LABEL_DESC = "b60205", "The monthly link check found a broken, moved or unexpected link"
ISSUE_TITLE = "Broken or moved links on the site"
USES_LISTED = 10                # "used on" entries shown per link before "and N more"
ISSUE_LIMIT = 60000             # GitHub allows 65,536 characters in an issue body
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---- collecting the links ---------------------------------------------------------------------- #

class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "a" and attrs.get("href"):
            self.hrefs.append(attrs["href"].strip())


def _parse(html: str) -> _Anchors:
    parser = _Anchors()
    parser.feed(html)
    parser.close()
    return parser


def page_hrefs(html: str) -> list:
    return _parse(html).hrefs


def page_path(site_dir: Path, file: Path) -> str:
    """site/alumni/index.html -> /alumni/, site/404.html -> /404.html."""
    rel = file.relative_to(site_dir).as_posix()
    return "/" + (rel[: -len("index.html")] if rel.endswith("index.html") else rel)


def data_urls(node, where: str = "", entry: str | None = None) -> list:
    """[(url, "entry: path")] for every http(s) string in a JSON value. The entry is the nearest enclosing object's
    `id`; the path runs from there (or from the top when there is none), without a final `url` key."""
    out = []
    if isinstance(node, dict):
        if isinstance(node.get("id"), str):
            entry, where = node["id"], ""
        for key, value in node.items():
            out += data_urls(value, f"{where}.{key}" if where else str(key), entry)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            out += data_urls(value, f"{where}[{i}]", entry)
    elif isinstance(node, str) and node.lower().startswith(("http://", "https://")):
        path = where[: -len(".url")] if where.endswith(".url") else where
        out.append((node, f"{entry}: {path}" if entry and path else (entry or path)))
    return out


def scraped_pages(sources: dict) -> set:
    """The opponent-history and schedule URLs the scraper fetches, for both schools."""
    depauw, wabash = sources["base_url"].rstrip("/"), sources["wabash"]["base_url"].rstrip("/")
    urls = set()
    for sport in sources["sports"]:
        for base, key in ((depauw, "path"), (wabash, "wabash_path"),
                          (depauw, "schedule_path"), (wabash, "wabash_schedule_path")):
            if sport.get(key):
                urls.add(base + sport[key])
    return urls


def skip_group(url: str, scraped: set) -> str | None:
    """Which skip group a link belongs to, or None when it is checked."""
    if url.lower().startswith("mailto:"):
        return "mailto"
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if host in {urlparse(SITE_URL).hostname, "www." + urlparse(SITE_URL).hostname}:
        return "own-site"
    if url == REPO_URL or url.startswith(REPO_URL + "/") or url.startswith(REPO_URL + "?"):
        return "repository"
    if host in SOURCE_HOSTS and "boxscore" in parts.path.lower():
        return "box-scores"
    if url in scraped:
        return "scraped-pages"
    return None


def collect(site_dir: Path = SITE, data_dir: Path = DATA, sources_path: Path = SOURCES) -> tuple:
    """({url: [where it is used]}, {skip group: set of URLs}). URLs are without their #fragment."""
    scraped = scraped_pages(json.loads(Path(sources_path).read_text(encoding="utf-8")))
    links, skipped = {}, {group: set() for group in SKIP_GROUPS}

    def add(raw: str, where: str) -> None:
        if raw.lower().startswith("mailto:"):
            skipped["mailto"].add(raw.split("?", 1)[0])
            return
        if urlparse(raw).scheme.lower() not in ("http", "https"):
            return                                               # relative, #fragment or another scheme: not outbound
        url = urldefrag(raw)[0]
        group = skip_group(url, scraped)
        if group:
            skipped[group].add(url)
            return
        uses = links.setdefault(url, [])
        if where not in uses:
            uses.append(where)

    site_dir = Path(site_dir)
    pages = sorted(site_dir.rglob("*.html"), key=lambda f: page_path(site_dir, f))
    if not pages:
        raise FileNotFoundError(f"no HTML pages in {site_dir}; run python scraper/render.py first")
    for file in pages:
        for href in page_hrefs(file.read_text(encoding="utf-8")):
            add(href, page_path(site_dir, file))
    for name in DATA_FILES:
        file = Path(data_dir) / name
        if file.is_file():
            for url, entry in data_urls(json.loads(file.read_text(encoding="utf-8"))):
                add(url, f"data/{name}: {entry}")
    return links, skipped


# ---- links within the site (files only, no network) -------------------------------------------- #

def _target_file(site_dir: Path, path: str) -> Path | None:
    """The built file a site path is served from (/alumni/ -> alumni/index.html), or None if there is none.
    GitHub Pages also serves /alumni (no slash) from alumni/index.html."""
    rel = path.lstrip("/")
    candidates = [site_dir / rel / "index.html"] if rel.endswith("/") or not rel else         [site_dir / rel, site_dir / rel / "index.html"]
    return next((c for c in candidates if c.is_file()), None)


def internal_problems(site_dir: Path = SITE) -> list:
    """[(page, href, problem)] for every link within the site that leads nowhere: a page or file that was not
    built, or a #fragment with no matching id on its target page. Relative and root-relative links and absolute
    links to this site all count. Reads the built files only; the monthly check never needs this, the tests do."""
    site_dir = Path(site_dir)
    pages = sorted(site_dir.rglob("*.html"), key=lambda f: page_path(site_dir, f))
    parsed = {f.resolve(): _parse(f.read_text(encoding="utf-8")) for f in pages}
    own = {urlparse(SITE_URL).hostname, "www." + urlparse(SITE_URL).hostname}
    problems = []
    for file in pages:
        here = page_path(site_dir, file)
        for href in parsed[file.resolve()].hrefs:
            target = urlparse(urljoin(SITE_URL.rstrip("/") + here, href))
            if target.scheme not in ("http", "https") or (target.hostname or "").lower() not in own:
                continue                                         # outbound or mailto: the monthly check's job
            found = _target_file(site_dir, target.path)
            if found is None:
                problems.append((here, href, f"no built file for {target.path}"))
            elif target.fragment and found.suffix == ".html" and target.fragment not in parsed[found.resolve()].ids:
                problems.append((here, href, f"no id=\"{target.fragment}\" on {page_path(site_dir, found)}"))
    return problems


# ---- checking one link ------------------------------------------------------------------------- #

class LinkError(Exception):
    """A request that got no HTTP answer. kind: timeout, connection, dns or tls."""
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail or kind)
        self.kind, self.detail = kind, detail


class Response:
    def __init__(self, status: int, headers: dict | None = None):
        self.status = status
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}


class Pacer:
    """At least `gap` seconds between the end of one request to a host and the start of the next.

    robots.txt, read with politeness.Pacer, once per run and before any page on a host:
      * `robots_fetch(url) -> str` reads it on the schools' athletics sites (SOURCE_HOSTS), with the scraper's
        rules: the gap there is its Crawl-delay (politeness.DEFAULT_CRAWL_DELAY when it sets none or cannot be read,
        never under politeness.MIN_GAP_SECONDS), and one that cannot be read lets the check go ahead;
      * `others_fetch(url) -> str` reads it on every other host: the gap there is `gap` or its Crawl-delay if
        longer, and one that cannot be read lets no page on that host be requested (unreadable="refuse").
    `allowed` says no to a page robots.txt does not let the check request, and `robots_reason` says why. Without a
    reader (a test of how one link is classified) those hosts simply get `gap` and every page is allowed.

    It also knows when to stop asking (`stopped`): a host after SILENT_LINKS links in a row there ended with no
    answer (`note` keeps the count), and every host once `deadline` seconds have passed since it was made (None:
    no time limit)."""
    def __init__(self, gap: float = HOST_GAP, clock=None, sleep=None, robots_fetch=None, log=None,
                 deadline: float | None = None, others_fetch=None):
        self.gap, self.clock, self.sleep, self.last = gap, clock or time.monotonic, sleep or time.sleep, {}
        self.silent = {}                                     # host -> links in a row that ended with no answer
        self.deadline = deadline
        self.stop_at = None if deadline is None else self.clock() + deadline
        self.schools = self.others = None
        if robots_fetch is not None:
            self.schools = politeness.Pacer(fetch=robots_fetch, sleep=self.sleep, clock=self.clock, log=log)
        if others_fetch is not None:
            self.others = politeness.Pacer(fetch=others_fetch, sleep=self.sleep, clock=self.clock, log=log,
                                           default_delay=gap, min_gap=gap, unreadable="refuse")

    def _robots(self, host: str):
        """The politeness.Pacer that keeps this host's robots.txt, or None when no reader was given for it."""
        return self.schools if host in SOURCE_HOSTS else self.others

    def allowed(self, url: str) -> bool:
        """May this page be requested? What robots.txt says (reading it first if this is the run's first look at
        that host); always yes on a host with no reader."""
        rules = self._robots(politeness.host_of(url))
        return rules is None or rules.allowed(url)

    def robots_reason(self, url: str) -> str:
        """Why `allowed` said no (ROBOTS_REASONS): "unreadable" when the host's robots.txt could not be read."""
        rules = self._robots(politeness.host_of(url))
        return "unreadable" if rules is not None and politeness.host_of(url) in rules.unreadable else "disallowed"

    def robots_detail(self, url: str) -> str:
        host = politeness.host_of(url)
        if self.robots_reason(url) == "unreadable":
            return (f"robots.txt on {host} could not be read ({self._robots(host).unreadable[host]}), so no page on "
                    "it was requested")
        return f"robots.txt on {host} disallows it, so it was not requested"

    def gap_for(self, host: str) -> float:
        rules = self._robots(host)
        gap = self.gap if rules is None else rules.delays.get(host, rules.default_delay)
        return max(gap, LOC_GAP) if host in LOC_HOSTS else gap

    def wait(self, host: str) -> float:
        """Seconds until the next request to this host may start (0 when it may start now)."""
        rules = self._robots(host)
        ends = [self.last[host]] if host in self.last else []
        if rules is not None and host in rules.last:
            ends.append(rules.last[host])                    # the robots.txt request counts as a request too
        return max(0.0, max(ends) + self.gap_for(host) - self.clock()) if ends else 0.0

    def before(self, host: str) -> None:
        wait = self.wait(host)
        if wait > 0:
            self.sleep(wait)

    def after(self, host: str) -> None:
        self.last[host] = self.clock()

    def note(self, host: str, answered: bool) -> None:
        """How a link to this host ended: an answer of any kind clears the host's count, no answer adds to it."""
        self.silent[host] = 0 if answered else self.silent.get(host, 0) + 1

    def stopped(self, url: str) -> tuple | None:
        """(why, the detail for the report) when this address must not be requested any more, or None. "deadline":
        the run's time is up, or would be by the time this host's gap lets the request start. "silent":
        SILENT_LINKS links in a row to its host ended with no answer."""
        host = (urlparse(url).hostname or "").lower()
        if self.stop_at is not None and self.clock() + self.wait(host) >= self.stop_at:
            return "deadline", f"not requested: the run reached its time limit ({self.deadline / 60:g} minutes)"
        if self.silent.get(host, 0) >= SILENT_LINKS:
            return "silent", (f"not requested: {host} gave no answer to {SILENT_LINKS} links in a row, so the run "
                              "stopped asking it")
        return None


def follow(method: str, url: str, transport, pacer: Pacer, loc: bool = False) -> dict:
    """One request and its redirects. {status, headers, error, detail, final_url, hops: [(code, to)]}. With loc
    (check_loc), a request to LOC_HOSTS may take LOC_TIMEOUT seconds; every other request takes TIMEOUT."""
    hops, current = [], url
    for _ in range(MAX_REDIRECTS + 1):
        host = (urlparse(current).hostname or "").lower()
        stopped = pacer.stopped(current)
        if stopped:                                          # a silent host or the time limit; never requested
            return {"status": None, "error": stopped[0], "detail": stopped[1], "final_url": current, "hops": hops}
        if not pacer.allowed(current):                       # robots.txt says no; never requested
            return {"status": None, "error": "robots", "detail": pacer.robots_detail(current),
                    "robots": pacer.robots_reason(current), "final_url": current, "hops": hops}
        pacer.before(host)
        try:
            resp = transport(method, current, LOC_TIMEOUT if loc and host in LOC_HOSTS else TIMEOUT)
        except LinkError as exc:
            return {"status": None, "error": exc.kind, "detail": exc.detail, "final_url": current, "hops": hops}
        finally:
            pacer.after(host)
        location = resp.headers.get("location")
        if resp.status in REDIRECTS and location:
            target = urldefrag(urljoin(current, location))[0]
            hops.append((resp.status, target))
            if urlparse(target).scheme not in ("http", "https"):
                return {"status": resp.status, "error": "bad-redirect", "detail": BAD_REDIRECT_DETAIL,
                        "final_url": target, "hops": hops}
            current = target
            continue
        return {"status": resp.status, "headers": resp.headers, "error": None, "final_url": current, "hops": hops}
    return {"status": None, "error": "redirects", "detail": f"more than {MAX_REDIRECTS} redirects",
            "final_url": current, "hops": hops}


def _ok(result: dict) -> bool:
    return result["error"] is None and 200 <= result["status"] < 300


def _transient(result: dict) -> bool:
    return result["error"] in TRANSIENT_ERRORS or (result["error"] is None and result["status"] >= 500)


def _note(result: dict, pacer: Pacer) -> None:
    """Tell the pacer how a link ended, for its count of links in a row to one host with no answer. The host is
    the one asked last (a redirect's target, if the link redirected). Anything else (a DNS or TLS failure, a link
    that was not requested) leaves the count as it is."""
    host = (urlparse(result["final_url"]).hostname or "").lower()
    if result["error"] in NO_ANSWER:
        pacer.note(host, answered=False)
    elif result["error"] is None:
        pacer.note(host, answered=True)


def _bot_wall(result: dict) -> bool:
    headers = result.get("headers") or {}
    return result["status"] in BLOCKED_CODES or "cf-mitigated" in headers


_LOCALE = re.compile(r"[a-z]{2}(?:[-_][a-z]{2})?", re.I)       # /en/, /en-na/, /en_US/
_INDEX = re.compile(r"(?:index|default|home)\.[a-z]+", re.I)      # /index.html, /default.aspx
_SECTION = re.compile(r"[a-z][a-z_-]*", re.I)                     # letters, hyphens, underscores: no ids or dates


def _segments(path: str) -> list:
    """The path's segments, without a leading language prefix and a final index page (they name no content)."""
    segs = [s for s in path.split("/") if s]
    while segs and _LOCALE.fullmatch(segs[0]):
        segs.pop(0)
    if segs and _INDEX.fullmatch(segs[-1]):
        segs.pop()
    return segs


def _site(host: str | None) -> str:
    host = (host or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_general_page(url: str) -> bool:
    """A site's homepage or a top-level section page: no query, and no path or a single segment of at most
    GENERAL_SEGMENT_MAX letters, hyphens and underscores (/company), not counting a leading language prefix
    (/en-na/) or a final index page (/index.html)."""
    parts = urlparse(url)
    segs = _segments(parts.path)
    return not parts.query and (not segs or (len(segs) == 1 and len(segs[0]) <= GENERAL_SEGMENT_MAX
                                             and bool(_SECTION.fullmatch(segs[0]))))


def general_redirect(url: str, final: str) -> bool:
    """True when a link that moved now lands on a general page (is_general_page) and the old address was more
    specific: it had more path segments, or a different path that either had a query or was on another site
    (www. ignored; a subdomain's page landing on the main site's /company). A redirect like that usually means the
    cited page was removed, so the link is reported as probably broken, not moved. Anything else stays moved: a
    story's new address pattern, an added trailing slash, the same path on another domain, a query dropped from
    the same path."""
    if not is_general_page(final):
        return False
    old, new = urlparse(url), urlparse(final)
    old_segs, new_segs = _segments(old.path), _segments(new.path)
    if len(old_segs) > len(new_segs):
        return True
    path_changed = [s.lower() for s in old_segs] != [s.lower() for s in new_segs]
    return path_changed and (bool(old.query) or _site(old.hostname) != _site(new.hostname))


def bot_check_redirect(url: str, final: str) -> bool:
    """True when a redirect ended on a page whose query sends the visitor back to `url` (?next=/the/page): a bot
    check or a sign-in page, which answers 200 without being the cited page."""
    if final == url:
        return False
    for key, value in parse_qsl(urlparse(final).query, keep_blank_values=True):
        if key.lower() in RETURN_KEYS and value and urldefrag(urljoin(url, value))[0] == url:
            return True
    return False


def _bot_check_host(*urls: str) -> bool:
    return any((urlparse(u).hostname or "").lower() in BOT_CHECK_HOSTS for u in urls if u)


ERROR_WORDS = {"timeout": "timed out", "connection": "could not connect", "dns": "DNS lookup failed",
               "dns-temp": "DNS lookup failed for now", "tls": "TLS (certificate) error"}


def classify(url: str, result: dict, retried: bool) -> dict:
    """{status, code, detail, final_url} for the last result of a link (the statuses in the module docstring)."""
    code, final, error = result["status"], result["final_url"], result["error"]
    again = " (also on the retry)" if retried else ""
    out = {"code": code, "final_url": final if final != url else None}
    if error in NOT_REQUESTED:
        return {**out, "status": "blocked", "detail": result["detail"], "not_requested": error}
    if error in ("timeout", "connection") and _bot_check_host(url, final):
        return {**out, "status": "blocked",
                "detail": ERROR_WORDS[error] + again + "; the site puts its pages behind a bot check"}
    if error == "tls" or (error == "dns" and retried):                # a visitor's browser fails the same way
        return {**out, "status": "broken", "detail": ERROR_WORDS[error] + again}
    if error in TRANSIENT_ERRORS:                                     # no answer, or not a certain one
        return {**out, "status": "blocked", "detail": ERROR_WORDS[error] + again}
    if error == "robots":
        return robots_result(out, result["robots"])
    if error:
        return {**out, "status": "other", "detail": result["detail"]}
    if 200 <= code < 300:
        if bot_check_redirect(url, final):
            return {**out, "status": "blocked", "detail": BOT_CHECK_DETAIL}
        permanent = [hop for hop, _ in result["hops"] if hop in PERMANENT]
        if final != url and permanent and general_redirect(url, final):
            return {**out, "status": "broken", "detail": GENERAL_DETAIL}
        if final != url and permanent:
            return {**out, "status": "moved", "detail": f"{permanent[0]} to a new address"}
        return {**out, "status": "ok", "detail": f"{code}" + (" after a temporary redirect" if final != url else "")}
    if code in BROKEN_CODES:
        return {**out, "status": "broken", "detail": f"{code}"}
    if _bot_wall(result):
        return {**out, "status": "blocked", "detail": f"{code} (the site blocks automated checks)"}
    if 400 <= code < 500:
        return {**out, "status": "broken", "detail": f"{code}"}
    if code >= 500:
        return {**out, "status": "blocked", "detail": f"{code}{again} (a server error, not counted as broken)"}
    return {**out, "status": "other", "detail": f"{code}"}


def robots_result(out: dict, why: str, detail: str | None = None) -> dict:
    """A link robots.txt kept from being requested (its own address, or a page it redirects to): "robots" (not
    checked) when robots.txt disallows the page, couldn't check when the host's robots.txt could not be read."""
    disallowed = why == "disallowed"
    return {**out, "status": "robots" if disallowed else "blocked", "robots": why,
            "detail": detail or (ROBOTS_DETAIL if disallowed else ROBOTS_UNREAD_DETAIL)}


def youtube_oembed(url: str) -> str | None:
    """YouTube's oEmbed address for a watch link ("https://www.youtube.com/watch?v=<11-character id>", also on
    youtube.com or m.youtube.com, other query keys ignored), or None for any other address."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or (p.hostname or "").lower() not in YOUTUBE_HOSTS or p.path != "/watch":
        return None
    ids = [value for key, value in parse_qsl(p.query) if key == "v"]
    if len(ids) != 1 or not YOUTUBE_ID.fullmatch(ids[0]):
        return None
    return OEMBED.format(watch=quote(f"https://www.youtube.com/watch?v={ids[0]}", safe=""))


def check_youtube(url: str, oembed: str, transport, pacer: Pacer) -> dict:
    """A YouTube video, checked with one GET of its oEmbed address (no HEAD, no retry; the body is never read). The
    result is the watch link's: 200 OK; 400 or 404 broken (YouTube answered 400 for made-up video ids on
    2026-11-21); 401 or 403 (private, or not allowed to be embedded), 429, a 5xx or no answer couldn't check, never
    broken; any other answer other, like any unexpected answer. These rules hold for the oEmbed address only: on
    any other page a 400 is still other."""
    result = follow("GET", oembed, transport, pacer)
    _note(result, pacer)
    code, error = result["status"], result["error"]
    out = {"url": url, "code": code, "final_url": None}
    if error in NOT_REQUESTED:
        return {**out, "status": "blocked", "detail": result["detail"], "not_requested": error}
    if error in TRANSIENT_ERRORS:
        return {**out, "status": "blocked", "detail": f"{ERROR_WORDS[error]} at YouTube’s oEmbed address"}
    if error == "robots":
        return robots_result(out, result["robots"], f"{result['detail']} ({OEMBED_WORDS})")
    if error:
        return {**out, "status": "other", "detail": f"{result['detail']} ({OEMBED_WORDS})"}
    if 200 <= code < 300:
        return {**out, "status": "ok", "detail": f"{code} {OEMBED_WORDS}: the video is there"}
    if code == 404:
        return {**out, "status": "broken", "detail": f"404 {OEMBED_WORDS}: the video is gone"}
    if code == 400:
        return {**out, "status": "broken", "detail": f"400 {OEMBED_WORDS}: YouTube does not know the video"}
    if code in (401, 403):
        return {**out, "status": "blocked",
                "detail": f"{code} {OEMBED_WORDS}: the video is private or may not be embedded, so it was not checked"}
    if code == 429 or code >= 500:
        return {**out, "status": "blocked", "detail": f"{code} {OEMBED_WORDS}"}
    return {**out, "status": "other", "detail": f"{code} {OEMBED_WORDS}"}


def loc_json(url: str) -> str | None:
    """The Library's data address for a page on loc.gov (a /resource/ or /item/ address over https, on
    www.loc.gov or loc.gov): the same address with fo=json added to its query. None for any other address, and for
    one that already names a format."""
    p = urlparse(url)
    if p.scheme != "https" or (p.hostname or "").lower() not in LOC_HOSTS or not p.path.startswith(LOC_PATHS):
        return None
    if any(key == "fo" for key, _ in parse_qsl(p.query, keep_blank_values=True)):
        return None
    return url + ("&" if p.query else "?") + "fo=json"


def check_loc(url: str, api: str, transport, pacer: Pacer) -> dict:
    """A page on loc.gov, checked with one GET of its data address (no HEAD, no retry; the body is never read; up
    to LOC_TIMEOUT seconds a request on loc.gov), classified like any page (classify), except: only a 404 or 410 is broken, and any other 4xx is couldn't check
    (LOC_BROKEN_CODES); a 2xx that is not JSON is couldn't check (the Library may answer with a CAPTCHA page); a
    permanent redirect is other, never moved or probably broken (the data address is not the link's new one); and
    the result is the page's."""
    result = follow("GET", api, transport, pacer, loc=True)
    _note(result, pacer)
    out = {**classify(api, result, retried=False), "url": url}
    if out.get("not_requested") or out.get("robots"):
        return out
    code = out["code"]
    if out["status"] == "broken" and code is not None and 400 <= code < 500 and code not in LOC_BROKEN_CODES:
        return {**out, "status": "blocked",
                "detail": f"{code} {LOC_WORDS} (only a 404 or 410 there counts as broken), so it was not checked"}
    kind = (result.get("headers") or {}).get("content-type", "")
    if out["status"] == "ok" and "json" not in kind.lower():
        return {**out, "status": "blocked",
                "detail": f"{out['code']} {LOC_WORDS}, but not JSON (perhaps a CAPTCHA page), so it was not checked"}
    if out["status"] == "moved" or out["detail"] == GENERAL_DETAIL:
        return {**out, "status": "other", "detail": f"{out['detail']} {LOC_WORDS}: open the page by hand"}
    if out["status"] == "ok":
        return {**out, "detail": f"{out['detail']} {LOC_WORDS}: the page is there"}
    return {**out, "detail": f"{out['detail']} ({LOC_WORDS})"}


def check_link(url: str, transport, pacer: Pacer, sleep=None) -> dict:
    """HEAD, then a GET if HEAD did not answer 2xx, then one retry of the GET for a transient failure. A YouTube
    watch link is checked through its oEmbed address instead (check_youtube), and a page on loc.gov through its
    data address (check_loc). A request the pacer has stopped (Pacer.stopped) is not made: the link is then
    couldn't check, unless an earlier GET already failed, which stands."""
    oembed = youtube_oembed(url)
    if oembed:
        return check_youtube(url, oembed, transport, pacer)
    api = loc_json(url)
    if api:
        return check_loc(url, api, transport, pacer)
    sleep = sleep or time.sleep
    result, retried = follow("HEAD", url, transport, pacer), False
    if not _ok(result):
        result = follow("GET", url, transport, pacer)
        if _transient(result):
            sleep(RETRY_WAIT)
            again = follow("GET", url, transport, pacer)
            if again["error"] not in NOT_REQUESTED:          # the time ran out during the wait: the first GET stands
                result, retried = again, True
    _note(result, pacer)
    return {"url": url, **classify(url, result, retried)}


def polite_order(urls: list) -> list:
    """Round-robin over hosts, so consecutive requests rarely go to the same host and the pacer seldom waits."""
    by_host = {}
    for url in sorted(urls):
        by_host.setdefault((urlparse(url).hostname or "").lower(), []).append(url)
    queues, out = [by_host[h] for h in sorted(by_host)], []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def run_checks(links: dict, transport, pacer: Pacer | None = None, sleep=None, log=print) -> list:
    """Check every link, one request at a time. A link robots.txt does not let the check request (see Pacer) is
    not requested: it is not checked ("robots") when robots.txt disallows it, and couldn't check when its host's
    robots.txt could not be read, with the reason either way. A link the pacer has stopped (its host went
    silent, or the run's time is up; Pacer.stopped) is not requested either, and neither is its host's robots.txt:
    it is couldn't check, with the reason ("not_requested")."""
    pacer = pacer or Pacer(sleep=sleep)
    results, order = [], polite_order(list(links))
    for i, url in enumerate(order, 1):
        stopped = pacer.stopped(url)
        if stopped:
            result = {"url": url, "code": None, "final_url": None, "status": "blocked", "detail": stopped[1],
                      "not_requested": stopped[0]}
        elif not pacer.allowed(url):
            result = robots_result({"url": url, "code": None, "final_url": None}, pacer.robots_reason(url),
                                   pacer.robots_detail(url))
        else:
            result = check_link(url, transport, pacer, sleep)
        result["used_on"] = links[url]
        log(f"[{i}/{len(order)}] {result['status']:8} {result['detail']}  {url}")
        results.append(result)
    return results


def requests_transport():
    """The live transport: one request, no redirects followed, the body never read."""
    import requests   # only the live check needs it

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})

    def send(method: str, url: str, timeout: float) -> Response:
        try:
            resp = session.request(method, url, allow_redirects=False, timeout=timeout, stream=True)
        except requests.exceptions.Timeout as exc:
            raise LinkError("timeout", str(exc)) from exc
        except requests.exceptions.SSLError as exc:
            raise LinkError("tls", str(exc)) from exc
        except requests.exceptions.ConnectionError as exc:
            raise LinkError(dns_kind(exc) or "connection", str(exc)) from exc
        except requests.exceptions.RequestException as exc:
            raise LinkError("connection", str(exc)) from exc
        try:
            return Response(resp.status_code, dict(resp.headers))
        finally:
            resp.close()

    return send


# A name that does not exist (NXDOMAIN, or no address for it): the two getaddrinfo answers that mean "not found".
NOT_FOUND = {getattr(socket, name) for name in ("EAI_NONAME", "EAI_NODATA") if hasattr(socket, name)}
ROBOTS_MAX_BYTES = 500 * 1024   # RFC 9309: parse at least 500 KiB; anything longer is cut there


def dns_kind(exc) -> str | None:
    """"dns" when the name does not exist (socket.EAI_NONAME, EAI_NODATA), "dns-temp" for any other failed
    lookup (a temporary failure, a server failure, or a lookup error with no reason given), None otherwise."""
    seen, todo, lookup = set(), [exc], False
    while todo:
        e = todo.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        if isinstance(e, socket.gaierror):
            return "dns" if e.errno in NOT_FOUND else "dns-temp"
        lookup = lookup or "NameResolution" in type(e).__name__
        todo += [getattr(e, "reason", None), e.__cause__, e.__context__,
                 *[a for a in getattr(e, "args", ()) if isinstance(a, BaseException)]]
    return "dns-temp" if lookup else None


def robots_reader():
    """How the live check reads robots.txt on the schools' sites: the scraper's own fetch (https only, the same
    site, size-capped, the same User-Agent), so both read it the same way. Imported here because only the live
    check needs it."""
    import scrape

    return scrape.fetch


def others_robots_reader(log=print):
    """How the live check reads robots.txt on every other host: one GET with the same User-Agent and TIMEOUT,
    following at most MAX_REDIRECTS redirects to http(s) addresses (RFC 9309 allows another host), reading at most
    ROBOTS_MAX_BYTES. A 4xx or 5xx raises with the answer attached (politeness.Pacer reads its status), and so does
    any other failure, except two: a host name that does not exist and a TLS (certificate) failure give an empty
    robots.txt (nothing disallowed), so the link is requested as usual and fails the same way, which is broken
    (no server answered, and a visitor would hit the same dead end)."""
    import requests   # only the live check needs it

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    session.max_redirects = MAX_REDIRECTS

    def fetch(url: str) -> str:
        try:
            resp = session.get(url, timeout=TIMEOUT, stream=True, allow_redirects=True)
        except requests.exceptions.SSLError as exc:
            log(f"INFO {politeness.host_of(url)}: robots.txt failed TLS ({exc}); its links are requested as usual")
            return ""
        except requests.exceptions.ConnectionError as exc:
            if dns_kind(exc) != "dns":
                raise
            log(f"INFO {politeness.host_of(url)}: the host name does not exist; its links are requested as usual")
            return ""
        try:
            resp.raise_for_status()
            if urlparse(resp.url).scheme not in ("http", "https"):
                raise ValueError(f"{url} redirected to an address that is not a web page")
            body = bytearray()
            for chunk in resp.iter_content(chunk_size=65536):
                body += chunk
                if len(body) >= ROBOTS_MAX_BYTES:
                    break
            return bytes(body[:ROBOTS_MAX_BYTES]).decode("utf-8", errors="replace")
        finally:
            resp.close()

    return fetch


# ---- the report -------------------------------------------------------------------------------- #

def build_report(results: list, skipped: dict, checked_at: dt.datetime) -> dict:
    order = list(STATUSES)
    links = sorted(results, key=lambda r: (order.index(r["status"]), r["url"]))
    return {
        "schema_version": 1,
        "checked_at": checked_at.astimezone(dt.timezone.utc).isoformat(timespec="seconds"),
        "totals": {"checked": len(results), **{s: sum(r["status"] == s for r in results) for s in STATUSES}},
        # Links left unrequested, by reason; they are part of "blocked" above. All zero on a complete run.
        "not_requested": {why: sum(r.get("not_requested") == why for r in results) for why in NOT_REQUESTED},
        # Links robots.txt kept the check from requesting, by reason, and expected: "disallowed" is the total
        # "robots" above, "unreadable" part of "blocked".
        "robots": {why: sum(r.get("robots") == why for r in results) for why in ROBOTS_REASONS},
        "skipped": {group: len(urls) for group, urls in skipped.items()},
        "links": links,
    }


def fmt_date(iso: str) -> str:
    """The Eastern calendar date of a UTC time, like the site's dates: "Nov 2, 2026"."""
    d = to_eastern(dt.datetime.fromisoformat(iso))[0].date()
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def totals_line(report: dict) -> str:
    t = report["totals"]
    return (f"Checked {plural(t['checked'], 'link')}: {t['broken']} broken, {t['moved']} moved, {t['other']} other, "
            f"{t['blocked']} couldn’t check, {t.get('robots', 0)} not checked (robots.txt disallows), {t['ok']} OK.")


def not_requested_line(report: dict) -> str:
    """One sentence when the run left links unrequested (a silent host, the time limit), else "". A report written
    before the limits existed has no such count and reads as complete."""
    left = {why: n for why, n in (report.get("not_requested") or {}).items() if n and why in NOT_REQUESTED}
    if not left:
        return ""
    total = sum(left.values())
    return (f"This run was incomplete: {plural(total, 'link')} not requested "
            f"({', '.join(f'{n} {NOT_REQUESTED[why]}' for why, n in left.items())}), counted under couldn’t check. "
            f"Run the link check again by hand to check {'it' if total == 1 else 'them'}.")


def robots_line(report: dict) -> str:
    """One sentence when robots.txt kept links from being requested, else "": the disallowed ones, which are a
    status of their own, and those on a host whose robots.txt could not be read, which are couldn't check."""
    t, unread = report["totals"], (report.get("robots") or {}).get("unreadable", 0)
    parts = ([f"{plural(t['robots'], 'link')} not checked because robots.txt disallows "
              f"{'it' if t['robots'] == 1 else 'them'}"] if t.get("robots") else []) \
        + ([f"{plural(unread, 'link')} not requested because robots.txt on {'its' if unread == 1 else 'their'} "
            f"host could not be read, counted under couldn’t check"] if unread else [])
    if not parts:
        return ""
    line = "; ".join(parts) + "."
    return line[0].upper() + line[1:]


def skipped_line(report: dict) -> str:
    parts = [f"{n} {SKIP_GROUPS[g][0 if n == 1 else 1]}" for g, n in report["skipped"].items()]
    return f"Skipped on purpose ({sum(report['skipped'].values())} distinct URLs): " + "; ".join(parts) + "."


def _md_url(url: str) -> str:
    return mdtext.url(url)


def link_lines(link: dict) -> list:
    head = f"- {_md_url(link['url'])}: {link['detail']}"
    if link.get("final_url"):
        head += f"; now at {_md_url(link['final_url'])}" if link["status"] == "moved" else f"; ended at {_md_url(link['final_url'])}"
    uses = link["used_on"]
    shown = ", ".join(uses[:USES_LISTED]) + (f", and {len(uses) - USES_LISTED} more" if len(uses) > USES_LISTED else "")
    return [head, f"  - Used on: {shown}"]


def sections(report: dict, statuses, keep: int | None = None) -> list:
    """A heading per status (with its full count) and its links, in order; only the first `keep` links overall
    when `keep` is given (whole links only: a link is never split from its "Used on" line)."""
    lines, left = [], keep
    for status in statuses:
        group = [link for link in report["links"] if link["status"] == status]
        shown = group if left is None else group[:max(left, 0)]
        if shown:
            lines += ["", f"## {STATUSES[status]} ({len(group)})", ""]
            for link in shown:
                lines += link_lines(link)
        if left is not None:
            left -= len(shown)
    return lines


def render_markdown(report: dict, include_ok: bool = True) -> str:
    """The full report (include_ok) or the job summary (every status but OK)."""
    shown = list(STATUSES) if include_ok else [s for s in STATUSES if s != "ok"]
    lines = [f"# Link check, {fmt_date(report['checked_at'])}", "", totals_line(report)]
    lines += ["", not_requested_line(report)] if not_requested_line(report) else []
    lines += ["", robots_line(report)] if robots_line(report) else []
    lines += ["", skipped_line(report)]
    lines += sections(report, shown)
    if not include_ok:
        lines += ["", "The full report, including every OK link, is the run’s link-report artifact."]
    return "\n".join(lines) + "\n"


def needs_issue(report: dict) -> bool:
    return any(report["totals"][s] for s in ISSUE_STATUSES)


def render_issue_body(report: dict, run_url: str = "") -> str:
    """The issue text: broken, moved and other links with where they are used. No timestamp (the comment has it)."""
    intro = [
        "The monthly link check found links on the site that need a look. Nothing was changed: fix a link in the "
        "page or data file it is used in, through a pull request.",
        "",
        totals_line(report),
    ]
    if report["totals"]["blocked"]:
        intro += ["", f"{plural(report['totals']['blocked'], 'link')} couldn’t be checked (most often because the "
                      "site blocks automated checks); they are listed in the run summary, not here."]
    if report["totals"].get("robots"):
        n = report["totals"]["robots"]
        intro += ["", f"{plural(n, 'link')} {'was' if n == 1 else 'were'} not checked because robots.txt "
                      f"disallows {'it' if n == 1 else 'them'}; they are listed in the run summary, not here."]
    if not_requested_line(report):
        intro += ["", not_requested_line(report)]
    tail = ["", skipped_line(report)] + (["", f"Latest run: {run_url}"] if run_url else [])
    total = sum(report["totals"][s] for s in ISSUE_STATUSES)
    keep = total
    while True:   # drop whole links from the end until the body fits
        more = [] if keep == total else ["", f"… and {plural(total - keep, 'more link')}, see the run’s "
                                             "link-report artifact."]
        text = "\n".join(intro + sections(report, ISSUE_STATUSES, keep) + more + tail) + "\n"
        if len(text) <= ISSUE_LIMIT or keep == 0:
            return text
        keep = max(0, keep - max(1, (len(text) - ISSUE_LIMIT) // 200))   # a link is a few hundred characters


# ---- the issue --------------------------------------------------------------------------------- #

def gh(*args: str, stdin: str | None = None) -> str:
    return subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True, check=True).stdout


def sync_issue(report: dict, run_url: str = "", run=gh) -> str:
    """Open, update or close the one broken-links issue. `run` is the gh runner (replaced in tests). A run that
    left links unrequested never closes the issue: a link listed there may be one it did not reach."""
    open_issues = sorted(json.loads(run("issue", "list", "--label", LABEL, "--state", "open",
                                        "--json", "number", "--limit", "100")), key=lambda i: i["number"])
    when = fmt_date(report["checked_at"])
    incomplete = not_requested_line(report)
    if not needs_issue(report):
        if not open_issues:
            return "nothing broken, moved or other, and no open issue"
        n = str(open_issues[0]["number"])
        if incomplete:
            run("issue", "comment", n, "--body-file", "-",
                stdin=f"Link check of {when}: nothing broken, moved or other among the links it reached, but this "
                      f"stays open. {incomplete} {totals_line(report)} {run_url}".strip() + "\n")
            return f"left #{n} open: the run was incomplete"
        run("issue", "comment", n, "--body-file", "-",
            stdin=f"Link check of {when}: nothing broken, moved or other any more. {totals_line(report)} "
                  f"Closing. {run_url}".strip() + "\n")
        run("issue", "close", n)
        return f"closed #{n}"
    body = render_issue_body(report, run_url)
    comment = " ".join(filter(None, [f"Link check of {when}:", totals_line(report), incomplete, run_url])) + "\n"
    if open_issues:
        n = str(open_issues[0]["number"])
        run("issue", "edit", n, "--body-file", "-", stdin=body)
        run("issue", "comment", n, "--body-file", "-", stdin=comment)
        return f"updated #{n}"
    labels = {l["name"] for l in json.loads(run("label", "list", "--json", "name", "--limit", "200"))}
    if LABEL not in labels:
        run("label", "create", LABEL, "--color", LABEL_COLOR, "--description", LABEL_DESC)
    url = run("issue", "create", "--title", ISSUE_TITLE, "--label", LABEL, "--body-file", "-", stdin=body).strip()
    run("issue", "comment", url, "--body-file", "-", stdin=comment)
    return f"opened {url}"


# ---- command line ------------------------------------------------------------------------------ #

def now_utc() -> dt.datetime:
    """The check time for the report (tests replace it, so they never read the real clock)."""
    return dt.datetime.now(dt.timezone.utc)


def write_report(report: dict, out: Path) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "link-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "link-report.md").write_text(render_markdown(report), encoding="utf-8")
    (out / "summary.md").write_text(render_markdown(report, include_ok=False), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check every outbound link and write the report (live)")
    c.add_argument("--site", type=Path, default=SITE)
    c.add_argument("--data", type=Path, default=DATA)
    c.add_argument("--out", type=Path, default=OUT)
    i = sub.add_parser("issue", help="open, update or close the broken-links issue from a report (needs gh)")
    i.add_argument("--report", type=Path, required=True)
    i.add_argument("--run-url", default="")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # the curly apostrophe on a Windows console
    if args.command == "check":
        links, skipped = collect(args.site, args.data)
        # Logs each host's robots.txt and delay; the time limit counts from here.
        pacer = Pacer(robots_fetch=robots_reader(), others_fetch=others_robots_reader(), log=print,
                      deadline=DEADLINE_MINUTES * 60)
        results = run_checks(links, requests_transport(), pacer)
        report = build_report(results, skipped, now_utc())
        write_report(report, args.out)
        print(totals_line(report))
        if not_requested_line(report):                           # a warning on the Actions run; plain text elsewhere
            print(f"::warning title=Link check incomplete::{not_requested_line(report)}")
        if robots_line(report):
            print(robots_line(report))
        print(skipped_line(report))
        print(f"Wrote {args.out / 'link-report.md'} and link-report.json")
    else:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        print(sync_issue(report, args.run_url))
    return 0   # broken links are reported through the issue, never by failing the run


if __name__ == "__main__":
    sys.exit(main())
