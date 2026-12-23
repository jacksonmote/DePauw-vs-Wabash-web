"""The site's small wording rules, checked where the text is made and on a full build: en dashes in records and in
scores written in a sentence, "Sep" for September, one way to write a source line, one name for the heist
history wherever a link goes to it, one verb for the correction links, Title Case in a page's <title>, and one way to write an overtime
or innings note.

Exact text comes from the frozen fixture and made-up games; nothing here reads the clock, the network or the
bot-updated data."""

import csv
import datetime as dt
import io
import re
import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import alumni  # noqa: E402
import belltimeline  # noqa: E402
import facts  # noqa: E402
import funfacts  # noqa: E402
import heists  # noqa: E402
import howitworks  # noqa: E402
import privacy  # noqa: E402
import render  # noqa: E402
import timeutil  # noqa: E402

NOW = dt.datetime(2026, 10, 30, 12, tzinfo=dt.timezone.utc)
FROZEN = ROOT / "tests" / "fixtures" / "series-frozen-2026-10-30.json"
DASH = "–"                                         # an en dash
SUFFIX = " | DePauw vs. Wabash"
# The pages whose wording this file checks. The three how-it-works pages and the alumni page keep their own
# source lines and titles for now; they are checked by their own tests.
PAGES = ("index.html", "monon-bell/index.html", "heist-details/index.html", "bell-heist/index.html", "404.html")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("text-style") / "site"
    render.build(FROZEN, out, now=NOW, upcoming_path=out / "missing.json")
    return out


def soup(site, name):
    return BeautifulSoup((site / name).read_text(encoding="utf-8"), "html.parser")


def seen(site, name):
    """Everything a page says: its text, the text hidden for screen readers, and every accessible name."""
    page = soup(site, name)
    for tag in page(["script", "style"]):
        tag.decompose()
    names = [tag["aria-label"] for tag in page.find_all(attrs={"aria-label": True})]
    return " ".join(page.get_text(" ").split()) + " " + " ".join(names)


# --- months -----------------------------------------------------------------------------------------------------

def test_every_month_is_its_first_three_letters_september_included():
    full = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December"]
    assert len(timeutil.MONTH_ABBR) == 12
    for name, short in zip(full, timeutil.MONTH_ABBR):
        assert short == name[:3]
    assert timeutil.MONTH_ABBR[8] == "Sep"


def test_every_page_writes_a_date_with_the_same_month():
    """Each page has a date helper of its own; a date reads the same from all of them, in every month."""
    for month in range(1, 13):
        iso = f"1993-{month:02d}-19"
        expected = f"{timeutil.MONTH_ABBR[month - 1]} 19, 1993"
        assert render.fmt_date(iso) == expected
        assert heists.fmt_date(iso) == expected
        assert alumni.fmt_date(iso) == expected
        assert privacy.updated_text(iso) == expected
        assert howitworks.fmt_date(iso) == expected
    assert render.fmt_date("1993-09-19") == "Sep 19, 1993"
    stamp = render.fmt_stamp("2027-09-04T16:30:00+00:00", NOW)
    assert stamp.startswith("Sep 4, 2027")


def test_no_built_page_writes_sept_for_september(site):
    """Generated dates and the labels typed into the data files (a source's "Sports Illustrated, Sep 10, 1973")
    write the month the same way."""
    for name in sorted(p.relative_to(site).as_posix() for p in site.rglob("*.html")):
        assert not re.search(r"\bSept\b|\bSep\.", seen(site, name)), name
    assert "Sep 22, 1945" in seen(site, "index.html")           # a football game, from the fixture
    assert "Sports Illustrated, Sep 10, 1973" in seen(site, "heist-details/index.html")      # a hand-written label


def test_no_curated_data_file_writes_sept():
    for name in ("alumni.json", "bell-heists.json", "fun-facts.json", "endowment.json", "overrides.json"):
        text = (ROOT / "data" / name).read_text(encoding="utf-8")
        assert not re.search(r"\bSept\b", text), name


# --- records and scores -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("record, text", [
    ({"W": 5, "L": 1, "T": 0}, "DePauw 5–1"), ({"W": 3, "L": 6, "T": 1}, "Wabash 6–3–1"),
    ({"W": 2, "L": 2, "T": 0}, "Split 2–2"), ({"W": 10, "L": 10, "T": 1}, "Split 10–10–1")])
def test_a_short_record_joins_its_numbers_with_en_dashes(record, text):
    assert facts.RECORD_DASH == DASH
    assert facts.record_words(record) == text and "-" not in facts.record_words(record)


def test_no_record_or_score_on_a_page_is_joined_by_a_hyphen(site):
    """Two or three numbers joined by hyphens are a record or a score, and those take en dashes. What may keep its
    hyphen: a season ("1996-97", "2007-2008") and a headline quoted as its source printed it."""
    quoted = "“DePauw Improves to 3-0 with 205-89 Win over Wabash”"
    for name in PAGES:
        text = seen(site, name).replace(quoted, "").replace(quoted[:-1] + ",”", "")
        for found in re.finditer(r"(?<![\w/-])\d{1,3}-\d{1,3}(?:-\d{1,3})?(?![\w-])", text):
            before = text[max(0, found.start() - 2):found.start()]
            season = re.fullmatch(r"\d{2}-\d{2}", found.group()) and before.isdigit()      # "1996-97"
            assert season, f"{name}: {text[max(0, found.start() - 40):found.end() + 20]!r}"


def test_a_disputed_score_shows_both_versions_with_en_dashes():
    game = {"date": "1984-04-24", "season": "1984", "location": "home", "site": None, "result": "W", "depauw": 12,
            "wabash": 5, "note": None, "boxscore": None, "source": "both", "disputed": True,
            "wabash_version": {"depauw": 11, "wabash": 5, "result": "W"}}
    flags = render.game_flags("baseball", game, True)
    assert "DePauw’s record (DePauw–Wabash): 12–5 · Wabash’s record (DePauw–Wabash): 11–5" in flags
    assert render.versus_score(172.5, 121.5) == "172.5–121.5" and render.versus_score(205, 80) == "205–80"


def test_the_bell_grid_says_a_score_with_an_en_dash_and_a_tie_as_every_tie_is_written():
    win = {"date": "1965-11-13", "result": "L", "depauw": 6, "wabash": 16}
    tie = {"date": "1956-11-17", "result": "T", "depauw": 7, "wabash": 7}
    assert belltimeline.score_words(win) == "16–6" and belltimeline.score_words(tie) == "7–7"
    season = {"year": 1956, "status": facts.PLAYED, "game": tie, "result": "T", "holder": "DePauw", "changed": False,
              "since": 1955, "held": 2}
    assert belltimeline.season_text(season) == "1956: " + facts.TIE_FORMAT.format(depauw=7, wabash=7) + \
        ", DePauw kept the Bell"
    opener = {**season, "year": 1932, "holder": None, "game": {**tie, "depauw": 0, "wabash": 0}}
    assert belltimeline.season_text(opener) == "1932: Tie 0–0; neither school held the Bell"
    won = {"year": 1965, "status": facts.PLAYED, "game": win, "result": "L", "holder": "Wabash", "changed": True,
           "since": 1965, "held": 1}
    assert belltimeline.season_text(won) == "1965: Wabash won 16–6 and took the Bell"


# --- overtime and innings notes -----------------------------------------------------------------------------------

@pytest.mark.parametrize("typed, shown, kept", [
    ("(1ot)", "OT", "1 OT"), ("OT", "OT", "OT"), ("2OT", "2 OT", "2 OT"), ("2 OT", "2 OT", "2 OT"),
    ("OT 2", "2 OT", "OT 2"), ("3 OT", "3 OT", "3 OT"), ("(7 inn.)", "7 innings", "7 inn."),
    ("16 inn.", "16 innings", "16 inn."), ("8 innings", "8 innings", "8 innings"), ("Forfeit", "Forfeit", "Forfeit"),
    ("Game called after three periods - weather, darkness", "Game called after three periods - weather, darkness",
     "Game called after three periods - weather, darkness"), (None, "", ""), ("", "", "")])
def test_an_overtime_or_innings_note_is_written_one_way_on_a_page_and_kept_in_the_download(typed, shown, kept):
    assert render.fmt_note(typed) == shown          # what a game row and a card's facts show
    assert render.tidy_note(typed) == kept          # what games.csv holds, as before


def test_the_built_page_and_the_download_follow_those_two_forms(site):
    home = soup(site, "index.html")
    column = render.GAME_COLUMNS.index("Notes") - 1                 # the date is the row's header cell
    notes = [" ".join(row.find_all("td")[column].get_text(" ").split()) for row in home.select("details.games tbody tr")]
    timed = [n for n in notes if re.search(r"(?i)\bot\b|\binn", n)]
    assert len(timed) > 10                                          # the fixture has overtime and extra-inning games
    for note in timed:
        assert re.match(r"(OT|[2-9] OT|\d+ innings)\b", note), note
    facts_text = " ".join(li.get_text(" ") for li in home.select(".fun-facts li"))
    assert not re.search(r"\d\s?inn\.|\dOT\b|\(OT \d|\(1 OT\)", facts_text)
    typed = {row["note"] for row in csv.DictReader(io.StringIO((site / "games.csv").read_text(encoding="utf-8")))}
    assert {"1 OT", "OT 2", "16 inn."} <= typed                      # the download is as it was


# --- source lines -------------------------------------------------------------------------------------------------

def test_a_rulings_sources_read_like_every_source_line():
    one = [{"label": "The Indianapolis Journal, May 20, 1888, p. 9 (Library of Congress)", "url": "https://x.example/"}]
    two = one + [{"label": "The Richmond Palladium, May 5, 1920, p. 9 (Library of Congress)", "url": "https://y.example/"}]
    assert render.source_words([]) == ""
    assert render.source_words(one) == " Sources: The Indianapolis Journal, May 20, 1888, p. 9 (Library of Congress)"
    assert render.source_words(two) == (" Sources: The Indianapolis Journal, May 20, 1888, p. 9 (Library of Congress)"
                                        " · The Richmond Palladium, May 5, 1920, p. 9 (Library of Congress)")


def test_every_source_line_on_these_pages_opens_with_sources_and_has_no_other_form(site):
    for name in PAGES:
        text = seen(site, name)
        assert not re.search(r"\bSource:|\bSource \d|\bSource for\b", text), name
    bell = soup(site, "monon-bell/index.html")
    lines = [" ".join(p.get_text(" ").split()) for p in bell.select(".bt-source")]
    assert lines and all(line.startswith("Sources: ") and not line.endswith(".") for line in lines)
    history = soup(site, "heist-details/index.html")
    assert all(p.get_text().startswith("Sources: ") for p in history.select(".heist-sources"))
    tiger = soup(site, "index.html").select(".tiger-fact-source")
    assert tiger and all(span.get_text().startswith("Sources: ") for span in tiger)


# --- link names ---------------------------------------------------------------------------------------------------

def test_every_link_to_the_heist_history_has_the_pages_own_name(site):
    names = {}
    for name in PAGES:                  # the how-it-works page names the page in a sentence of its own
        for a in soup(site, name).find_all("a", href=True):
            if re.fullmatch(r"(\.\./)*heist-details/", a["href"]):
                names.setdefault(" ".join(a.get_text(" ").split()), []).append(name)
    assert set(names) == {heists.TITLE}, names
    assert {"index.html", "monon-bell/index.html", "bell-heist/index.html"} <= set(names[heists.TITLE])
    assert render.HEIST_LINK == belltimeline.HEIST_LINK == heists.TITLE == "The Bell’s heist history"


def test_no_link_opens_with_read(site):
    for name in sorted(p.relative_to(site).as_posix() for p in site.rglob("*.html")):
        for a in soup(site, name).find_all("a"):
            assert not a.get_text().strip().startswith("Read "), (name, a.get_text())
    assert render.BELL_URL_LINK == "The Monon Bell on Wikipedia"


def test_every_correction_link_uses_the_same_words(site):
    assert render.CORRECTION_LINK == "Suggest a correction"
    for name in sorted(p.relative_to(site).as_posix() for p in site.rglob("*.html")):
        for a in soup(site, name).select("footer a[href], p.source a[href]"):       # the footers and the cards
            if "/issues/new" in a["href"] and "-correction.yml" in a["href"]:
                assert a.get_text() == render.CORRECTION_LINK, (name, a.get_text())
        assert "Report a data error" not in seen(site, name), name
    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "data-correction.yml").read_text(encoding="utf-8")
    assert form.splitlines()[0] == "name: Suggest a data correction"


# --- titles and labels --------------------------------------------------------------------------------------------

SMALL = {"a", "and", "by", "of", "the", "to", "vs."}        # words a Title Case title leaves in lower case


def title_case(text: str) -> bool:
    words = text.replace(",", "").replace(":", "").split()
    return all(w[0].isupper() or (w in SMALL and i) for i, w in enumerate(words))


@pytest.mark.parametrize("name, title", [
    ("404.html", "Page Not Found"), ("bell-heist/index.html", "Mission Accomplished"),
    ("heist-details/index.html", "The Bell’s Heist History"), ("monon-bell/index.html", "The Monon Bell, Year by Year"),
    ("privacy/index.html", "Privacy"), ("accessibility/index.html", "Accessibility")])
def test_a_page_title_is_title_case_and_its_heading_is_sentence_case(site, name, title):
    page = soup(site, name)
    assert page.title.get_text() == title + SUFFIX and title_case(title)
    assert render.TITLE_SUFFIX == SUFFIX
    if name == "index.html":
        return
    headings = [h.get_text() for h in page.find_all(["h2", "h3"])]
    assert title not in headings or title.lower().capitalize() == title        # one word reads the same both ways


def test_the_home_title_is_title_case_and_the_title_helper_knows_the_difference():
    assert title_case(render.TITLE.split(": ")[1]) and title_case("DePauw University vs. Wabash College")
    assert not title_case("Page not found") and not title_case("The Monon Bell, year by year")
    assert heists.PAGE_TITLE.lower() == heists.TITLE.lower() and heists.PAGE_TITLE != heists.TITLE
    assert belltimeline.PAGE_TITLE.lower() == belltimeline.TITLE.lower() and belltimeline.PAGE_TITLE != belltimeline.TITLE


def test_the_tiger_label_for_both_schools_is_sentence_case():
    assert funfacts.SCHOOL_LABELS == {"depauw": "DePauw:", "wabash": "Wabash:", "both": "Both schools:"}


def test_the_cards_facts_are_headed_records_and_streaks(site):
    home = soup(site, "index.html")
    heads = {h.get_text() for h in home.select(".fun-facts h3")}
    assert heads == {render.FACTS_HEADING} == {"Records and streaks"}
    assert "Fun facts" not in seen(site, "index.html")
