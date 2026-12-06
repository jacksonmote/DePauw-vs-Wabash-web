"""The review hold, PR 5 of the 2026-11-23 review (findings S3, S8 and S9).

S3: a removal of an old game that the hold already keeps (waiting for review, or rejected) no longer fails the
game-count check on every later run, so it can be approved with "Apply the changes to old games waiting for review"
alone, or rejected with keep_previous. Anything else that shrinks a page still fails without --allow-shrink.
S8 (Jackson's decision 6): a change to only an old game's box score link is not held; a link that changes with
anything else is named in the held change.
S9: text from a school's page or a redirect reaches an issue only inside a code span or an encoded link, and the
data-review issue's hash is read from its last mark.

These run on the October 2026 page fixtures (tests/test_scrape.py), never on the live data/ files.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import linkcheck  # noqa: E402
import mdtext  # noqa: E402
import review  # noqa: E402
import review_issue  # noqa: E402
import scrape  # noqa: E402
from test_review import game, settle  # noqa: E402
from test_scrape import both_dir, fixture_dir  # noqa: E402,F401  (pytest fixtures)

LAX = "mens-lacrosse"
OLDEST, SECOND, NEWEST = "April 2, 2015", "April 6, 2016", "April 4, 2026"   # the page's rows; 2026 is this season


# ---- helpers ----------------------------------------------------------------------------------- #

def lacrosse_without(page_dir: Path, *dates: str) -> None:
    """Drop rows from DePauw's lacrosse page and correct its own summary, so the page still adds up and only the
    game-count check can refuse it. Every lacrosse game in the fixture is a DePauw win."""
    p = page_dir / f"{LAX}.html"
    text = p.read_text(encoding="utf-8")
    for d in dates:
        text, n = re.subn(r'<tr><th scope="row"><span class="hide-on-large">' + re.escape(d) + r"<.*?</tr>", "",
                          text, flags=re.S)
        assert n == 1, d
    games, _, _ = scrape.parse_page(text, base_url="https://depauwtigers.com", opponent_match="wabash")
    wins = len(games)
    home = sum(g.location == "home" for g in games)
    text = re.sub(r'(<h2>Wins</h2><div class="sidearm-opponent-history__item--number">)\d+<', rf"\g<1>{wins}<", text)
    text = re.sub(r"streak W\d+", f"streak W{wins}", text)
    text = re.sub(r"> W\d+</div>", f"> W{wins}</div>", text)
    text = re.sub(r"(<h2>Home Record</h2><div[^>]*>) \d+-0 ", rf"\g<1> {home}-0 ", text)
    text = re.sub(r"(<h2>Away Record</h2><div[^>]*>) \d+-0 ", rf"\g<1> {wins - home}-0 ", text)
    p.write_text(text, encoding="utf-8")
    assert not scrape.validate(*scrape.parse_page(text, base_url="https://depauwtigers.com",
                                                  opponent_match="wabash")[:2])


def run(pages: Path, out: Path, *extra: str) -> int:
    return scrape.main(["--fixtures", str(pages), "--output", str(out / "series.json"),
                        "--upcoming-output", str(out / "upcoming.json"), *extra])


def saved_lacrosse(out: Path) -> list:
    return json.loads((out / "depauw.json").read_text(encoding="utf-8"))["sports"][LAX]["games"]


def pending(out: Path) -> list:
    return json.loads((out / "pending-changes.json").read_text(encoding="utf-8"))["changes"]


def keep_previous(out: Path, old_date: str, score: str) -> None:
    (out / "overrides.json").write_text(json.dumps({"schema_version": 1, "sports": {LAX: {"keep_previous": [
        {"school": "depauw", "old": {"date": old_date, "score": score}, "new": None, "reason": "test"}]}}}),
        encoding="utf-8")


def held_removal(pages: Path, out: Path) -> dict:
    """The 2015 game dropped from the page and its removal held, the way the issue says it happens."""
    assert run(pages, out) == 0
    lacrosse_without(pages, OLDEST)
    assert run(pages, out, "--allow-shrink") == 0
    [e] = pending(out)
    assert (e["kind"], e["old"]["date"], e["new"]) == ("removed", "2015-04-02", None)
    return e


# ---- S3: a held removal ------------------------------------------------------------------------ #

def test_after_a_removal_is_held_an_ordinary_run_passes_and_keeps_holding_it(fixture_dir, tmp_path, capsys):
    e = held_removal(fixture_dir, tmp_path)
    capsys.readouterr()
    assert run(fixture_dir, tmp_path) == 0                                    # no "game count fell" any more
    assert "game count fell" not in capsys.readouterr().err
    assert pending(tmp_path) == [e]
    assert len(saved_lacrosse(tmp_path)) == 12                                # the site still shows the game


def test_approving_a_held_removal_needs_only_the_apply_input(fixture_dir, tmp_path):
    held_removal(fixture_dir, tmp_path)
    assert run(fixture_dir, tmp_path, "--apply-reviewed") == 0                # no --allow-shrink
    assert pending(tmp_path) == []
    games = saved_lacrosse(tmp_path)
    assert len(games) == 11 and "2015-04-02" not in {g["date"] for g in games}


def test_rejecting_a_held_removal_clears_it_and_keeps_the_game(fixture_dir, tmp_path, capsys):
    held_removal(fixture_dir, tmp_path)
    keep_previous(tmp_path, "2015-04-02", "20-4")
    capsys.readouterr()
    assert run(fixture_dir, tmp_path) == 0
    assert "HOLD" not in capsys.readouterr().err
    assert pending(tmp_path) == []
    assert len(saved_lacrosse(tmp_path)) == 12
    # from now on only the ruling covers the missing row (nothing is pending): later runs still pass
    assert run(fixture_dir, tmp_path) == 0
    assert "game count fell" not in capsys.readouterr().err
    assert pending(tmp_path) == [] and len(saved_lacrosse(tmp_path)) == 12


def test_the_first_sighting_of_a_removal_still_needs_allow_shrink(fixture_dir, tmp_path, capsys):
    assert run(fixture_dir, tmp_path) == 0
    lacrosse_without(fixture_dir, OLDEST)
    capsys.readouterr()
    assert run(fixture_dir, tmp_path) == 1
    assert ("game count fell from 12 to 11; rerun with --allow-shrink if that's expected"
            in capsys.readouterr().err)
    assert len(saved_lacrosse(tmp_path)) == 12 and pending(tmp_path) == []


def test_a_second_missing_row_beside_a_held_removal_still_fails(fixture_dir, tmp_path, capsys):
    held_removal(fixture_dir, tmp_path)
    lacrosse_without(fixture_dir, SECOND)
    capsys.readouterr()
    assert run(fixture_dir, tmp_path) == 1
    assert ("game count fell from 12 to 10 (1 removal(s) of old games already held for review or rejected); "
            "rerun with --allow-shrink" in capsys.readouterr().err)
    assert len(saved_lacrosse(tmp_path)) == 12


def test_a_held_removal_whose_game_came_back_excuses_nothing(fixture_dir, tmp_path, capsys):
    """The page puts the 2015 game back and drops 2016 instead: the waiting entry no longer describes the page,
    so it must not cover the new missing row."""
    held_removal(fixture_dir, tmp_path)
    original = Path(__file__).parent / "fixtures" / f"{LAX}.html"
    (fixture_dir / f"{LAX}.html").write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
    lacrosse_without(fixture_dir, SECOND)
    capsys.readouterr()
    assert run(fixture_dir, tmp_path) == 1
    assert "game count fell from 12 to 11; rerun" in capsys.readouterr().err


def test_a_keep_previous_ruling_for_a_current_season_game_excuses_nothing(fixture_dir, tmp_path, capsys):
    """The hold never holds a current-season change, so a removal ruling for one would let the game go: the count
    check must still stop the page."""
    assert run(fixture_dir, tmp_path) == 0
    newest = next(g for g in saved_lacrosse(tmp_path) if g["date"] == "2026-04-04")
    keep_previous(tmp_path, "2026-04-04", review.score_text(newest))
    lacrosse_without(fixture_dir, NEWEST)
    capsys.readouterr()
    assert run(fixture_dir, tmp_path) == 1
    assert "game count fell from 12 to 11; rerun" in capsys.readouterr().err


def test_removals_excused_counts_only_what_settle_would_hold():
    this_year, old_game, other = game("2025-11-15", 41, 20), game("1957-11-16", 37, 6), game("1958-11-15", 7, 0)
    saved = [old_game, other, this_year]
    page = [other, this_year]
    removal = {"kind": "removed", "old": old_game, "new": None}
    entry = review.entry("depauw", "football", removal, "https://x/y", "2026-12-06T00:00:00+00:00", False)

    def excused(old, new, pend=(), rules=()):
        return review.removals_excused("depauw", "football", old, new, 2025, list(pend), list(rules))

    assert excused(saved, page) == 0                                          # not held yet
    assert excused(saved, page, [entry]) == 1                                 # waiting for review
    rule = {"school": "depauw", "old": review.side(old_game), "new": None, "reason": ""}
    assert excused(saved, page, rules=[rule]) == 1                            # rejected
    assert excused(saved, saved, [entry], [rule]) == 0                        # the game is back on the page
    assert excused(page, page, [entry], [rule]) == 0                          # already gone from the saved copy
    assert review.removals_excused("wabash", "football", saved, page, 2025, [entry], []) == 0   # other school
    assert review.removals_excused("depauw", "baseball", saved, page, 2025, [entry], []) == 0   # other sport
    # the same pairing as the hold: an old game edited in place is an edit, never a removal
    assert excused(saved, [game("1957-11-16", 37, 7), other, this_year], [entry], [rule]) == 0


# ---- S8: a link-only change (decision 6) -------------------------------------------------------- #

def test_a_change_to_only_the_box_score_link_of_an_old_game_goes_straight_through_end_to_end(fixture_dir, tmp_path):
    assert run(fixture_dir, tmp_path) == 0
    lax = fixture_dir / f"{LAX}.html"
    lax.write_text(lax.read_text(encoding="utf-8").replace("boxscore.aspx?id=3846&amp;", "boxscore.aspx?id=9846&amp;"),
                   encoding="utf-8")
    assert run(fixture_dir, tmp_path) == 0                                    # no --allow-shrink, no approval
    assert pending(tmp_path) == []
    [g] = [g for g in saved_lacrosse(tmp_path) if g["date"] == "2015-04-02"]
    assert g["boxscore"] == "https://depauwtigers.com/boxscore.aspx?id=9846&path=mlax"


def test_a_link_that_changes_with_the_score_is_held_whole_and_named():
    link, other = "https://depauwtigers.com/boxscore.aspx?id=1957", "https://depauwtigers.com/boxscore.aspx?id=2057"
    this_year = game("2025-11-15", 41, 20)
    old = [game("1957-11-16", 37, 6, boxscore=link), this_year]
    new = [game("1957-11-16", 37, 7, boxscore=other), this_year]
    games, entries, _, _ = settle(old, new)
    assert games == old
    [e] = entries
    assert (e["old"]["boxscore"], e["new"]["boxscore"]) == (link, other)
    assert "(changed: Wabash's score, box score link)" in review.render_body([e])
    games, entries, _, _ = settle(old, new, pending=[e], apply=True)
    assert games == new and entries == []                                     # approving takes the new link too


def test_a_link_only_entry_left_in_the_pending_file_is_dropped():
    link = "https://depauwtigers.com/boxscore.aspx?id=1957"
    this_year = game("2025-11-15", 41, 20)
    old, new = [game("1957-11-16", 37, 6), this_year], [game("1957-11-16", 37, 6, boxscore=link), this_year]
    c = {"kind": "edited", "old": old[0], "new": new[0]}
    stale = review.entry("depauw", "football", c, "https://x/y", "2026-11-01T00:00:00+00:00", False)
    games, entries, _, _ = settle(old, new, pending=[stale])
    assert games == new and entries == []


# ---- S9: other people's text in an issue -------------------------------------------------------- #

HOSTILE = "@octocat [x](https://evil.example) ![i](https://evil.example/i.png) <b>hi</b> `tick` ``two``"


def test_a_code_span_holds_any_text_exactly():
    assert mdtext.code("Greencastle, Ind.") == "`Greencastle, Ind.`"
    assert mdtext.code("a `b` c") == "``a `b` c``"
    assert mdtext.code("``x``") == "``` ``x`` ```"
    assert mdtext.code("`") == "`` ` ``"
    assert mdtext.code("") == "" and mdtext.code(None) == ""
    assert mdtext.code("line\none\r\ttwo‮​ end") == "`line one two end`"
    for text in (HOSTILE, "````", "a\x00b\x1bc", "<!-- data-review-hash: 0123 -->"):
        span = mdtext.code(text)
        fence = re.match(r"`+", span).group()
        inner = span[len(fence):-len(fence)]
        assert span.endswith(fence)
        assert all(len(run) != len(fence) for run in re.findall(r"`+", inner))     # no run that could close it
        assert inner.strip(" ") == mdtext.clean(text)


def test_the_issue_shows_a_schools_text_only_in_code_spans():
    this_year = game("2025-11-15", 41, 20)
    old = [game("1957-11-16", 37, 6), this_year]
    new = [game("1957-11-16", 37, 6, site=HOSTILE, note="see <!-- data-review-hash: 0000000000000000 -->",
                season="1957 @octocat"), this_year]
    [e] = settle(old, new)[1]
    body = review.render_body([e])
    [now] = [l for l in body.splitlines() if l.startswith("  - now: ")]
    span = now[len("  - now: "):]
    fence = re.match(r"`+", span).group()
    assert span.endswith(fence) and len(span) > 2 * len(fence)
    assert "@octocat" in span and "evil.example" in span
    outside = body.replace(span, "")
    for bit in ("@octocat", "evil.example", "<b>", "0000000000000000 -->"):
        assert bit not in outside, bit


def test_the_hash_is_read_from_the_last_mark_so_a_copied_mark_changes_nothing():
    this_year = game("2025-11-15", 41, 20)
    forged = "<!-- data-review-hash: 0000000000000000 -->"
    new = [game("1957-11-16", 37, 6, note=forged), this_year]
    [e] = settle([game("1957-11-16", 37, 6), this_year], new)[1]
    body = review.render_body([e])
    assert forged in body                                                     # still shown, inside a code span
    assert review.body_hash(body) != "0000000000000000"
    assert review.body_hash(body) == re.findall(r"data-review-hash: ([0-9a-f]+) -->", body)[-1]
    # the issue job: an open issue with the forged hash is edited, not taken as up to date
    calls = []

    def gh(*args, stdin=None):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps([{"number": 7, "body": f"old text {forged}\n"}])
        return ""
    assert review_issue.sync([e], False, "", run=gh) == "updated #7"


def test_a_redirect_to_an_address_that_is_not_a_web_page_is_shown_as_code_never_a_link():
    def transport(method, url, timeout):
        return linkcheck.Response(301, {"location": "javascript:alert(1)//@octocat [x](y)"})
    pacer = linkcheck.Pacer(sleep=lambda s: None, clock=lambda: 0.0)
    result = linkcheck.follow("HEAD", "https://a.example/page", transport, pacer)
    out = linkcheck.classify("https://a.example/page", result, retried=False)
    assert out["detail"] == linkcheck.BAD_REDIRECT_DETAIL == "redirects to an address that is not a web page"
    line = linkcheck.link_lines({**out, "url": "https://a.example/page", "used_on": ["/"]})[0]
    assert line == ("- <https://a.example/page>: redirects to an address that is not a web page; "
                    "ended at `javascript:alert(1)//@octocat [x](y)`")


def test_a_web_address_cannot_end_its_link_early():
    assert mdtext.url("https://a.example/x y<z>") == "<https://a.example/x%20y%3Cz%3E>"
    assert mdtext.url("https://a.example/a\nb\x00c‮d") == "<https://a.example/a%0Ab%00c%E2%80%AEd>"
    assert mdtext.url("https://a.example/@octocat") == "<https://a.example/@octocat>"   # a link, so no mention
    assert mdtext.url("mailto:x@example.com") == "`mailto:x@example.com`"
    assert mdtext.url("/relative") == "`/relative`"
