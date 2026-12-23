"""Curated alumni validation, count derivation, and generated-page integration."""
import copy
import html
import re
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import alumni  # noqa: E402
import render  # noqa: E402


def read_data():
    return alumni.load_json(ROOT / "data" / "alumni.json", "alumni")


def read_endowment():
    return alumni.load_json(ROOT / "data" / "endowment.json", "endowment")


def test_committed_records_cover_ten_categories_and_derive_counts():
    data = alumni.validate_alumni(read_data())
    assert len(data["categories"]) == 10
    assert all(set(category["review"]) == {"depauw", "wabash"} for category in data["categories"])
    assert alumni.counts(data)["academy-awards"] == {"depauw": 1, "wabash": 0}
    assert alumni.counts(data)["pulitzer"] == {"depauw": 4, "wabash": 1}
    assert alumni.counts(data)["rhodes-scholars"] == {"depauw": 3, "wabash": 9}
    assert alumni.counts(data)["representatives"] == {"depauw": 19, "wabash": 11}
    assert alumni.counts(data)["fortune-500-ceos"] == {"depauw": 10, "wabash": 3}
    assert "james-keyes" not in {person["id"] for person in data["people"]}
    assert all(alumni.counts(data)[c["id"]]["depauw"] + alumni.counts(data)[c["id"]]["wabash"]
               for c in alumni.visible_categories(data))


def test_rhodes_scholar_dates_match_official_records():
    people = {person["id"]: person for person in alumni.validate_alumni(read_data())["people"]}
    pifer = people["claude-pifer"]["qualifications"]["rhodes-scholars"]
    osborne = people["insley-osborne"]["qualifications"]["rhodes-scholars"]
    assert pifer["years"] == [1908]
    assert pifer["source"]["url"] == "https://www.rhodeshouse.ox.ac.uk/umbraco/api/ScholarApi/Scholars?lastname=Pifer"
    assert osborne["years"] == [1911]
    assert osborne["source"]["url"] == "https://www.rhodeshouse.ox.ac.uk/umbraco/api/ScholarApi/Scholars?lastname=Osborne"


def test_membership_can_span_categories_but_cannot_repeat():
    data = read_data()
    multi = next(person for person in data["people"] if person["id"] == "dan-quayle")
    assert {"vice-presidents", "senators", "representatives"} <= set(multi["categories"])
    broken = copy.deepcopy(data)
    broken["people"][0]["categories"].append(broken["people"][0]["categories"][0])
    with pytest.raises(alumni.AlumniError, match="duplicate category membership"):
        alumni.validate_alumni(broken)


def test_zero_zero_categories_are_hidden_but_one_sided_zero_is_kept():
    data = {
        "categories": [
            {"id": "one-sided"},
            {"id": "empty"},
            {"id": "both"},
        ],
        "people": [
            {"id": "graduate", "school": "depauw", "categories": ["one-sided", "both"]},
        ],
    }
    assert alumni.counts(data) == {
        "one-sided": {"depauw": 1, "wabash": 0},
        "empty": {"depauw": 0, "wabash": 0},
        "both": {"depauw": 1, "wabash": 0},
    }
    assert [category["id"] for category in alumni.visible_categories(data)] == ["one-sided", "both"]


@pytest.mark.parametrize("mutation, message", [
    (lambda x: x.update(schema_version=2), "schema_version 1"),
    (lambda x: x["people"][0].update(school="other"), "invalid school"),
    (lambda x: x["people"][0]["school_source"].update(url="javascript:alert(1)"), r"https URL"),
    (lambda x: x["people"][0]["qualifications"].clear(), "qualifications must document"),
])
def test_invalid_curated_data_is_rejected(mutation, message):
    data = read_data()
    mutation(data)
    with pytest.raises(alumni.AlumniError, match=message):
        alumni.validate_alumni(data)


@pytest.mark.parametrize("mutation, message", [
    (lambda x: x.update(as_of="2025-13-40"), "ISO date"),
    (lambda x: x.update(as_of="20250630"), "ISO date"),
    (lambda x: x["schools"]["wabash"].update(amount_usd=True), "non-negative integer"),
    (lambda x: x["schools"].pop("depauw"), "exactly depauw and wabash"),
    (lambda x: x["schools"]["depauw"].update(source_url="file:///tmp/a"), r"https URL"),
    (lambda x: x.update(as_of="2024-06-30"), "match the fiscal-year end date"),
    (lambda x: x["schools"]["depauw"].pop("note"), "note must read like"),
    (lambda x: x["schools"]["wabash"].update(note="note 11"), "note must read like"),
    (lambda x: x["schools"]["wabash"].update(note="Note 0"), "note must read like"),
    (lambda x: x["schools"]["wabash"].update(note="Note 11a"), "note must read like"),
    (lambda x: x["schools"]["wabash"].update(note="Note 3"), r"source_note must start with its note"),
    (lambda x: x.pop("basis_detail"), "basis_detail"),
    (lambda x: x.update(basis_detail=" "), "basis_detail"),
    (lambda x: x.update(comparable_basis="pooled endowment"), "must end with ' net assets'"),
    (lambda x: x["schools"]["depauw"]["comparable"]["excluded"][0].pop("short_label"), "short_label"),
    (lambda x: x["schools"]["depauw"]["comparable"]["excluded"][1].update(short_label=""), "short_label"),
])
def test_invalid_endowment_data_is_rejected(mutation, message):
    data = read_endowment()
    mutation(data)
    with pytest.raises(alumni.AlumniError, match=message):
        alumni.validate_endowment(data)


def test_failed_curated_input_preserves_existing_output(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    sentinel = out / "keep.txt"
    sentinel.write_text("old site", encoding="utf-8")
    invalid = tmp_path / "alumni.json"
    invalid.write_text('{"schema_version": 99}', encoding="utf-8")
    with pytest.raises(alumni.AlumniError, match="schema_version 1"):
        render.build(render.DATA, out, alumni_path=invalid)
    assert sentinel.read_text(encoding="utf-8") == "old site"


def test_compact_verification_date_is_rejected_before_output_replacement(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    sentinel = out / "keep.txt"
    sentinel.write_text("old site", encoding="utf-8")
    invalid = copy.deepcopy(read_data())
    invalid["verified_at"] = "20261029"
    path = tmp_path / "alumni.json"
    path.write_text(json.dumps(invalid), encoding="utf-8")
    with pytest.raises(alumni.AlumniError, match=r"ISO date \(YYYY-MM-DD\)"):
        render.build(render.DATA, out, alumni_path=path)
    assert sentinel.read_text(encoding="utf-8") == "old site"


@pytest.mark.parametrize("years, rank_year, message", [
    ([1990, 1995, 2000, 2005], 1997, "ranking year must overlap"),
    ([1995, 1990], 1996, "ordered, non-overlapping ranges"),
])
def test_fortune_rank_year_must_fall_in_an_ordered_ceo_interval(years, rank_year, message):
    data = read_data()
    rales = next(person for person in data["people"] if person["id"] == "steven-rales")
    qualification = rales["qualifications"]["fortune-500-ceos"]
    qualification["years"] = years
    qualification["rank_year"] = rank_year
    with pytest.raises(alumni.AlumniError, match=message):
        alumni.validate_alumni(data)


def test_build_emits_navigation_alumni_and_auditable_json(tmp_path):
    out = tmp_path / "site"
    render.build(render.DATA, out, now=dt.datetime(2026, 10, 29, tzinfo=dt.timezone.utc))
    page = (out / "alumni" / "index.html").read_text(encoding="utf-8")
    home = (out / "index.html").read_text(encoding="utf-8")
    how = (out / "how-it-works" / "index.html").read_text(encoding="utf-8")
    missing = (out / "404.html").read_text(encoding="utf-8")
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    assert 'aria-current="page">Alumni</a>' in page
    assert 'aria-current="page">Athletics</a>' in home
    assert 'href="./" aria-current="page">Athletics</a>' in home
    assert 'aria-current="page"' not in how and 'aria-current="page"' not in missing
    assert 'rel="canonical" href="https://depauwvswabash.com/alumni/"' in page
    assert 'property="og:url" content="https://depauwvswabash.com/alumni/"' in page
    assert "Steven Rales" in page and "The Wonderful Story of Henry Sugar" in page
    assert "Byron Price" in page and "special citation" in page
    assert "Robert Montgomery Stephenson" in page
    assert "1982, 1984" in page
    assert "Joseph Walker Barr" in page and "John Lockwood Wilson" in page
    assert "Luke Messer" in page
    assert "Albert J. Beveridge" in page and "The Life of John Marshall" in page
    assert 'id="endowment"' in page and "$1,041,801,089" in page and "$442,957,416" in page
    assert "reported accounting scopes differ" in page
    assert page.count(">FY2025 audited statements, Note ") == 2 and page.count(">College Navigator (IPEDS), fall 2024</a>") == 2
    assert "FY2025" in page and "Jun 30, 2025" in page
    assert page.count("<script") == 1 and '<script src="../easter-eggs.js" defer></script>' in page   # the title script only
    assert "ranked #340 in the 2008 Fortune 500" in page
    assert "https://depauwvswabash.com/alumni/" in sitemap
    assert "© 2026 Jackson Mote and Joe Haynes" in page
    assert page.count("<!DOCTYPE html>") == 1
    for name in ("alumni.json", "endowment.json"):
        assert (out / "data" / name).is_file()


def test_render_escapes_curated_text_and_source_attributes():
    data = alumni.validate_alumni(read_data())
    evil = copy.deepcopy(data)
    evil["people"][0]["name"] = '<img src=x onerror="alert(1)">'
    page = page_for(alumni.validate_alumni(evil), alumni.validate_endowment(read_endowment()))
    assert "<img" not in page
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in page


def visible_text(page):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


NOW = dt.datetime(2026, 10, 29, 15, 0, tzinfo=dt.timezone.utc)


def page_for(data, endowment):
    """The alumni page as render.build makes it, with the shared footer."""
    footer = "\n".join(render.site_footer(NOW, prefix="../", alumni=(data, endowment)))
    return alumni.render_page(data, endowment, head_html="<head><title>Test</title></head>", footer_html=footer)


def committed_page():
    return page_for(alumni.validate_alumni(read_data()), alumni.validate_endowment(read_endowment()))


def test_no_iso_date_shows_in_visible_text_and_dates_match_the_athletics_style():
    text = visible_text(committed_page())
    assert not re.search(r"\d{4}-\d{2}-\d{2}", text)
    assert "Endowment and enrollment figures verified Nov 13, 2026." in text and "as of Jun 30, 2025" in text
    assert not re.search(r"(?<!figures )\b[Vv]erified [A-Z][a-z]{2} \d", text.replace("last verified", ""))   # each date says what it covers
    for iso in ("2025-06-30", "2026-10-29", "2026-01-05", "1999-12-31"):
        assert alumni.fmt_date(iso) == render.fmt_date(iso)


def test_endowment_card_is_labeled_calculated_and_shows_the_arithmetic_and_sources():
    page = committed_page()
    text = visible_text(page)
    label = '<p class="tile-label">endowment per student, calculated</p>'
    assert f'<p class="tile-num money">$516,000</p>{label}' in page and f'<p class="tile-num money">$511,000</p>{label}' in page
    assert ("$1,041,801,089 total − $38,817,699 pledges − $13,010,125 perpetual trusts = $989,973,265 "
            "÷ 1,917 students = $516,418, rounded to $516,000") in text
    assert "$442,957,416 ÷ 866 students = $511,498, rounded to $511,000" in text
    assert text.count(" total − ") == 1                               # Wabash has nothing taken out
    # an operator stays with its number when the line wraps on a phone; the words after it may wrap
    assert ('<span class="nowrap">− $38,817,699</span> pledges <span class="nowrap">− $13,010,125</span> perpetual trusts '
            '<span class="nowrap">= $989,973,265</span> <span class="nowrap">÷ 1,917</span> students') in page
    assert ("Endowment: FY2025 audited statements, Note 12 · Enrollment: College Navigator (IPEDS), fall 2024") in text
    assert ("Endowment: FY2025 audited statements, Note 11 · Enrollment: College Navigator (IPEDS), fall 2024") in text
    e = read_endowment()
    for item in e["schools"].values():
        assert f'href="{item["source_url"]}">FY2025 audited statements, {item["note"]}</a>' in page
        assert f'href="{item["enrollment"]["source_url"]}">College Navigator (IPEDS), fall 2024</a>' in page
    assert "Endowment on the common basis" not in text and "Endowment source" not in text


def test_the_arithmetic_line_is_built_from_the_data_file():
    e = read_endowment()
    per = alumni.per_student(e)
    for key, item in e["schools"].items():
        parts = alumni.arithmetic_parts(item, per[key])
        start = item["amount_usd"] if item["comparable"]["excluded"] else alumni.comparable_amount(item)
        assert parts[0].startswith(f"${start:,}")
        for part in item["comparable"]["excluded"]:
            assert f'− ${part["amount_usd"]:,} {part["short_label"]}' in parts
        assert parts[-3:] == [f'÷ {item["enrollment"]["count"]:,} students',
                              f"= ${alumni.exact_per_student(item):,},", f"rounded to ${per[key]:,}"]
    # a change in the data changes the line
    e["schools"]["wabash"]["comparable"]["excluded"] = [{"label": "pledges receivable", "short_label": "pledges",
                                                         "amount_usd": 957_416}]
    assert " ".join(alumni.arithmetic_parts(e["schools"]["wabash"], alumni.per_student(e)["wabash"])) == (
        "$442,957,416 total − $957,416 pledges = $442,000,000 ÷ 866 students = $510,393, rounded to $510,000")


def test_exact_per_student_rounds_half_up_to_the_dollar_from_the_exact_amounts():
    e = read_endowment()
    assert alumni.exact_per_student(e["schools"]["depauw"]) == 516418        # 989,973,265 / 1,917 = 516,417.98
    assert alumni.exact_per_student(e["schools"]["wabash"]) == 511498        # 442,957,416 / 866 = 511,498.17
    item = {"amount_usd": 5, "comparable": {"excluded": []}, "enrollment": {"count": 2}}
    assert alumni.exact_per_student(item) == 3                               # 2.5 rounds up
    item["amount_usd"] = 4_999
    item["enrollment"]["count"] = 2
    assert alumni.exact_per_student(item) == 2500                            # 2,499.5 rounds up


def test_depauw_is_put_on_wabashs_pooled_basis_before_dividing_by_headcount():
    e = read_endowment()
    depauw, wabash = e["schools"]["depauw"], e["schools"]["wabash"]
    assert alumni.comparable_amount(depauw) == 1_041_801_089 - 38_817_699 - 13_010_125 == 989_973_265
    assert alumni.comparable_amount(wabash) == 442_957_416 and wabash["comparable"]["excluded"] == []
    assert alumni.per_student(e) == {"depauw": 516000, "wabash": 511000}     # 516,417.98 and 511,498.17
    assert round(1_041_801_089 / 1917, -3) == 543000                       # the unadjusted figure, no longer used
    assert [p["label"] for p in depauw["comparable"]["excluded"]] == ["pledges receivable", "perpetual trusts"]


def test_per_student_is_computed_from_exact_amounts_and_rounded_half_up_to_the_thousand():
    assert round(443_000_000 / 866, -3) == 512000       # rounding from "$443 million" would be wrong
    def one(amount, students):
        data = copy.deepcopy(read_endowment())
        data["schools"]["depauw"]["amount_usd"] = amount
        data["schools"]["depauw"]["comparable"]["excluded"] = []
        data["schools"]["depauw"]["enrollment"]["count"] = students
        return alumni.per_student(data)["depauw"]
    assert one(1_500_000, 3) == 500000
    assert one(1_499_999, 1) == 1_500_000 and one(1_500_000, 1) == 1_500_000
    assert one(1_250_000, 2) == 625000
    assert one(2_500, 1) == 3000 and one(2_499, 1) == 2000 and one(500, 1) == 1000 and one(499, 1) == 0


def test_per_student_is_never_stored_in_the_data():
    assert "per_student" not in json.dumps(read_endowment()) and "per student" not in json.dumps(read_endowment())


@pytest.mark.parametrize("mutation, message", [
    (lambda x: x["schools"]["depauw"].pop("enrollment"), "enrollment must be an object"),
    (lambda x: x["schools"]["depauw"]["enrollment"].update(count=0), "positive integer"),
    (lambda x: x["schools"]["wabash"]["enrollment"].update(count=True), "positive integer"),
    (lambda x: x["schools"]["wabash"]["enrollment"].update(count=866.5), "positive integer"),
    (lambda x: x["schools"]["wabash"]["enrollment"].update(term="Fall 2023"), "must be Fall 2024"),
    (lambda x: x["schools"]["wabash"]["enrollment"].update(source_url="ftp://nces.ed.gov/x"), r"https URL"),
    (lambda x: x["schools"]["depauw"]["enrollment"].update(source_label=" "), "source_label"),
    (lambda x: x["schools"]["depauw"]["enrollment"].update(verified_at="10/29/2026"), "ISO date"),
])
def test_invalid_enrollment_data_is_rejected(mutation, message):
    data = read_endowment()
    mutation(data)
    with pytest.raises(alumni.AlumniError, match=message):
        alumni.validate_endowment(data)


def test_enrollment_term_follows_the_fiscal_year():
    data = read_endowment()
    data["fiscal_year"], data["as_of"] = "FY2026", "2026-06-30"
    with pytest.raises(alumni.AlumniError, match="must be Fall 2025"):
        alumni.validate_endowment(data)
    for item in data["schools"].values():
        item["enrollment"]["term"] = "Fall 2025"
    assert alumni.validate_endowment(data)


def test_the_caveat_says_calculated_and_names_the_basis_wherever_per_student_figures_show():
    page = committed_page()
    text = visible_text(page)
    assert "$516,000" in text
    caveat = ("Calculated by this site, not reported by either school. Both are pooled endowment (donor-restricted "
              "and board-designated funds) at Jun 30, 2025; DePauw’s pledges and perpetual trusts are taken out "
              "because Wabash’s pool leaves them out. Neither is cash a school can spend freely.")
    assert alumni.endowment_caveat(read_endowment()) == caveat
    assert f'<p class="endowment-caveat">{caveat}</p>' in page
    assert ("About even: the higher figure is no more than 5% above the lower ($516,418 and $511,498, "
            "1.0% apart).") in text
    # the scoreboard's own note points at the scope difference
    assert "cover different scopes (see Endowment below)" in text


def test_degree_labels_say_what_is_recorded_and_never_the_vague_graduate():
    people = {p["id"]: p for p in read_data()["people"]}
    assert alumni.degree_label({"degree": "B.A.", "degree_year": 1969}) == "B.A., 1969"
    assert alumni.degree_label({"degree": "Graduate", "degree_year": 1885}) == "Class of 1885"
    assert alumni.degree_label({"degree": "Law department graduate", "degree_year": 1866}) == "Law department graduate, 1866"
    assert alumni.degree_label(people["mike-braun"]) == "B.A., 1976"
    demotte = people["mark-demotte"]
    assert re.search(r"\(18\d\d\)", demotte["degree"])
    assert alumni.degree_label(demotte) == demotte["degree"]          # already names its years
    page = committed_page()
    assert "Graduate (" not in page and "B.A., 1976" in page and "Class of 1955" in page


def test_open_terms_read_present():
    data = read_data()
    open_terms = {(p["id"], c) for p in data["people"] for c, q in p["qualifications"].items() if q.get("present")}
    assert open_terms == {("mike-braun", "governors"), ("jeff-harmening", "fortune-500-ceos"),
                          ("jim-rechtin", "fortune-500-ceos")}
    page = committed_page()
    assert "Governor of Indiana (2025–present)" in page and "U.S. senator from Indiana (2019–2025)" in page
    assert alumni._format_years([2025], True) == "2025–present"
    assert alumni._format_years([1981, 1989, 1993, 2001], True) == "1981–1989, 1993–present"
    assert alumni._format_years([1989, 1993]) == "1989–1993"


def test_present_must_be_a_boolean_on_a_start_year_or_ranges():
    data = read_data()
    braun = next(p for p in data["people"] if p["id"] == "mike-braun")
    braun["qualifications"]["governors"]["present"] = "yes"
    with pytest.raises(alumni.AlumniError, match="present must be true or false"):
        alumni.validate_alumni(data)


def test_fortune_entries_show_the_ranking_year_as_a_ranking_not_a_tenure():
    page = committed_page()
    assert "CEO of Lincoln National Corporation · ranked #199 in the 1996 Fortune 500" in page
    assert "Lincoln National Corporation (1996)" not in page


def test_name_lists_stack_below_600px_while_the_count_tiles_stay_side_by_side():
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    assert re.search(r"\.alumni-schools \{[^}]*grid-template-columns: minmax\(0, 1fr\);", css)
    assert re.search(r"@media \(min-width: 37\.5rem\) \{\s*\.alumni-schools \{ grid-template-columns: repeat\(2", css)
    page = committed_page()
    assert page.count('<div class="alumni-schools">') == len(alumni.visible_categories(read_data()))
    assert "money { overflow-wrap" not in css and "white-space: nowrap" in css


def test_header_subtitle_and_page_heading_match_the_athletics_page_structure():
    page = committed_page()
    assert '<p class="subtitle">DePauw University vs. Wabash College: notable graduates and endowments, side by side.</p>' in page
    assert alumni.SUBTITLE.startswith("DePauw University vs. Wabash College: ")           # the athletics subtitle's wording style
    assert "Verified named graduates and endowment comparison" not in page
    main = page[page.index("<main"):]
    assert main.index('<h2 id="alumni-h">Alumni and endowment</h2>') < main.index('class="scoreboard"')
    assert 'class="category-nav"' not in page and "Alumni categories" not in page


def scoreboard_table(page):
    return page[page.index('<table class="scoreboard">'):page.index("</table>")]


def test_scoreboard_is_a_real_table_with_one_linked_row_per_card_and_endowment_first():
    page = committed_page()
    table = scoreboard_table(page)
    ids = re.findall(r'<tr><th scope="row"><a href="#([^"]+)">', table)
    cards = re.findall(r'<section class="sport alumni-card" id="([^"]+)"', page)
    assert ids[0] == "endowment" and ids[1:] == cards and len(cards) == 10
    for target in ids:
        assert f'id="{target}"' in page
    assert "<caption>" in table and table.count('scope="col"') == 3 and table.count('scope="row"') == 11
    first = re.findall(r"<tr>.*?</tr>", table)[1]
    assert "$516,000" in first and "$511,000" in first


def test_scoreboard_marks_the_larger_count_in_its_school_accent_and_leaves_ties_plain():
    table = scoreboard_table(committed_page())
    senators = re.search(r'<tr><th scope="row"><a href="#senators">.*?</tr>', table).group(0)
    assert 'class="score lead lead-depauw"><strong>8</strong><span class="sr-only"> (higher)</span>' in senators
    assert '<td class="score">3</td>' in senators
    rhodes = re.search(r'<tr><th scope="row"><a href="#rhodes-scholars">.*?</tr>', table).group(0)
    assert 'lead lead-wabash"><strong>9</strong>' in rhodes
    tie = read_data()
    murad = next(p for p in tie["people"] if p["id"] == "ferid-murad")
    tie["people"].append(dict(copy.deepcopy(murad), id="ferid-murad-2", school="wabash"))
    tied = page_for(alumni.validate_alumni(tie), alumni.validate_endowment(read_endowment()))
    row = re.search(r'<tr><th scope="row"><a href="#nobel">.*?</tr>', scoreboard_table(tied)).group(0)
    assert "lead" not in row and row.count('<td class="score">1</td>') == 2


def test_no_overall_alumni_score_or_leads_line_appears():
    text = visible_text(committed_page())
    assert "There is no overall alumni score." in text
    assert not re.search(r"leads in \d+|overall (winner|leader|total)|total graduates|categories led", text, re.I)
    assert "All head-to-head" not in text


def test_count_tiles_use_the_athletics_tile_with_a_plural_aware_label():
    page = committed_page()
    assert ('<div class="tile tile-depauw"><span class="tile-name">DePauw</span><span class="tile-num">8</span>'
            '<span class="tile-label">senators</span></div>') in page
    assert '<span class="tile-num">1</span><span class="tile-label">Nobel laureate</span>' in page
    assert '<span class="tile-num">0</span><span class="tile-label">Nobel laureates</span>' in page
    zeros = sum(1 for c in alumni.counts(read_data()).values() for n in c.values() if n == 0)
    assert zeros == 3 and page.count("No qualifying graduates found in the reviewed sources.") == zeros
    assert "DePauw (" not in page and "Wabash (" not in page
    assert set(alumni.TILE_LABELS) == {c["id"] for c in read_data()["categories"]}


def test_a_category_without_a_tile_label_is_rejected_loudly():
    data = read_data()
    data["categories"][0]["id"] = "new-thing"
    for person in data["people"]:
        person["categories"] = ["new-thing" if c == "nobel" else c for c in person["categories"]]
        person["qualifications"] = {("new-thing" if c == "nobel" else c): q
                                    for c, q in person["qualifications"].items()}
    with pytest.raises(alumni.AlumniError, match="no count-tile label"):
        alumni.validate_alumni(data)


def test_each_category_heading_links_to_its_own_existing_anchor():
    page = committed_page()
    assert '<section class="sport alumni-card" id="senators" aria-labelledby="senators-h">' in page
    assert '<h2><a class="permalink" id="senators-h" href="#senators">U.S. senators</a></h2>' in page
    assert '<h2><a class="permalink" id="endowment-h" href="#endowment">Endowment</a></h2>' in page
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    assert re.search(r"\.sport[^{]*\.overall[^{]*\{ scroll-margin-top: 1rem; \}", css)


def test_every_card_and_the_endowment_card_offer_a_prefilled_correction_form():
    page = committed_page()
    base = "https://github.com/jacksonmote/DePauw-vs-Wabash-web/issues/new?template=alumni-correction.yml"
    assert alumni.REPO_URL == render.REPO_URL
    assert page.count("Suggest a correction</a>") == 12     # ten cards, the endowment card and the footer
    assert f'href="{base}&amp;title=Alumni%20correction%3A%20U.S.%20senators&amp;category=U.S.%20senators"' in page
    assert 'category=Endowment"' in page
    assert alumni.correction_url("Rhodes Scholars") == (
        f"{base}&title=Alumni%20correction%3A%20Rhodes%20Scholars&category=Rhodes%20Scholars")


def test_the_alumni_issue_form_asks_for_the_right_fields_and_nothing_personal():
    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "alumni-correction.yml").read_text(encoding="utf-8")
    for field in ("id: school", "id: category", "id: person", "id: what_is_wrong", "id: source_link"):
        assert field in form
    assert re.search(r"- type: input\s+id: category", form)        # an input, so ?category= prefills it
    assert "someone missing" in form and "This issue will be public" in form
    config = (ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
    assert "blank_issues_enabled: false" in config


def test_the_top_section_no_longer_shows_a_verified_date_and_the_downloads_line_is_gone():
    page = committed_page()
    overview = page[page.index('<section class="overall alumni-overview"'):page.index('<section class="overall endowment"')]
    assert "Verified" not in overview and "Counts show named graduates verified in the reviewed sources." in overview
    main = page[page.index("<main"):page.index("</main>")]
    assert "alumni-download" not in main and "Download the curated records" not in page
    assert "How the athletics numbers work" not in page and "Code and data on GitHub" not in main   # the footer's link only
    assert "Alumni and endowment records use manually reviewed sources" not in page


def test_sitemap_lastmod_for_the_alumni_page_follows_the_newest_verified_date(tmp_path):
    alumni_data, endowment = read_data(), read_endowment()
    alumni_data["verified_at"], endowment["verified_at"] = "2026-11-02", "2026-11-09"
    a, e = tmp_path / "alumni.json", tmp_path / "endowment.json"
    a.write_text(json.dumps(alumni_data), encoding="utf-8")
    e.write_text(json.dumps(endowment), encoding="utf-8")
    out = tmp_path / "site"
    render.build(render.DATA, out, alumni_path=a, endowment_path=e, now=NOW, upcoming_path=tmp_path / "no-upcoming.json")
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://depauwvswabash.com/alumni/</loc><lastmod>2026-11-09</lastmod>" in sitemap


def even_endowment(depauw_amount, wabash_amount=100_000_000, students=100):
    e = copy.deepcopy(read_endowment())
    for key, amount in (("depauw", depauw_amount), ("wabash", wabash_amount)):
        e["schools"][key]["amount_usd"] = amount
        e["schools"][key]["comparable"]["excluded"] = []
        e["schools"][key]["enrollment"]["count"] = students
    return e


def test_about_even_means_within_five_percent_judged_on_exact_figures():
    assert alumni.EVEN_PERCENT == 5
    assert alumni.about_even(read_endowment())                                 # 516,418 against 511,498: 1.0%
    assert alumni.gap_text(read_endowment()) == "1.0%"                         # 0.96%
    assert alumni.about_even(even_endowment(100_000_000))
    assert alumni.about_even(even_endowment(105_000_000))                      # exactly 5%
    assert alumni.gap_text(even_endowment(105_000_000)) == "5.0%"
    assert not alumni.about_even(even_endowment(105_000_001))
    assert alumni.gap_text(even_endowment(105_000_001)) == "5.0%"              # shows 5.0% but is over the line
    assert alumni.about_even(even_endowment(95_238_096)) and not alumni.about_even(even_endowment(95_000_000))
    assert alumni.gap_text(even_endowment(100_050_000)) == "0.1%"              # 0.05% rounds half up
    assert alumni.gap_text(even_endowment(100_049_999)) == "0.0%"
    assert alumni.even_text(even_endowment(105_000_000)) == (
        "the higher figure is no more than 5% above the lower ($1,050,000 and $1,000,000, 5.0% apart).")
    unadjusted = read_endowment()
    for item in unadjusted["schools"].values():
        item["comparable"]["excluded"] = []
    assert not alumni.about_even(unadjusted)                                   # 543,454 against 511,498: 6.2%


def test_when_about_even_no_school_is_marked_higher_anywhere_on_the_page():
    page = committed_page()
    table = scoreboard_table(page)
    endow = re.search(r'<tr><th scope="row"><a href="#endowment">.*?</tr>', table).group(0)
    assert 'about even' in endow and "lead" not in endow and "(higher)" not in endow
    assert '<td class="score">$516,000</td><td class="score">$511,000</td>' in endow
    assert "About even:" in visible_text(page) and "<strong>About even:</strong>" in page
    assert "Rhodes" in table and table.count("(higher)") == 9              # category rows still mark the larger count


def test_when_the_figures_differ_by_more_than_five_percent_the_higher_one_is_marked():
    data = read_endowment()
    data["schools"]["depauw"]["enrollment"]["count"] = 1500              # 660,000 against 511,498
    assert not alumni.about_even(data)
    page = page_for(alumni.validate_alumni(read_data()), alumni.validate_endowment(data))
    endow = re.search(r'<tr><th scope="row"><a href="#endowment">.*?</tr>', scoreboard_table(page)).group(0)
    assert 'lead-depauw"><strong>$660,000' in endow and "about even" not in endow
    assert "About even:" not in visible_text(page) and "neither is marked higher" not in visible_text(page)


@pytest.mark.parametrize("mutation, message", [
    (lambda x: x["schools"]["depauw"].pop("comparable"), "comparable must be an object"),
    (lambda x: x["schools"]["depauw"]["comparable"].update(basis="total"), "comparable.basis must be"),
    (lambda x: x["schools"]["depauw"]["comparable"].update(excluded="none"), "excluded must be a list"),
    (lambda x: x["schools"]["depauw"]["comparable"]["excluded"][0].update(amount_usd=0), "positive integer"),
    (lambda x: x["schools"]["depauw"]["comparable"]["excluded"][0].update(amount_usd=1.5), "positive integer"),
    (lambda x: x["schools"]["depauw"]["comparable"]["excluded"][1].update(label=" "), r"excluded\[1\].label"),
    (lambda x: x["schools"]["depauw"]["comparable"]["excluded"][0].update(amount_usd=2_000_000_000),
     "total less than amount_usd"),
    (lambda x: x["schools"]["wabash"]["comparable"].update(source_note=""), "comparable.source_note"),
    (lambda x: x.pop("comparable_basis"), "comparable_basis"),
])
def test_invalid_comparable_basis_data_is_rejected(mutation, message):
    data = read_endowment()
    mutation(data)
    with pytest.raises(alumni.AlumniError, match=message):
        alumni.validate_endowment(data)


def test_the_adjusted_figure_is_calculated_not_stored():
    raw = json.dumps(read_endowment())
    assert "989973265" not in raw and "516000" not in raw and "516,000" not in raw


# ---------------------------------------------------------------------------------------- the context note

def test_the_context_note_sits_directly_under_the_scoreboard_and_says_what_counts_are_not_adjusted_for():
    page = committed_page()
    note = ("Wabash has always been a men’s college; DePauw has admitted women since 1867 and today enrolls about "
            "twice as many students. Counts are of named graduates and aren’t adjusted for either difference.")
    assert f'</table>\n<p class="alumni-context">{note}</p>\n<p class="alumni-method">' in page
    assert page.count("alumni-context") == 1


def test_about_twice_as_many_is_built_from_the_enrollment_figures():
    endowment = read_endowment()
    assert "about twice as many" in alumni.context_note(endowment)          # 1,917 against 866
    endowment["schools"]["depauw"]["enrollment"]["count"] = 2600
    assert "about 3 times as many" in alumni.context_note(endowment)
    endowment["schools"]["depauw"]["enrollment"]["count"] = 1300
    assert "about 1.5 times as many" in alumni.context_note(endowment)
    endowment["schools"]["depauw"]["enrollment"]["count"] = 900
    assert "about as many" in alumni.context_note(endowment)
    endowment["schools"]["depauw"]["enrollment"]["count"] = 1732
    assert "about twice as many" in alumni.context_note(endowment)


def test_the_note_is_in_the_page_for_changed_data():
    endowment = read_endowment()
    endowment["schools"]["depauw"]["enrollment"]["count"] = 2600
    page = page_for(alumni.validate_alumni(read_data()), alumni.validate_endowment(endowment))
    assert "today enrolls about 3 times as many students" in page and "twice" not in page[:page.index("</table>") + 400]


def test_a_source_that_is_both_the_school_and_the_qualification_source_is_listed_once():
    data = read_data()
    person = next(p for p in data["people"] if p["id"] == "ferid-murad")
    cid = next(iter(person["qualifications"]))
    person["school_source"] = dict(person["qualifications"][cid]["source"])
    html = page_for(alumni.validate_alumni(data), alumni.validate_endowment(read_endowment()))
    url = person["school_source"]["url"]
    item = next(li for li in re.findall(r"<li><strong>.*?</li>", html, re.S) if "Ferid Murad" in li)
    assert item.count(f'href="{url}"') == 1
    other = dict(person["qualifications"][cid]["source"], url="https://example.com/other")
    assert alumni._sources(person["school_source"], other).count("<a ") == 2
    assert alumni._sources(person["school_source"], person["school_source"]).count("<a ") == 1


def test_a_class_year_source_is_optional_validated_and_listed_after_the_degree_source():
    data = read_data()
    person = next(p for p in data["people"] if p["id"] == "ferid-murad")
    assert "class_year_source" not in person and alumni.degree_sources(person) == [person["school_source"]]
    person["class_year_source"] = {"label": "School page for the class year", "url": "https://example.edu/class-year"}
    html = page_for(alumni.validate_alumni(data), alumni.validate_endowment(read_endowment()))
    item = next(li for li in re.findall(r"<li><strong>.*?</li>", html, re.S) if "Ferid Murad" in li)
    degree_at = item.index(f'href="{person["school_source"]["url"]}"')
    year_at = item.index('href="https://example.edu/class-year"')
    award_at = item.index(f'href="{person["qualifications"]["nobel"]["source"]["url"]}"')
    assert degree_at < year_at < award_at
    for broken, message in ((dict(person["class_year_source"], url="http://example.edu/x"), r"https URL"),
                            (dict(person["class_year_source"], label=" "), r"non-empty"),
                            ("https://example.edu/class-year", r"label and url"),
                            (dict(person["school_source"]), r"different page")):
        person["class_year_source"] = broken
        with pytest.raises(alumni.AlumniError, match=message):
            alumni.validate_alumni(data)


def test_a_degree_type_is_shown_only_with_a_source_other_than_a_bare_class_year_list():
    # an entry that shows a degree type must not rest on the page that only lists class years
    for person in read_data()["people"]:
        if person["degree"] != "Graduate":
            assert person["school_source"]["url"] != "https://www.wabash.edu/news/story/3014", person["id"]
        if "class_year_source" in person:
            assert person["class_year_source"]["url"] != person["school_source"]["url"], person["id"]


def test_an_older_fortune_rank_outside_the_first_ten_cites_a_full_list_not_fortune_com():
    # fortune.com's year pages show ranks 1 to 10 to a plain read; ranks from before 2018 cite a full list instead
    for person in read_data()["people"]:
        q = person["qualifications"].get("fortune-500-ceos")
        if q and q["rank"] > 10 and q["ranking_source"]["url"].startswith("https://fortune.com/"):
            assert q["rank_year"] >= 2018, person["id"]


def test_the_higher_count_underline_is_on_the_number_not_the_cell():
    css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    assert re.search(r"^\.scoreboard \.lead strong \{ box-shadow: inset 0 -3px 0 currentColor;", css, re.M)
    assert not re.search(r"^\.scoreboard \.lead \{[^}]*box-shadow", css, re.M)


def test_the_alumni_subtitle_keeps_a_lower_case_letter_after_its_colon():
    """The athletics subtitle is a sentence of its own now ("Every men’s game between DePauw and Wabash, ..."), so
    only the alumni subtitle has a colon to check."""
    after = lambda text: text.split(": ", 1)[1]
    assert after(alumni.SUBTITLE)[0].islower() and ": " not in render.SUBTITLE
    assert render.SUBTITLE == "Every men’s game between DePauw and Wabash, from both schools’ own records."


def test_audit_decisions_of_2026_11_12_hold():
    """Jackson's rulings: staff Pulitzers and special citations count, a territorial Delegate is not a U.S.
    representative, and a managing partner counts as CEO only where a filing gives the CEO title."""
    people = {p["id"]: p for p in read_data()["people"]}
    assert "pulitzer" in people["ben-solomon"]["categories"] and "pulitzer" in people["byron-price"]["categories"]
    assert not any("bennett" in pid for pid in people)
    weddle = people["jim-weddle"]["qualifications"]["fortune-500-ceos"]
    assert "Chief Executive Officer" in weddle["source"]["label"] and weddle["rank_year"] == 2018
    assert people["newton-booth"]["qualifications"]["governors"]["years"] == [1871, 1875]
    rechtin = people["jim-rechtin"]["qualifications"]["fortune-500-ceos"]
    assert rechtin["rank_year"] == 2025 and rechtin["years"][0] == 2024     # became CEO after the 2024 list


def test_fortune_entries_record_a_tenure_not_just_the_ranking_year():
    for p in read_data()["people"]:
        q = p["qualifications"].get("fortune-500-ceos")
        if q and p["id"] != "paul-tippett":                                  # tenure not yet sourced
            assert len(q["years"]) >= 2 and q["years"][0] <= q["rank_year"] <= q["years"][-1], p["id"]
