"""The footer is one function with a page-specific data block, so every page (home, the three how-it-works
pages, alumni, 404) carries the same structure, styles and wording after it."""

import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import alumni  # noqa: E402
import heists  # noqa: E402
import render  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 12, 1, 15, 0, tzinfo=dt.timezone.utc)
MEN_ONLY = "Men’s sports only, since Wabash is a men’s college."
REPO_LINK = "Code and data on GitHub"
SITE_FEEDBACK = f'<p class="feedback">{render.enhancement_link("Whole site")}.</p>\n'      # the neutral pages: their whole data block
ATHLETICS_ONLY = ("Data last changed", "series.json", "games.csv", "data-correction.yml", "depauwtigers.com",
                  "sports.wabash.edu", MEN_ONLY, "Last checked")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("footer") / "site"
    render.build(ROOT / "data" / "series.json", out, now=NOW, upcoming_path=out / "none.json")
    return out


def footer(site, name):
    html = (site / name).read_text(encoding="utf-8")
    return html[html.index('<footer class="site-footer">'):]


# page -> (prefix to the site root, the "How the numbers work" page it links to, kind of data block)
PAGES = {
    "index.html": ("", "how-it-works/athletics/", "athletics"),
    "how-it-works/athletics/index.html": ("../../", "how-it-works/athletics/", "athletics"),
    "alumni/index.html": ("../", "how-it-works/alumni/", "alumni"),
    "how-it-works/alumni/index.html": ("../../", "how-it-works/alumni/", "alumni"),
    "how-it-works/index.html": ("../", None, "neutral"),          # the landing page does not link to itself
    "404.html": ("/", "how-it-works/", "neutral"),
    "bell-heist/index.html": ("../", "how-it-works/", "neutral"),
    "heist-details/index.html": ("../", "how-it-works/athletics/", "heists"),
    "monon-bell/index.html": ("../", "how-it-works/athletics/", "athletics"),
    "privacy/index.html": ("../", "how-it-works/", "neutral"),
    "accessibility/index.html": ("../", "how-it-works/", "neutral"),
}


def curated_line(noun, iso, shown, correction):
    """The hand-curated notice at the top of the alumni and heist data blocks, with the correction link inside it."""
    return (f'<p>Updated by hand, not automatically. {noun} last verified <time datetime="{iso}">{shown}</time> and '
            f'may be incomplete or out of date. See something missing or wrong? '
            f'<a href="{correction.replace("&", "&amp;")}">Suggest a correction</a>.</p>')


def privacy_link(name):
    """The footer's Privacy item: a link everywhere except on the privacy page, which shows plain text."""
    if name == "privacy/index.html":
        return '<span aria-current="page">Privacy</span>'
    return f'<a href="{PAGES[name][0]}privacy/">Privacy</a>'


def accessibility_link(name):
    """The footer's Accessibility item, right after Privacy and built the same way: plain text on its own page."""
    if name == "accessibility/index.html":
        return '<span aria-current="page">Accessibility</span>'
    return f'<a href="{PAGES[name][0]}accessibility/">Accessibility</a>'


def policy_links(name):
    """Privacy, then Accessibility, each followed by its separator: the middle of the footer's links line."""
    return privacy_link(name) + " · " + accessibility_link(name) + " · "


def shared_tail(f):
    """Everything from the 'How the numbers work' line on: the part every page has in common."""
    return f[f.index('<p class="footer-links">'):]


@pytest.mark.parametrize("name", PAGES)
def test_every_page_has_the_shared_lines_in_order_and_links_to_its_own_how_page(site, name):
    prefix, how, kind = PAGES[name]
    f = footer(site, name)
    assert f.count("How the numbers work") == (0 if how is None else 1) and f.count('class="footer-links"') == 1
    if how:
        assert f'<a href="{prefix}{how}">How the numbers work</a>' in f
    assert f'<a href="{render.REPO_URL}">{REPO_LINK}</a>' in f and render.REPO_LINK == REPO_LINK
    assert f.index(REPO_LINK) < f.index(render.DISCLAIMER) < f.index("© 2026")
    assert render.DISCLAIMER == "An unofficial fan site, not affiliated with DePauw University or Wabash College."
    assert "impartiality" not in f and "The developers were educated correctly." not in f
    assert "supplied the records" not in f and "supplied the developers" not in f   # the old footer comment is gone
    if how:
        assert (f.index("How the numbers work") < f.index(">Privacy<")
                < f.index(">Accessibility<") < f.index(REPO_LINK))
    assert policy_links(name) + f'<a href="{render.REPO_URL}">{REPO_LINK}</a>' in f
    assert f.count(">Privacy<") == 1 and f.count(">Accessibility<") == 1
    assert f.count('aria-current="page"') == (1 if name in ("privacy/index.html", "accessibility/index.html") else 0)
    assert 'class="copyright"' in f[-200:]                       # the copyright is still the last line
    assert f.count(render.DISCLAIMER) == 1
    assert f.count(REPO_LINK) == 1 and "Built in the open" not in f


@pytest.mark.parametrize("name", PAGES)
def test_the_mens_note_shows_on_the_athletics_pages_only(site, name):
    f = footer(site, name)
    assert (MEN_ONLY in f) == (PAGES[name][2] in ("athletics", "heists"))
    assert "Only men’s sports are compared because" not in f
    # What is left out is said once, above the cards on the home page; the footer no longer says it again.
    assert "multi-team" not in f and "cross country" not in f.lower() and "all-male" not in f
    assert render.MEN_ONLY == MEN_ONLY


@pytest.mark.parametrize("name", [n for n, p in PAGES.items() if p[2] == "athletics"])
def test_the_athletics_footer_keeps_its_data_block_in_front_of_the_shared_lines(site, name):
    prefix = PAGES[name][0]
    f = footer(site, name)
    assert "Data last changed" in f and "Last checked" not in f          # no live check in a fixture build
    assert f'href="{prefix}data/series.json"' in f and f'href="{prefix}games.csv"' in f
    assert render.report_url() in f.replace("&amp;", "&")
    assert ('Data from <a href="https://depauwtigers.com/">depauwtigers.com</a> and '
            '<a href="https://sports.wabash.edu/">sports.wabash.edu</a>. Source pages:') in f
    assert f.index('class="sources"') < f.index("How the numbers work") < f.index(MEN_ONLY)
    assert "alumni.json" not in f and "Named graduates last verified" not in f


@pytest.mark.parametrize("name", [n for n, p in PAGES.items() if p[2] == "alumni"])
def test_the_alumni_footer_has_the_alumni_data_block_and_nothing_athletics_only(site, name):
    prefix = PAGES[name][0]
    f = footer(site, name)
    endowment = alumni.load_json(ROOT / "data" / "endowment.json", "endowment")
    people = alumni.load_json(ROOT / "data" / "alumni.json", "alumni")
    verified = people["verified_at"]             # the names' own date; the endowment card carries its figures' date
    assert curated_line("Named graduates", verified, alumni.fmt_date(verified), alumni.correction_url()) in f
    assert "Records last verified" not in f
    assert f'<a href="{prefix}data/alumni.json">alumni.json</a>' in f
    assert f'<a href="{prefix}data/endowment.json">endowment.json</a>' in f
    assert f'<a href="{alumni.correction_url()}">Suggest a correction</a>' in f
    assert ("Data from: DePauw and Wabash audited FY2025 financial statements, the U.S. Department of Education’s "
            "College Navigator (IPEDS), and the sources listed with each name.") in f
    for item in endowment["schools"].values():
        assert f'<a href="{item["source_url"]}">FY2025 audited financial statements</a>' in f
        assert f'<a href="{item["enrollment"]["source_url"]}">College Navigator (IPEDS)</a>' in f
    assert (f.index("Updated by hand") < f.index("Download the data") < f.index('<p class="feedback">')
            < f.index('class="sources"') < f.index("How the numbers work"))
    for athletics_only in ATHLETICS_ONLY:
        assert athletics_only not in f, athletics_only
    assert "Alumni and endowment records use manually reviewed sources" not in f


@pytest.mark.parametrize("name", [n for n, p in PAGES.items() if p[2] == "neutral"])
def test_the_neutral_footer_is_only_the_shared_lines(site, name):
    f = footer(site, name)
    how_link = ("" if PAGES[name][1] is None else f'<a href="{PAGES[name][0]}how-it-works/">How the numbers work</a> · ') + policy_links(name)
    assert f == ('<footer class="site-footer">\n<div class="wrap">\n' + SITE_FEEDBACK + '<p class="footer-links">' + how_link +
                 f'<a href="{render.REPO_URL}">{REPO_LINK}</a></p>\n'
                 f'<p>{render.DISCLAIMER}</p>\n<p class="copyright">© 2026 Jackson Mote and Joe Haynes</p>\n'
                 '</div>\n</footer>\n</body>\n</html>\n')
    for athletics_only in ATHLETICS_ONLY:
        assert athletics_only not in f
    assert "alumni.json" not in f and "Named graduates last verified" not in f and 'class="sources"' not in f


def test_each_verified_date_on_the_alumni_page_says_what_it_covers():
    """The footer's date is the named graduates' own and the endowment card's is its figures', each said in words,
    so two dates on one page never read as one fact dated twice. The sitemap takes the newer of the two."""
    data = alumni.load_json(ROOT / "data" / "alumni.json", "alumni")
    endowment = alumni.load_json(ROOT / "data" / "endowment.json", "endowment")
    data["verified_at"], endowment["verified_at"] = "2026-11-02", "2026-11-09"
    block = "\n".join(render.alumni_footer_block("../", data, endowment))
    assert 'Named graduates last verified <time datetime="2026-11-02">Nov 2, 2026</time>' in block
    assert "2026-11-09" not in block and "Nov 9, 2026" not in block
    page = alumni.render_page(data, endowment, head_html="", footer_html=block)
    assert "Endowment and enrollment figures verified Nov 9, 2026." in page
    assert render.alumni_verified_date(data, endowment) == "2026-11-09"


@pytest.mark.parametrize("name", PAGES)
def test_the_shared_lines_are_the_same_on_every_page_apart_from_the_how_link_and_the_mens_note(site, name):
    prefix, how, kind = PAGES[name]
    tail = shared_tail(footer(site, name))
    if how:
        tail = tail.replace(f'href="{prefix}{how}"', 'href="HOW"')
    tail = tail.replace(f"<p>{MEN_ONLY}</p>\n", "")
    tail = tail.replace(privacy_link(name), "PRIVACY").replace(accessibility_link(name), "ACCESSIBILITY")
    link = ('<a href="HOW">How the numbers work</a> · ' if how else "") + "PRIVACY · ACCESSIBILITY · "
    assert tail == ('<p class="footer-links">' + link +
                    f'<a href="{render.REPO_URL}">{REPO_LINK}</a></p>\n'
                    f'<p>{render.DISCLAIMER}</p>\n<p class="copyright">© 2026 Jackson Mote and Joe Haynes</p>\n'
                    '</div>\n</footer>\n</body>\n</html>\n')


AREAS = {"athletics": "Athletics", "heists": "Athletics", "alumni": "Alumni and endowment", "neutral": "Whole site"}


@pytest.mark.parametrize("name", PAGES)
def test_every_footer_has_one_enhancement_link_prefilled_for_its_page_type(site, name):
    f = footer(site, name)
    kind = PAGES[name][2]
    assert f.count("Suggest an enhancement</a>") == 1
    link = re.search(r'<a href="([^"]+)">Suggest an enhancement</a>', f).group(1)
    assert link == f"{render.REPO_URL}/issues/new?template=enhancement.yml&amp;area={AREAS[kind].replace(' ', '%20')}"
    assert (ROOT / ".github" / "ISSUE_TEMPLATE" / "enhancement.yml").exists()


@pytest.mark.parametrize("name", PAGES)
def test_the_enhancement_link_leaves_the_correction_links_as_they_were(site, name):
    f = footer(site, name)
    kind = PAGES[name][2]
    # every correction link has the same words (render.CORRECTION_LINK), whichever form it opens
    assert "Report a data error" not in f
    assert f.count("Suggest a correction</a>") == (1 if kind in ("athletics", "alumni", "heists") else 0)
    if kind == "athletics":
        assert f'<a href="{render.report_url()}">Suggest a correction</a>' in f
    if kind == "alumni":
        assert f'<a href="{alumni.correction_url()}">Suggest a correction</a>' in f


@pytest.mark.parametrize("name", PAGES)
def test_the_feedback_links_sit_on_their_own_line_between_the_downloads_and_the_data_from_line(site, name):
    f = footer(site, name)
    para = re.search(r'<p class="feedback">(.*?)</p>', f).group(1)
    kind = PAGES[name][2]
    first = {"athletics": "Suggest a correction. "}.get(kind, "")   # alumni and heists: the correction is in the notice
    assert re.sub(r"<[^>]+>", "", para) == f"{first}Suggest an enhancement."
    if kind == "neutral":                                 # the neutral pages: before the shared links line
        assert f.index('<p class="feedback">') < f.index('<p class="footer-links">')
    else:
        assert f.index("Download the data") < f.index('<p class="feedback">') < f.index("Data from")
        between = f[f.index("Download the data"):f.index('<p class="feedback">')]
        assert "Suggest a correction" not in between


@pytest.mark.parametrize("name", ["index.html", "alumni/index.html"])
def test_the_enhancement_link_is_not_on_the_sport_or_category_cards(site, name):
    page = (site / name).read_text(encoding="utf-8")
    assert page.count("Suggest an enhancement</a>") == 1             # the footer's only


def test_the_note_on_what_is_left_out_sits_above_the_cards_as_plain_sentences(site):
    html = (site / "index.html").read_text(encoding="utf-8")
    assert render.NOT_INCLUDED == ("Cross country, track, and golf aren’t counted: they’re meets with many teams, not "
                                   "head-to-head games. Swimming counts dual meets only.")
    assert f'<p class="not-included">{render.NOT_INCLUDED}</p>' in html and "Not included:" not in html


def test_the_totals_heading_is_renamed_and_keeps_its_anchor(site):
    html = (site / "index.html").read_text(encoding="utf-8")
    assert '<h2 id="overall-h">All head-to-head sports</h2>' in html
    assert 'aria-labelledby="overall-h"' in html                  # the id old links and the section label rely on
    assert "All sports combined" not in html


def test_the_heist_footer_has_its_own_data_block_before_the_shared_lines(site):
    f = footer(site, "heist-details/index.html")
    assert curated_line("Stories", "2026-11-15", "Nov 15, 2026", heists.correction_url()) in f
    assert '<a href="../data/bell-heists.json">bell-heists.json</a>' in f
    assert 'Suggest a correction</a>' in f and "Suggest an enhancement" in f
    assert "template=data-correction.yml" in f and "Monon%20Bell%20heist%20history" in f
    assert "Data from: the sources listed with each story." in f
    assert (f.index("Updated by hand") < f.index("Download the data") < f.index('<p class="feedback">')
            < f.index("Data from") < f.index("How the numbers work") < f.index(MEN_ONLY))
    assert "series.json" not in f and "alumni.json" not in f and 'class="sources"' not in f


@pytest.mark.parametrize("name", PAGES)
def test_only_the_hand_curated_pages_say_they_are_updated_by_hand(site, name):
    f = footer(site, name)
    kind = PAGES[name][2]
    assert f.count("Updated by hand, not automatically.") == (1 if kind in ("alumni", "heists") else 0)
    assert "last verified" not in f.replace("Named graduates last verified", "").replace("Stories last verified", "")
    if kind in ("alumni", "heists"):                       # the old standalone line is gone
        assert "<p>Named graduates last verified" not in f and "<p>Stories last verified" not in f


@pytest.mark.parametrize("make, noun, correction", [
    (lambda v: render.alumni_footer_block("../", {"verified_at": v}, {"verified_at": "2000-01-01", "fiscal_year": "FY2025",
                                                                     "schools": {}}), "Named graduates", alumni.correction_url),
    (lambda v: render.heists_footer_block("../", {"verified_at": v}), "Stories", heists.correction_url),
])
def test_the_curated_notice_takes_its_date_from_verified_at_in_the_site_date_style(make, noun, correction, monkeypatch):
    monkeypatch.setattr(render.alumni_page, "SCHOOLS", {})
    block = make("2027-03-05")
    assert block[0] == curated_line(noun, "2027-03-05", "Mar 5, 2027", correction())
    assert render.esc(correction()) in block[0] and correction().startswith(render.REPO_URL + "/issues/new?template=")
    assert sum(">Suggest a correction</a>" in line for line in block) == 1
