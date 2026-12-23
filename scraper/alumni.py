"""
The alumni and endowment page (/alumni/): validation of the hand-curated data/alumni.json and
data/endowment.json, the numbers worked out from them, and the page itself.

Nothing here is scraped. The two JSON files are edited by hand and reviewed through pull requests;
render.build validates them on every build (a bad file fails the render instead of publishing half a page).

  validate_alumni / validate_endowment   refuse missing or inconsistent data (ten categories, a source for
                                         every person and award, enrollment for the fall before the fiscal year)
  degree_sources                         the page that states the degree, then the optional class_year_source
                                         (the school's page for the class year, when the first gives no year)
  counts, visible_categories             named graduates per school and category (once per school and category)
  comparable_amount, per_student,        endowment per student on one basis (pooled endowment net assets),
  exact_per_student, about_even,         calculated from the exact integers; "about even" when the higher is
  gap_text, arithmetic_parts,            at most EVEN_PERCENT above the lower; the arithmetic line, the
  endowment_caveat, even_text            caveat and the "about even" line; none of these is stored in the JSON
  scoreboard, context_note, render_page  the scoreboard table, the size and history note under it, and the page
                                         (render.py supplies the head and the shared footer)
  correction_url                         the prefilled link to .github/ISSUE_TEMPLATE/alumni-correction.yml
  howitworks.alumni_content              /how-it-works/alumni/ reads the same functions, so its numbers cannot drift
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote, urlparse

import bars


SCHOOLS = {"depauw": "DePauw", "wabash": "Wabash"}
SUBTITLE = "DePauw University vs. Wabash College: notable graduates and endowments, side by side."


class AlumniError(ValueError):
    """Curated alumni or endowment data is missing or inconsistent."""


def _fail(message):
    raise AlumniError(message)


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        _fail(f"{field} must be a non-empty string")


def _url(value, field):
    _text(value, field)
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname:
        _fail(f"{field} must be an absolute https URL with a host")


def _date(value, field):
    _text(value, field)
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        _fail(f"{field} must be an ISO date (YYYY-MM-DD)")
    if parsed.isoformat() != value:
        _fail(f"{field} must be an ISO date (YYYY-MM-DD)")


def load_json(path: Path, label: str) -> dict:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"cannot read {label} data at {path}: {exc}")
    if not isinstance(value, dict):
        _fail(f"{label} data must be a JSON object")
    if isinstance(value.get("schema_version"), bool) or value.get("schema_version") != 1:
        _fail(f"{label} data must use schema_version 1")
    return value


def validate_alumni(data: dict) -> dict:
    if isinstance(data.get("schema_version"), bool) or data.get("schema_version") != 1:
        _fail("alumni data must use schema_version 1")
    _date(data.get("verified_at"), "alumni.verified_at")
    _text(data.get("methodology"), "alumni.methodology")
    categories = data.get("categories")
    if not isinstance(categories, list) or len(categories) != 10:
        _fail("alumni.categories must contain all ten researched categories")
    by_id = {}
    for category in categories:
        if not isinstance(category, dict):
            _fail("each alumni category must be an object")
        cid = category.get("id")
        if not isinstance(cid, str) or not cid or cid in by_id:
            _fail(f"invalid or duplicate alumni category id: {cid!r}")
        _text(category.get("name"), f"category {cid}.name")
        _text(category.get("definition"), f"category {cid}.definition")
        if cid not in TILE_LABELS:
            _fail(f"category {cid} has no count-tile label; add it to TILE_LABELS in alumni.py")
        reviews = category.get("review")
        if not isinstance(reviews, dict) or set(reviews) != set(SCHOOLS):
            _fail(f"category {cid}.review must document both schools")
        for school, review in reviews.items():
            if not isinstance(review, dict):
                _fail(f"category {cid}.review.{school} must be an object")
            _text(review.get("notes"), f"category {cid}.review.{school}.notes")
            sources = review.get("sources")
            if not isinstance(sources, list) or not sources:
                _fail(f"category {cid}.review.{school}.sources must be a non-empty list")
            for i, source in enumerate(sources):
                if not isinstance(source, dict):
                    _fail(f"category {cid}.review.{school}.sources[{i}] must be an object")
                _text(source.get("label"), f"category {cid}.review.{school}.sources[{i}].label")
                _url(source.get("url"), f"category {cid}.review.{school}.sources[{i}].url")
        by_id[cid] = category

    people = data.get("people")
    if not isinstance(people, list):
        _fail("alumni.people must be a list")
    ids, memberships = set(), set()
    for person in people:
        if not isinstance(person, dict):
            _fail("each alumni person must be an object")
        pid = person.get("id")
        if not isinstance(pid, str) or not pid or pid in ids:
            _fail(f"invalid or duplicate alumni person id: {pid!r}")
        ids.add(pid)
        _text(person.get("name"), f"person {pid}.name")
        school = person.get("school")
        if school not in SCHOOLS:
            _fail(f"person {pid} has invalid school {school!r}")
        _text(person.get("degree"), f"person {pid}.degree")
        year = person.get("degree_year")
        if isinstance(year, bool) or not isinstance(year, int) or not 1700 <= year <= 2100:
            _fail(f"person {pid}.degree_year must be a valid earned-degree year")
        # school_source states the earned degree. class_year_source is optional: the school's page for the
        # class year, only when the degree source gives no year (and never the same page twice).
        for field in ("school_source", "class_year_source"):
            if field == "class_year_source" and field not in person:
                continue
            source = person.get(field)
            if not isinstance(source, dict):
                _fail(f"person {pid}.{field} must have label and url")
            _text(source.get("label"), f"person {pid}.{field}.label")
            _url(source.get("url"), f"person {pid}.{field}.url")
        if person.get("class_year_source", {}).get("url") == person["school_source"]["url"]:
            _fail(f"person {pid}.class_year_source must be a different page from school_source")
        cats = person.get("categories")
        if not isinstance(cats, list) or not cats:
            _fail(f"person {pid}.categories must be non-empty")
        if len(cats) != len(set(cats)):
            _fail(f"person {pid} has duplicate category membership")
        for cid in cats:
            if cid not in by_id:
                _fail(f"person {pid} references unknown category {cid!r}")
            membership = (pid, cid)
            if membership in memberships:
                _fail(f"duplicate alumni membership {membership}")
            memberships.add(membership)
        qualifications = person.get("qualifications")
        if not isinstance(qualifications, dict) or set(qualifications) != set(cats):
            _fail(f"person {pid}.qualifications must document each category membership exactly once")
        for cid, qualification in qualifications.items():
            if not isinstance(qualification, dict):
                _fail(f"person {pid}.qualifications.{cid} must be an object")
            _text(qualification.get("achievement"), f"person {pid}.qualifications.{cid}.achievement")
            years = qualification.get("years")
            if (not isinstance(years, list) or not years or (len(years) > 2 and len(years) % 2 != 0) or any(isinstance(y, bool) or not isinstance(y, int)
                    or not 1700 <= y <= 2100 for y in years)):
                _fail(f"person {pid}.qualifications.{cid}.years must contain qualifying years")
            intervals = [(years[0], years[0])] if len(years) == 1 else [
                (years[i], years[i + 1]) for i in range(0, len(years), 2)
            ]
            if any(start > end for start, end in intervals) or any(
                intervals[i][0] <= intervals[i - 1][1] for i in range(1, len(intervals))
            ):
                _fail(f"person {pid}.qualifications.{cid}.years must use ordered, non-overlapping ranges")
            present = qualification.get("present", False)
            if not isinstance(present, bool):
                _fail(f"person {pid}.qualifications.{cid}.present must be true or false")
            if present and (len(years) > 1 and len(years) % 2):
                _fail(f"person {pid}.qualifications.{cid}.present needs a start year or ordered year ranges")
            source = qualification.get("source")
            if not isinstance(source, dict):
                _fail(f"person {pid}.qualifications.{cid}.source must have label and url")
            _text(source.get("label"), f"person {pid}.qualifications.{cid}.source.label")
            _url(source.get("url"), f"person {pid}.qualifications.{cid}.source.url")
            if cid == "fortune-500-ceos":
                _text(qualification.get("company"), f"person {pid}.qualifications.{cid}.company")
                rank_year = qualification.get("rank_year")
                if isinstance(rank_year, bool) or not isinstance(rank_year, int) or not 1955 <= rank_year <= 2100:
                    _fail(f"person {pid}.qualifications.{cid}.rank_year must name a U.S. Fortune 500 ranking year")
                rank = qualification.get("rank")
                if isinstance(rank, bool) or not isinstance(rank, int) or not 1 <= rank <= 500:
                    _fail(f"person {pid}.qualifications.{cid}.rank must be between 1 and 500")
                if not any(start <= rank_year <= end for start, end in intervals):
                    _fail(f"person {pid}.qualifications.{cid}.ranking year must overlap the CEO tenure")
                ranking = qualification.get("ranking_source")
                if not isinstance(ranking, dict):
                    _fail(f"person {pid}.qualifications.{cid}.ranking_source must have label and url")
                _text(ranking.get("label"), f"person {pid}.qualifications.{cid}.ranking_source.label")
                _url(ranking.get("url"), f"person {pid}.qualifications.{cid}.ranking_source.url")
    return data


def validate_endowment(data: dict) -> dict:
    _date(data.get("verified_at"), "endowment.verified_at")
    _date(data.get("as_of"), "endowment.as_of")
    _text(data.get("fiscal_year"), "endowment.fiscal_year")
    year = data["fiscal_year"]
    if not year.startswith("FY") or not year[2:].isdigit() or len(year) != 6:
        _fail("endowment.fiscal_year must use FYyyyy format")
    if data["as_of"] != f"{year[2:]}-06-30":
        _fail("endowment.as_of must match the fiscal-year end date")
    _text(data.get("basis"), "endowment.basis")
    if not isinstance(data.get("explanation"), str) or not data["explanation"].strip():
        _fail("endowment.explanation must be a non-empty string")
    schools = data.get("schools")
    if not isinstance(schools, dict) or set(schools) != set(SCHOOLS):
        _fail("endowment.schools must contain exactly depauw and wabash")
    for key, item in schools.items():
        if not isinstance(item, dict):
            _fail(f"endowment.schools.{key} must be an object")
        amount = item.get("amount_usd")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            _fail(f"endowment.schools.{key}.amount_usd must be a non-negative integer USD amount")
        for field in ("source_label", "source_note"):
            _text(item.get(field), f"endowment.schools.{key}.{field}")
        _url(item.get("source_url"), f"endowment.schools.{key}.source_url")
        note = item.get("note")
        if not isinstance(note, str) or not re.fullmatch(r"Note [1-9]\d*", note):
            _fail(f"endowment.schools.{key}.note must read like 'Note 12' (the note the amount is in)")
        if not item["source_note"].startswith(f"{note},"):
            _fail(f"endowment.schools.{key}.source_note must start with its note ({note!r})")
        comparable = item.get("comparable")
        if not isinstance(comparable, dict):
            _fail(f"endowment.schools.{key}.comparable must be an object")
        _text(data.get("comparable_basis"), "endowment.comparable_basis")
        if not data["comparable_basis"].endswith(" net assets"):
            _fail("endowment.comparable_basis must end with ' net assets'")
        _text(data.get("basis_detail"), "endowment.basis_detail")
        if comparable.get("basis") != data["comparable_basis"]:
            _fail(f"endowment.schools.{key}.comparable.basis must be {data['comparable_basis']!r}")
        _text(comparable.get("source_note"), f"endowment.schools.{key}.comparable.source_note")
        excluded = comparable.get("excluded")
        if not isinstance(excluded, list):
            _fail(f"endowment.schools.{key}.comparable.excluded must be a list")
        for i, part in enumerate(excluded):
            if not isinstance(part, dict):
                _fail(f"endowment.schools.{key}.comparable.excluded[{i}] must be an object")
            _text(part.get("label"), f"endowment.schools.{key}.comparable.excluded[{i}].label")
            _text(part.get("short_label"), f"endowment.schools.{key}.comparable.excluded[{i}].short_label")
            part_amount = part.get("amount_usd")
            if isinstance(part_amount, bool) or not isinstance(part_amount, int) or part_amount <= 0:
                _fail(f"endowment.schools.{key}.comparable.excluded[{i}].amount_usd must be a positive integer")
        if sum(part["amount_usd"] for part in excluded) >= amount:
            _fail(f"endowment.schools.{key}.comparable.excluded must total less than amount_usd")
        enrolled = item.get("enrollment")
        if not isinstance(enrolled, dict):
            _fail(f"endowment.schools.{key}.enrollment must be an object")
        count = enrolled.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
            _fail(f"endowment.schools.{key}.enrollment.count must be a positive integer")
        # the endowment is as of June 30 of the fiscal year, so the matching academic year began the fall before
        if enrolled.get("term") != f"Fall {int(year[2:]) - 1}":
            _fail(f"endowment.schools.{key}.enrollment.term must be Fall {int(year[2:]) - 1} "
                  f"to match {year}")
        _text(enrolled.get("measure"), f"endowment.schools.{key}.enrollment.measure")
        _text(enrolled.get("source_label"), f"endowment.schools.{key}.enrollment.source_label")
        _url(enrolled.get("source_url"), f"endowment.schools.{key}.enrollment.source_url")
        _date(enrolled.get("verified_at"), f"endowment.schools.{key}.enrollment.verified_at")
    return data


EVEN_PERCENT = 5      # "about even" when the higher per-student figure is at most this % above the lower one


def comparable_amount(item: dict) -> int:
    """The endowment on the common basis: the reported amount minus anything the other school's statements
    do not include (DePauw: pledges receivable and perpetual trusts). Calculated here, never stored."""
    return item["amount_usd"] - sum(part["amount_usd"] for part in item["comparable"]["excluded"])


def per_student(endowment: dict) -> dict:
    """{"depauw": 516000, "wabash": 511000}: comparable endowment divided by headcount, to the nearest $1,000,
    half up. Integer arithmetic from the exact amounts, never from a rounded figure. Never stored."""
    result = {}
    for school, item in endowment["schools"].items():
        amount, students = comparable_amount(item), item["enrollment"]["count"]
        result[school] = (2 * amount + 1000 * students) // (2000 * students) * 1000
    return result


def exact_per_student(item: dict) -> int:
    """The per-student figure to the nearest whole dollar, half up (516418 for DePauw's 516,417.98), for the
    arithmetic line. Never stored."""
    amount, students = comparable_amount(item), item["enrollment"]["count"]
    return (2 * amount + students) // (2 * students)


def _exact(endowment: dict) -> list:
    return sorted(Fraction(comparable_amount(i), i["enrollment"]["count"]) for i in endowment["schools"].values())


def about_even(endowment: dict) -> bool:
    """True when the higher per-student figure is no more than EVEN_PERCENT above the lower one (exactly
    EVEN_PERCENT counts as even). Judged on the exact quotients, not the rounded figures, and no school is
    marked higher when it holds."""
    exact = _exact(endowment)
    return (exact[-1] - exact[0]) * 100 <= EVEN_PERCENT * exact[0]


def gap_text(endowment: dict) -> str:
    """"1.0%": how far the higher per-student figure is above the lower one, from the exact quotients, to one
    decimal, half up."""
    exact = _exact(endowment)
    tenths = (exact[-1] / exact[0] - 1) * 1000
    whole = (2 * tenths.numerator + tenths.denominator) // (2 * tenths.denominator)
    return f"{whole // 10}.{whole % 10}%"


def counts(data: dict) -> dict:
    result = {c["id"]: {school: 0 for school in SCHOOLS} for c in data["categories"]}
    seen = {cid: {school: set() for school in SCHOOLS} for cid in result}
    for person in data["people"]:
        for cid in person["categories"]:
            seen[cid][person["school"]].add(person["id"])
    for cid, school_counts in seen.items():
        for school, ids in school_counts.items():
            result[cid][school] = len(ids)
    return result


def visible_categories(data: dict) -> list:
    counts_by_id = counts(data)
    return [c for c in data["categories"] if any(counts_by_id[c["id"]].values())]


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_date(iso: str) -> str:
    """"Oct 29, 2026": the same style as the athletics page (render.fmt_date; a test keeps them equal).
    The JSON keeps ISO dates; they never show in the page text."""
    d = dt.date.fromisoformat(iso)
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def _and(items: list) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + (", and " if len(items) > 2 else " and ") + items[-1]


def arithmetic_parts(item: dict, per: int) -> list:
    """The steps from the audited amount to the headline, as pieces the card keeps whole when the line wraps:
    ["$1,041,801,089 total", "− $38,817,699 pledges", "− $13,010,125 perpetual trusts", "= $989,973,265",
    "÷ 1,917 students", "= $516,418,", "rounded to $516,000"]. A school with nothing taken out starts at its
    amount. Every number is read from the data or worked out from it."""
    excluded = item["comparable"]["excluded"]
    parts = []
    if excluded:
        parts.append(f'${item["amount_usd"]:,} total')
        parts += [f'− ${p["amount_usd"]:,} {p["short_label"]}' for p in excluded]
        parts.append(f"= ${comparable_amount(item):,}")
    else:
        parts.append(f"${comparable_amount(item):,}")
    return parts + [f'÷ {item["enrollment"]["count"]:,} students', f"= ${exact_per_student(item):,},",
                    f"rounded to ${per:,}"]


def endowment_caveat(endowment: dict) -> str:
    """The scope caveat under the endowment card: the figure is calculated, both are on one basis, and what is
    taken out of which school's total and why."""
    schools = endowment["schools"]
    adjusted = [(SCHOOLS[k], i["comparable"]["excluded"]) for k, i in schools.items() if i["comparable"]["excluded"]]
    plain = [SCHOOLS[k] for k, i in schools.items() if not i["comparable"]["excluded"]]
    basis = endowment["comparable_basis"].removesuffix(" net assets")
    text = (f"Calculated by this site, not reported by either school. Both are {basis} "
            f"({endowment['basis_detail']}) at {fmt_date(endowment['as_of'])}")
    if adjusted and plain:
        owners = _and([f"{name}’s" for name in plain])
        text += "; " + "; ".join(
            f"{name}’s {_and([p['short_label'] for p in parts])} are taken out because {owners} pool leaves them out"
            for name, parts in adjusted)
    return text + ". Neither is cash a school can spend freely."


def even_text(endowment: dict) -> str:
    """The "about even" line's text: "the higher figure is no more than 5% above the lower ($516,418 and
    $511,498, 1.0% apart).\""""
    figures = _and([f"${exact_per_student(i):,}" for i in endowment["schools"].values()])
    return (f"the higher figure is no more than {EVEN_PERCENT}% above the lower ({figures}, "
            f"{gap_text(endowment)} apart).")


def degree_label(person: dict) -> str:
    """"B.A., 1969" when the degree is recorded, "Class of 1885" when only the year is known. A degree
    text that already names its years ("Literary department (1853), law department (1855)") is not repeated."""
    degree, year = person["degree"].strip(), person["degree_year"]
    if degree.lower() == "graduate":
        return f"Class of {year}"
    if re.search(r"\b(1[7-9]|20)\d\d\b", degree):
        return degree
    return f"{degree}, {year}"


def degree_sources(person: dict) -> list:
    """The source that states the degree, then the class-year source when the entry has one."""
    return [person["school_source"]] + ([person["class_year_source"]] if "class_year_source" in person else [])


def _esc(value):
    return html.escape(str(value), quote=True)


def _sources(*sources):
    """Source links joined with ' · ', each URL once: a school source and a qualification source that point at the
    same page show a single link (the first label)."""
    seen, links = set(), []
    for source in sources:
        if source["url"] not in seen:
            seen.add(source["url"])
            links.append(_source(source))
    return " · ".join(links)


def _source(source):
    return f'<a href="{_esc(source["url"])}">{_esc(source["label"])}</a>'


REPO_URL = "https://github.com/jacksonmote/DePauw-vs-Wabash-web"     # a test keeps this equal to render.REPO_URL

# What a count tile calls one and many of each category's graduates. A new category must be added here.
TILE_LABELS = {
    "nobel": ("Nobel laureate", "Nobel laureates"),
    "vice-presidents": ("vice president", "vice presidents"),
    "senators": ("senator", "senators"),
    "representatives": ("representative", "representatives"),
    "governors": ("governor", "governors"),
    "fortune-500-ceos": ("Fortune 500 CEO", "Fortune 500 CEOs"),
    "pulitzer": ("Pulitzer winner", "Pulitzer winners"),
    "rhodes-scholars": ("Rhodes Scholar", "Rhodes Scholars"),
    "astronauts": ("astronaut", "astronauts"),
    "academy-awards": ("Academy Award winner", "Academy Award winners"),
}


def tile_label(cid: str, count: int) -> str:
    one, many = TILE_LABELS[cid]
    return one if count == 1 else many


def correction_url(category: str | None = None, repo_url: str = REPO_URL) -> str:
    """Opens the alumni-correction issue form, with the category filled in when the link comes from a card."""
    url = f"{repo_url}/issues/new?template=alumni-correction.yml"
    if category:
        url += f"&title={quote('Alumni correction: ' + category)}&category={quote(category)}"
    return url


def _tile(cls: str, name: str, number: str, label: str) -> str:
    return (f'<div class="tile {cls}"><span class="tile-name">{_esc(name)}</span>'
            f'<span class="tile-num">{_esc(number)}</span><span class="tile-label">{_esc(label)}</span></div>')


def _heading(anchor: str, text: str) -> str:
    """The heading text is the link to its own section, like the athletics cards."""
    return f'<h2><a class="permalink" id="{_esc(anchor)}-h" href="#{_esc(anchor)}">{_esc(text)}</a></h2>'


def _score_cell(school: str, text: str, lead: bool) -> str:
    if lead:
        return (f'<td class="score lead lead-{school}"><strong>{_esc(text)}</strong>'
                f'<span class="sr-only"> (higher)</span></td>')
    return f'<td class="score">{_esc(text)}</td>'


# DePauw's first women graduates came in 1867, and Wabash has always been all-male: history, not data that changes.
WOMEN_ADMITTED_YEAR = 1867


def size_phrase(depauw: int, wabash: int) -> str:
    """How much larger DePauw's enrollment is, in words, from the two headcounts ("about twice as many")."""
    ratio = depauw / wabash
    whole = round(ratio)
    if whole >= 2 and abs(ratio - whole) / whole <= 0.15:
        return "about twice as many" if whole == 2 else f"about {whole} times as many"
    if ratio >= 1.15:
        return f"about {ratio:.1f} times as many"
    return "about as many" if ratio >= 0.85 else "fewer"


def context_note(endowment: dict) -> str:
    """The sentence under the scoreboard: the two differences the counts do not adjust for."""
    d, w = (endowment["schools"][k]["enrollment"]["count"] for k in ("depauw", "wabash"))
    return (f"Wabash has always been a men’s college; DePauw has admitted women since {WOMEN_ADMITTED_YEAR} and "
            f"today enrolls {size_phrase(d, w)} students. Counts are of named graduates and aren’t adjusted "
            f"for either difference.")


def scoreboard(categories: list, counts_by_id: dict, per: dict, even: bool = False) -> str:
    """One row per category: the two counts, the larger one marked in its school's accent (and in bold, and
    for screen readers), ties plain. The endowment per student comes first. There is deliberately no total."""
    rows = []

    def row(href, name, depauw, wabash, shown, even=False):
        lead = None if even else "depauw" if depauw > wabash else "wabash" if wabash > depauw else None
        note = ' <span class="even-note">about even</span>' if even else ""
        # a proportional bar under the name; none for an empty category, and none when the figures are "about
        # even", because a bar would show a difference the page says is not one
        bar = bars.record_bar(depauw, 0, wabash, "rbar-sm") if (depauw or wabash) and not even else ""
        rows.append(f'<tr><th scope="row"><a href="#{_esc(href)}">{_esc(name)}</a>{note}{bar}</th>'
                    f'{_score_cell("depauw", shown[0], lead == "depauw")}'
                    f'{_score_cell("wabash", shown[1], lead == "wabash")}</tr>')

    row("endowment", "Endowment per student", per["depauw"], per["wabash"],
        (f'${per["depauw"]:,}', f'${per["wabash"]:,}'), even)
    for category in categories:
        c = counts_by_id[category["id"]]
        row(category["id"], category["name"], c["depauw"], c["wabash"], (str(c["depauw"]), str(c["wabash"])))
    return ('<table class="scoreboard"><caption>Named graduates by category, and endowment per student</caption>'
            '<thead><tr><th scope="col">Category</th><th scope="col">DePauw</th><th scope="col">Wabash</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def render_page(data: dict, endowment: dict, *, head_html: str, footer_html: str,
                repo_url: str = REPO_URL, title_html: str = "<h1>DePauw vs. Wabash</h1>",
                header_html: str | None = None) -> str:
    """The page. head_html, footer_html and title_html come from render.py, so the head, the footer and the
    title (the same one the home page has) are the same functions every other page uses."""
    counts_by_id = counts(data)
    categories = visible_categories(data)
    per = per_student(endowment)
    even = about_even(endowment)
    cards = []
    for category in categories:
        cid = category["id"]
        members = [p for p in data["people"] if cid in p["categories"]]
        schools_html, tiles_html = [], []
        for school, label in SCHOOLS.items():
            people = [p for p in members if p["school"] == school]
            count = counts_by_id[cid][school]
            if people:
                rows = []
                for p in people:
                    q = p["qualifications"][cid]
                    extra = []
                    if cid == "fortune-500-ceos":
                        # the year is the Fortune ranking year, not a tenure, so say so
                        what = f'{_esc(q["achievement"])} · ranked #{q["rank"]} in the {q["rank_year"]} Fortune 500'
                        extra = [q["ranking_source"]]
                    else:
                        years = (", ".join(str(year) for year in q["years"]) if cid == "astronauts"
                                 else _format_years(q["years"], q.get("present", False)))
                        what = f'{_esc(q["achievement"])} ({years})'
                    rows.append(
                        f'<li><strong>{_esc(p["name"])}</strong> · {_esc(degree_label(p))}'
                        f'<br>{what}'
                        f'<br>Sources: {_sources(*degree_sources(p), q["source"], *extra)}</li>')
                details = f'<details><summary>Names and sources</summary><ul>{"".join(rows)}</ul></details>'
            else:
                details = '<p class="alumni-zero">No qualifying graduates found in the reviewed sources.</p>'
            schools_html.append(f'<div class="alumni-school alumni-school-{school}"><h3 class="alumni-school-name">{label}</h3>{details}</div>')
            tiles_html.append(_tile(f"tile-{school}", label, str(count), tile_label(cid, count)))
        both = [counts_by_id[cid][school] for school in SCHOOLS]
        count_bar = bars.record_bar(both[0], 0, both[1]) if any(both) else ""
        cards.append(f'<section class="sport alumni-card" id="{_esc(cid)}" aria-labelledby="{_esc(cid)}-h">'
                     f'{_heading(cid, category["name"])}'
                     f'<p>{_esc(category["definition"])}</p><div class="tiles">{"".join(tiles_html)}</div>{count_bar}'
                     f'<div class="alumni-schools">{"".join(schools_html)}</div>'
                     f'<p class="alumni-report"><a href="{_esc(correction_url(category["name"], repo_url))}" '
                     f'aria-label="Suggest a correction: {_esc(category["name"])}">Suggest a correction</a></p></section>')
    endow_cards = []
    for key, label in SCHOOLS.items():
        item = endowment["schools"][key]
        enrolled = item["enrollment"]
        # an operator stays with its number ("− $13,010,125"), but the words after it may wrap in a narrow tile
        steps = " ".join(
            f'<span class="nowrap">{_esc(m.group(1))}</span>{_esc(m.group(2))}'
            for m in (re.fullmatch(r"((?:[−=÷] )?\S+)(.*)", part) for part in arithmetic_parts(item, per[key])))
        endow_cards.append(
            f'<div class="tile tile-{key} endowment-value"><h3 class="tile-name">{label}</h3>'
            f'<p class="tile-num money">${per[key]:,}</p><p class="tile-label">endowment per student, calculated</p>'
            f'<p class="money-line">{steps}</p>'
            f'<p class="money-line">Endowment: <a href="{_esc(item["source_url"])}">'
            f'{_esc(endowment["fiscal_year"])} audited statements, {_esc(item["note"])}</a> · '
            f'Enrollment: <a href="{_esc(enrolled["source_url"])}">College Navigator (IPEDS), '
            f'{_esc(enrolled["term"].lower())}</a></p></div>')
    return "\n".join([
        head_html, '<body>',
        header_html if header_html is not None else
        f'<header class="site-header"><div class="wrap">{title_html}<p class="subtitle">{_esc(SUBTITLE)}</p></div></header>',
        '<main class="wrap alumni-main" id="main">',
        '<section class="overall alumni-overview" aria-labelledby="alumni-h">',
        '<h2 id="alumni-h">Alumni and endowment</h2>',
        '<p class="alumni-lede">Named graduates in award and public-service categories, and endowment per student, '
        'for DePauw and Wabash.</p>',
        scoreboard(categories, counts_by_id, per, even),
        f'<p class="alumni-context">{_esc(context_note(endowment))}</p>',
        f'<p class="alumni-method">Counts show named graduates verified in the reviewed sources. '
        f'Endowment per student: audited '
        f'{_esc(endowment["fiscal_year"])} endowment divided by {_esc(next(iter(endowment["schools"].values()))["enrollment"]["term"].lower())} '
        f'headcount; the two schools’ endowment figures cover different scopes (see Endowment below).</p>',
        '<details class="alumni-method-details"><summary>Who counts and how sources were reviewed</summary>'
        f'<p>{_esc(data["methodology"])} A person may appear in more than one category; each person counts once per school and category. There is no overall alumni score.</p></details>',
        '</section>',
        f'<section class="overall endowment" id="endowment" aria-labelledby="endowment-h">{_heading("endowment", "Endowment")}'
        f'<p>Audited {_esc(endowment["fiscal_year"])} figures as of {_esc(fmt_date(endowment["as_of"]))}; reported accounting scopes differ.</p>'
        f'<div class="tiles endowment-values">{"".join(endow_cards)}</div>'
        + ('' if even else bars.record_bar(per["depauw"], 0, per["wabash"]))
        + (f'<p class="endowment-even"><strong>About even:</strong> {_esc(even_text(endowment))}</p>'
           if even else '') +
        f'<p class="endowment-caveat">{_esc(endowment_caveat(endowment))}</p>'
        f'<p class="alumni-report"><a href="{_esc(correction_url("Endowment", repo_url))}" '
        f'aria-label="Suggest a correction: Endowment">Suggest a correction</a></p>'
        f'<p>Endowment and enrollment figures verified {_esc(fmt_date(endowment["verified_at"]))}.</p></section>',
        *cards,
        '</main>', footer_html,
        '</body>', '</html>', ''])


def _format_years(years: list[int], present: bool = False) -> str:
    """"2025", "1989–1993", "1981–1989, 1993–1995"; with present, the open term reads "2025–present"."""
    if len(years) == 1:
        return f"{years[0]}–present" if present else str(years[0])
    pairs = [f"{years[i]}–{years[i + 1]}" for i in range(0, len(years), 2)]
    if present:
        pairs[-1] = f"{years[-2]}–present"
    return ", ".join(pairs)
