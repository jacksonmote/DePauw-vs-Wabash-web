"""A page per sport, the groundwork: scraper/sportpage.py (a sport's path, title and description, and the top-level
names a sport key may never take) and what the card code takes for a page one folder down (`prefix` on the card,
the Bell block and the heist bullet; `opened` on the game list; jump rows that can link to pages).

No sport page is built yet, so nothing here reads one. Exact wording and counts come from made-up games and the
frozen fixture with a fixed date; the live data is used only for rules that always hold. No clock, no network."""

import ast
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge  # noqa: E402
import render  # noqa: E402
import sportpage  # noqa: E402
from test_render import football, game, series, sport, write  # noqa: E402

NOW = dt.datetime(2026, 10, 30, 12, tzinfo=dt.timezone.utc)
TODAY = dt.date(2026, 10, 30)
FROZEN = ROOT / "tests" / "fixtures" / "series-frozen-2026-10-30.json"      # all seven sports, football through 2025
LIVE = ROOT / "data" / "series.json"                                        # rules that always hold only
SOURCES = ROOT / "scraper" / "sources.json"
TITLE_LIMIT = 70            # html-validate's long-title rule (its default, which .htmlvalidate.json keeps)
DESCRIPTION_LIMIT = 155
CLOSED, OPEN = '<details class="games">', '<details class="games" open>'
# Every attribute that can hold an address. A card uses only href and src today; the rest are here so that a link
# written another way one day is still held to the prefix rule.
URL_ATTRS = ("href", "src", "srcset", "action", "formaction", "poster", "data", "cite", "background", "ping",
             "xlink:href")
# A football game ahead and both schedule pages, so the card under test also has its "Next meeting" line and its
# schedule links (addresses on other sites, which a prefix must leave alone).
AHEAD = [{"date": "2026-11-14", "time": "1:07 PM", "time_note": None, "location": "neutral",
          "site": "Scheumann Stadium, Muncie, Ind.", "status": "scheduled", "doubleheader": False, "source": "both"}]
SCHEDULES = {"schedule_url": "https://depauwtigers.com/sports/football/schedule",
             "wabash_schedule_url": "https://sports.wabash.edu/sports/football/schedule"}
# What a card can be showing besides its record, as (games ahead, results pending, schedule pages, today): each
# adds or drops lines of the card, and none may bring an address the prefix rule misses.
STATES = {
    "a game ahead": (AHEAD, [], SCHEDULES, TODAY),
    "a home game, time not set": ([dict(AHEAD[0], time=None, time_note="TBA", location="home",
                                        site="Blackstock Stadium, Greencastle, Ind.")], [], SCHEDULES, TODAY),
    "a result pending": ([], AHEAD, SCHEDULES, dt.date(2026, 11, 15)),
    "two games on one day": ([dict(AHEAD[0], doubleheader=True), dict(AHEAD[0], time="4:00 PM", doubleheader=True)],
                             [], SCHEDULES, TODAY),
    "a postponed game": ([dict(AHEAD[0], status="postponed")], [], SCHEDULES, TODAY),
    "no schedule at all": ([], [], None, TODAY),
}


def sports_of(path):
    return json.loads(path.read_text(encoding="utf-8"))["sports"]


def soup(text):
    return BeautifulSoup(text, "html.parser")


def card(key, s, state="a game ahead", **kw):
    return render.card(key, s, *STATES[state], **kw)


def games_list(key, s, **kw):
    return render.games_table(key, s["games"], render.game_words(s), bool(s.get("sources")), s["name"], **kw)


def urls(fragment):
    """[(tag, attribute, address)] for every address in a piece of HTML, in the order written."""
    return [(tag.name, attr, tag[attr]) for tag in soup(fragment).find_all(True) for attr in URL_ATTRS
            if tag.has_attr(attr)]


def within_site(url):
    """True for an address that depends on the folder its page is in: not another site's, not a place on the
    same page."""
    return not (url.startswith(("#", "//")) or urlparse(url).scheme)


def without_prefix(fragment, prefix):
    return re.sub(r'(\s(?:href|src)=")' + re.escape(prefix), r"\1", fragment)


def made_up(key="made-up", name="Made Up"):
    return sport(key, name, [game("2024-04-06", "W", 3, 1)])


# --------------------------------------------------------------------------- #
# A sport's path, and the names it may never take
# --------------------------------------------------------------------------- #

def test_a_sports_path_is_its_key_as_a_folder():
    assert sportpage.path("football") == "football/"
    keys = sorted(merge.sport_keys())
    assert [sportpage.path(key) for key in keys] == [key + "/" for key in keys] and len(keys) > 5


@pytest.mark.parametrize("name", sorted(sportpage.RESERVED))
def test_a_sport_key_that_is_a_name_the_site_already_publishes_stops_the_build(tmp_path, name):
    """A sport's page would be written to <key>/index.html, so a key that is already a page or a folder of the
    site would replace it. The build stops before it writes anything: the site that was there stays."""
    assert render.KEY_RE.match(name), "a name no sport key could be has no place in the list"
    out = tmp_path / "site"
    out.mkdir()
    (out / "kept.txt").write_text("the site as it was", encoding="utf-8")
    taken = series({"football": football(), name: made_up(name)})
    with pytest.raises(sportpage.ReservedPath, match=re.escape(repr(name))):
        render.build(write(tmp_path, taken), out, now=NOW, upcoming_path=tmp_path / "none.json")
    assert [p.name for p in out.iterdir()] == ["kept.txt"]
    # the same sport under a free key builds, so it was the key that stopped it
    render.build(write(tmp_path, series({"football": football(), "made-up": made_up()})), out, now=NOW,
                 upcoming_path=tmp_path / "none.json")
    assert (out / "index.html").is_file() and not (out / "kept.txt").exists()


def test_the_render_command_fails_and_names_the_key(tmp_path, capsys):
    out = tmp_path / "site"
    taken = write(tmp_path, series({"football": football(), "alumni": made_up("alumni")}))
    code = render.main(["--data", str(taken), "--out", str(out), "--upcoming", str(tmp_path / "none.json"),
                        "--checked-file", str(tmp_path / "no-check-time"), "--now", "2026-10-30T12:00"])
    assert code == 1 and not out.exists()
    said = capsys.readouterr().err
    assert "render failed" in said and "'alumni'" in said and "scraper/sources.json" in said


def test_check_passes_free_keys_and_names_every_taken_one():
    assert sportpage.check(["football", "mens-basketball", "alumni-games", "bell", "404s"]) is None
    assert sportpage.check([]) is None
    with pytest.raises(sportpage.ReservedPath) as stopped:
        sportpage.check(["football", "privacy", "data"])
    assert "'data', 'privacy'" in str(stopped.value) and "football" not in str(stopped.value)
    assert issubclass(sportpage.ReservedPath, ValueError)            # a kind render.main reports, exit code 1


def test_the_reserved_names_are_exactly_what_a_full_build_publishes_at_its_top_level(tmp_path):
    """The list is written by hand, so it is checked against the site itself: every folder at the top level, and
    every page there by its name without ".html" (GitHub Pages serves 404.html at /404 too), as far as a sport key
    could spell it. A new top-level page or folder fails here until it is added to sportpage.RESERVED; a name the
    site no longer publishes fails until it is taken out. A sport's own folder is not counted, for the day the
    pages are built."""
    out = tmp_path / "site"
    render.build(FROZEN, out, now=NOW, upcoming_path=tmp_path / "none.json")
    published = {p.name for p in out.iterdir()} | {p.stem for p in out.glob("*.html")}
    assert len(published) > 20 and "index" in published and "alumni" in published
    own = {sportpage.path(key).rstrip("/") for key in sports_of(FROZEN)}
    could_be_a_key = {name for name in published if render.KEY_RE.match(name)} - own
    missing, gone = could_be_a_key - sportpage.RESERVED, sportpage.RESERVED - could_be_a_key
    assert not missing, f"published at the top level but not in sportpage.RESERVED: {sorted(missing)}"
    assert not gone, f"in sportpage.RESERVED but no longer published at the top level: {sorted(gone)}"


@pytest.mark.parametrize("keys", [merge.sport_keys(), sports_of(FROZEN), sports_of(LIVE)],
                         ids=["sources.json", "frozen", "live"])
def test_no_sport_we_have_uses_a_reserved_name(keys):
    assert not set(keys) & sportpage.RESERVED and len(keys) > 5
    sportpage.check(keys)


def test_sportpage_imports_facts_and_never_render():
    """render.py imports sportpage, so the other way round would be a circle; a page module reads the games
    through facts, as belltimeline.py does."""
    tree = ast.parse((ROOT / "scraper" / "sportpage.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "facts"}


# --------------------------------------------------------------------------- #
# The card one folder down: prefix
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("prefix", ["../", "../../"])
@pytest.mark.parametrize("path", [FROZEN, LIVE], ids=["frozen", "live"])
def test_with_a_prefix_every_link_and_image_within_the_site_starts_with_it_and_nothing_else_changes(path, prefix,
                                                                                                    state):
    """On a page one folder down, a card's links and images within the site need the way back to the root in
    front. Links to a place on the same page (#football, #monon-bell) and to other sites must not get it. And
    taking the prefix back out gives the home page's card, character for character. Every card, in every state
    of its "Next meeting" and "Result pending" lines and its schedule links."""
    for key, s in sports_of(path).items():
        home, down = card(key, s, state), card(key, s, state, prefix=prefix)
        assert urls(down) == [(tag, attr, prefix + url if within_site(url) else url)
                              for tag, attr, url in urls(home)], key
        assert without_prefix(down, prefix) == home, key
        assert card(key, s, state, prefix="") == home, key
    # the football card is the one with links and an image within the site, so the rule above is not empty
    s = sports_of(path)["football"]
    found = urls(card("football", s, state))
    assert {"bell-heist/", "easter-bell.svg", "heist-details/"} <= {url for _, _, url in found if within_site(url)}
    assert {("a", "href", "#football"), ("a", "href", "#monon-bell")} <= set(found)          # stay on the page
    assert ("a", "href", render.BELL_URL) in found                                           # another site
    assert (("a", "href", SCHEDULES["schedule_url"]) in found) == (state != "no schedule at all")
    assert f'href="{prefix}bell-heist/"' in card("football", s, state, prefix=prefix)


def test_the_states_a_card_is_tried_in_are_different_cards():
    """So the test above is six checks, not one check six times."""
    s = sports_of(FROZEN)["football"]
    cards = {state: card("football", s, state) for state in STATES}
    assert len(set(cards.values())) == len(STATES) > 5
    assert "Next meeting" in cards["a game ahead"] and "Result pending" not in cards["a game ahead"]
    assert "Result pending" in cards["a result pending"] and "Next meeting" not in cards["a result pending"]
    assert "Next meeting" not in cards["no schedule at all"]


def test_the_bell_block_and_the_heist_bullet_take_the_prefix_themselves():
    games = sports_of(FROZEN)["football"]["games"]
    block, down = render.bell_block(games), render.bell_block(games, "../")
    assert 'href="bell-heist/"' in block and 'src="easter-bell.svg"' in block
    assert 'href="../bell-heist/"' in down and 'src="../easter-bell.svg"' in down
    assert without_prefix(down, "../") == block and 'href="#monon-bell"' in down
    assert render.bell_block(games, "") == block
    bullet = render.bell_heist_fact()
    assert f'href="{render.HEIST_PATH}"' in bullet and render.bell_heist_fact("") == bullet
    assert f'href="../{render.HEIST_PATH}"' in render.bell_heist_fact("../")
    assert without_prefix(render.bell_heist_fact("../"), "../") == bullet


# --------------------------------------------------------------------------- #
# The game list: opened
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("path", [FROZEN, LIVE], ids=["frozen", "live"])
def test_opened_changes_only_the_outer_open_attribute(path):
    """"All 132 games" starts open when asked; the decades inside stay as shipped (the newest open, the rest and
    "Date not recorded" closed), and not one other character changes."""
    for key, s in sports_of(path).items():
        closed, opened = games_list(key, s), games_list(key, s, opened=True)
        assert closed.count(CLOSED) == 1 and OPEN not in closed, key
        assert opened == closed.replace(CLOSED, OPEN), key
        assert games_list(key, s, opened=False) == closed, key
        outer, inner = soup(opened).find("details"), soup(opened).find("details").find_all("details")
        assert outer.has_attr("open") and outer["class"] == ["games"], key
        before = soup(closed).find("details").find_all("details")
        assert [d.has_attr("open") for d in inner] == [d.has_attr("open") for d in before], key
        if path == FROZEN:                    # exact: the newest decade is open and the rest are closed, as shipped
            assert [d.has_attr("open") for d in inner] == [True] + [False] * (len(inner) - 1), key
            assert len(inner) > 1, key


def test_opened_on_a_list_with_no_games_or_only_undated_ones():
    assert render.games_table("football", [], opened=True) == render.games_table("football", []).replace(CLOSED, OPEN)
    undated = [dict(game("1915-01-01", "W", 5, 2), date_known=False)]
    closed = render.games_table("mens-tennis", undated, ("match", "matches"))
    opened = render.games_table("mens-tennis", undated, ("match", "matches"), opened=True)
    assert opened == closed.replace(CLOSED, OPEN) and "<details>" in opened      # the undated group stays closed


@pytest.mark.parametrize("path", [FROZEN, LIVE], ids=["frozen", "live"])
def test_a_card_hands_opened_and_the_prefix_to_its_parts(path):
    for key, s in sports_of(path).items():
        home = card(key, s)
        assert home.count(CLOSED) == 1 and OPEN not in home, key
        assert card(key, s, opened=True) == home.replace(CLOSED, OPEN), key
        assert card(key, s, opened=False) == home, key
        both = card(key, s, prefix="../", opened=True)                 # as a sport page will ask for it
        assert both == card(key, s, prefix="../").replace(CLOSED, OPEN), key
        assert without_prefix(both, "../").replace(OPEN, CLOSED) == home, key


# --------------------------------------------------------------------------- #
# The jump rows
# --------------------------------------------------------------------------- #

def test_the_jump_rows_link_to_cards_or_when_asked_to_pages():
    sports = sports_of(FROZEN)
    keys = list(sports)
    rows = render.jump_rows(sports)
    hrefs = lambda found: [soup(row).a["href"] for row in found]                  # noqa: E731
    assert hrefs(rows) == [f"#{key}" for key in keys] and len(rows) == 7
    assert "\n".join(rows) in render.jump_list(sports)                 # the home page's list is these rows
    assert render.jump_rows(sports, prefix="../") == rows              # a card is on the same page: no prefix
    pages = render.jump_rows(sports, pages=True)
    assert hrefs(pages) == [f"{key}/" for key in keys] == [sportpage.path(key) for key in keys]
    assert hrefs(render.jump_rows(sports, pages=True, prefix="../")) == [f"../{key}/" for key in keys]
    # only the address differs: the name, the record, the bar and who leads are the same row
    for key, to_card, to_page in zip(keys, rows, pages):
        assert to_page == to_card.replace(f'href="#{key}"', f'href="{key}/"') != to_card
    one = render.jump_rows({"football": sports["football"]}, pages=True, prefix="../")
    assert len(one) == 1 and 'href="../football/"' in one[0]            # whichever sports it is handed


# --------------------------------------------------------------------------- #
# Title and description
# --------------------------------------------------------------------------- #

def names_in_sources():
    return [s["name"] for s in json.loads(SOURCES.read_text(encoding="utf-8"))["sports"]]


def test_the_title_is_the_approved_pattern():
    assert sportpage.title("Football") == "DePauw vs. Wabash Football: All-Time Record"
    assert (render.curly(sportpage.title("Men's Swimming and Diving"))
            == "DePauw vs. Wabash Men’s Swimming and Diving: All-Time Record")
    assert sportpage.TITLE_MAX == TITLE_LIMIT


@pytest.mark.parametrize("names", [names_in_sources(), [s["name"] for s in sports_of(FROZEN).values()],
                                   [s["name"] for s in sports_of(LIVE).values()]],
                         ids=["sources.json", "frozen", "live"])
def test_each_title_is_unique_and_short_enough_for_the_validator(names):
    titles = [render.curly(sportpage.title(name)) for name in names]
    assert len(set(titles)) == len(names) > 5
    for name, title in zip(names, titles):
        assert len(title) <= TITLE_LIMIT, title
        assert title.startswith("DePauw vs. Wabash ") and render.curly(name) in title, title


def described(s):
    return render.curly(sportpage.description(s, render.game_words(s)))


def numbers_in(text):
    return [int(found.replace(",", "")) for found in re.findall(r"\d[\d,]*", text)]


def test_the_description_is_worked_out_from_the_record_and_the_games():
    sports = sports_of(FROZEN)
    assert described(sports["football"]) == (
        "DePauw 59, Wabash 63, 9 ties in 131 games of football since 1890. Wabash leads by 4 wins. "
        "Every game by decade, from both schools’ records.")
    # the first game on record has no date: "since" is the year its season ended in, as on the card
    assert described(sports["baseball"]) == (
        "DePauw 155, Wabash 156, 3 ties in 314 games of baseball since 1888. Wabash leads by 1 win. "
        "Every game by decade, from both schools’ records.")
    assert described(sports["mens-tennis"]) == (
        "DePauw 115, Wabash 7, 1 tie in 123 matches of men’s tennis since 1915. DePauw leads by 108 wins. "
        "Every match by decade, from both schools’ records.")
    assert described(sports["mens-swimming-and-diving"]) == (
        "DePauw 26, Wabash 13 in 39 meets of men’s swimming and diving since 1927. DePauw leads by 13 wins. "
        "Every meet by decade, from both schools’ records.")


def test_the_description_of_made_up_series():
    even = sport("made-up", "Made Up", [game("2001-11-10", "L", 17, 24), game("2002-11-09", "W", 30, 27)])
    assert sportpage.description(even) == ("DePauw 1, Wabash 1 in 2 games of made up since 2001. The series is even. "
                                           "Every game by decade.")              # one school's page: no "both"
    assert sportpage.description(made_up()) == ("DePauw 1, Wabash 0 in 1 game of made up since 2024. "
                                                "DePauw leads by 1 win. Every game by decade.")
    big = {"name": "Football", "sources": {"both": 1234}, "games": [game("1890-11-22", "W", 6, 0)] * 1234,
           "record": {"depauw_wins": 34, "wabash_wins": 1199, "ties": 1}}
    assert sportpage.description(big) == ("DePauw 34, Wabash 1,199, 1 tie in 1,234 games of football since 1890. "
                                          "Wabash leads by 1,165 wins. Every game by decade, from both schools’ "
                                          "records.")
    assert sportpage.lead_sentence({"depauw_wins": 3, "wabash_wins": 5}) == "Wabash leads by 2 wins."


@pytest.mark.parametrize("path", [FROZEN, LIVE], ids=["frozen", "live"])
def test_each_description_is_unique_short_enough_and_holds_only_numbers_from_the_data(path):
    sports = sports_of(path)
    texts = {key: described(s) for key, s in sports.items()}
    assert len(set(texts.values())) == len(sports) > 5
    for key, s in sports.items():
        text, record = texts[key], s["record"]
        assert len(text) <= DESCRIPTION_LIMIT and text.endswith(".") and "  " not in text, text
        assert render.curly(s["name"]).lower() in text, text
        first = int(render.facts.game_year(s["games"][0]))
        lead = abs(record["depauw_wins"] - record["wabash_wins"])
        said = numbers_in(text)
        assert said[:2] == [record["depauw_wins"], record["wabash_wins"]], text
        assert set(said) <= {record["depauw_wins"], record["wabash_wins"], record["ties"], len(s["games"]),
                             s["games_played"], first, lead}, text
        assert len(s["games"]) in said and first in said, text
    assert sportpage.DESCRIPTION_MAX == DESCRIPTION_LIMIT


def test_a_description_that_would_run_long_loses_whole_sentences_from_the_end(monkeypatch):
    """Tests gate every deploy, so "at most 155 characters" must hold for records that have not happened yet. A
    sentence that does not fit is left off, the last one first; the count is never cut mid-sentence."""
    name = "Men's Squash, Racquetball, and Polo"                    # the longest name whose title still fits
    assert len(sportpage.title(name)) == TITLE_LIMIT
    long = {"name": name, "sources": {"both": 1}, "games": [game("1927-02-08", "W", 40, 30)] * 2345,
            "record": {"depauw_wins": 1200, "wabash_wins": 1100, "ties": 45}}
    short = sportpage.description(long, ("meet", "meets"))
    monkeypatch.setattr(sportpage, "DESCRIPTION_MAX", 10_000)
    whole = sportpage.description(long, ("meet", "meets"))
    assert len(whole) > DESCRIPTION_LIMIT >= len(short)
    assert short == ("DePauw 1,200, Wabash 1,100, 45 ties in 2,345 meets of men's squash, racquetball, and polo "
                     "since 1927. DePauw leads by 100 wins.")
    assert whole == short + " Every meet by decade, from both schools’ records."
    # tighter still: only the count is left, whole, and never an empty description
    monkeypatch.setattr(sportpage, "DESCRIPTION_MAX", 100)
    assert sportpage.description(long, ("meet", "meets")) == short.split(". ")[0] + "."
    monkeypatch.setattr(sportpage, "DESCRIPTION_MAX", 10)
    assert sportpage.description(long, ("meet", "meets")) == short.split(". ")[0] + "."
