"""Workflow hardening, the rest of PR 6 of the 2026-11-23 review (S7, S12, the `matrix.now` and `$SCOPE` items, and
Jackson's decision 3: a 5-day Dependabot cooldown). S6, the snapshot workflow's main-only guard, is PR #96
(tests/test_snapshot.py).

S7 (decision 4): a hand run of the update workflow on a branch uses main's code; the README says so and the behavior
is unchanged. S12: only the build job's checkout keeps a credential, and the watcher's calls to GitHub's API never
follow a redirect. matrix.now goes in through env, and no workflow puts an expression inside a run: block. $SCOPE:
the gate keeps only sport keys sources.json names, and the Scrape step passes the scope as one argument.
"""

import email.message
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import urllib.response
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gameday  # noqa: E402
import health  # noqa: E402
import watcher  # noqa: E402
from test_gameday import played, sched  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
README = (ROOT / "README.md").read_text(encoding="utf-8")
needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash on PATH")


def flows() -> dict:
    return {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(WORKFLOWS.glob("*.yml"))}


def checkouts():
    for name, flow in flows().items():
        for job_name, job in flow["jobs"].items():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith("actions/checkout@"):
                    yield name, job_name, step


# ---- S12: saved credentials ------------------------------------------------------------------------------- #

def test_only_the_build_jobs_checkout_keeps_its_credential():
    """The build job pushes the data commit, so its checkout keeps the token; no other checkout in any workflow
    does (a data fetch is a read of the public repository and needs none)."""
    kept = [(name, job) for name, job, step in checkouts() if (step.get("with") or {}).get("persist-credentials") is not False]
    assert kept == [("update-and-deploy.yml", "build")]
    found = {(name, job) for name, job, _ in checkouts()}
    for job in ("gate", "watcher-handoff", "issues"):                     # the review's five
        assert ("update-and-deploy.yml", job) in found
    for job in ("gate", "watch"):
        assert ("gameday-watcher.yml", job) in found


def test_the_watcher_never_follows_a_redirect_so_the_token_stays_at_githubs_api(monkeypatch):
    """urllib's own opener repeats the request, Authorization header included, at the redirect's address."""
    seen = []

    class Redirecting(urllib.request.HTTPSHandler):
        def https_open(self, req):
            seen.append((req.get_method(), req.full_url, dict(req.header_items())))
            headers = email.message.Message()
            headers["Location"] = "https://elsewhere.example/repos/o/r/actions/workflows/x/dispatches"
            resp = urllib.response.addinfourl(io.BytesIO(b"{}"), headers, req.full_url, 307)
            resp.msg = "Temporary Redirect"
            return resp
    real = health.no_redirect_opener
    monkeypatch.setattr(watcher, "no_redirect_opener", lambda: real(Redirecting()))
    with pytest.raises(urllib.error.HTTPError) as caught:
        watcher.dispatch("o/r", "TOKEN", watcher.UPDATE_WORKFLOW, {"gameday": "true"})
    assert caught.value.code == 307
    assert [url for _, url, _ in seen] == [f"https://api.github.com/repos/o/r/actions/workflows/{watcher.UPDATE_WORKFLOW}/dispatches"]
    with pytest.raises(urllib.error.HTTPError):
        watcher.active_watchers("o/r", "TOKEN")
    assert all("elsewhere.example" not in url for _, url, _ in seen)
    assert sum("TOKEN" in json.dumps(h) for _, _, h in seen) == len(seen) == 2   # each request once, never re-sent
    monkeypatch.undo()
    assert watcher.no_redirect_opener is health.no_redirect_opener              # the health check's own opener


# ---- matrix.now, and no expression inside a run: block ------------------------------------------------------ #

def test_no_workflow_puts_an_expression_inside_a_run_block():
    """Every value reaches a script through env:, so a later edit that feeds one from an input cannot inject
    shell text. The fake-clock moment was the last one inside a run: block."""
    inside = [(name, job, step.get("name")) for name, flow in flows().items() for job, j in flow["jobs"].items()
              for step in j.get("steps", []) if "${{" in step.get("run", "")]
    assert inside == []
    step = next(s for s in flows()["checks.yml"]["jobs"]["fake-clock"]["steps"] if "pytest" in s.get("run", ""))
    assert step["env"] == {"FAKE_NOW": "${{ matrix.now }}"} and '--fake-now="$FAKE_NOW"' in step["run"]


# ---- the Dependabot cooldown (decision 3) ------------------------------------------------------------------- #

def test_every_dependabot_entry_waits_five_days_after_a_release():
    data = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    entries = data["updates"]
    assert [(e["package-ecosystem"], e["directory"]) for e in entries] == [
        ("pip", "/"), ("github-actions", "/"), ("npm", "/"), ("npm", "/axe")]
    assert all(e["cooldown"] == {"default-days": 5} for e in entries)
    assert "5 days" in README and "`cooldown`" in README


# ---- $SCOPE: the gate and the Scrape step ------------------------------------------------------------------- #

HOSTILE = ("football\nscope=all", "baseball --allow-shrink", "mens-tennis,curling", "::warning::x")


def test_known_sports_keeps_only_the_keys_sources_json_names():
    sports = {"football": 1, "baseball": 2, **{k: 0 for k in HOSTILE}}
    kept, left = gameday.known_sports(sports)
    assert kept == {"football": 1, "baseball": 2} and left == list(HOSTILE)
    names = [s["key"] for s in json.loads((ROOT / "scraper" / "sources.json").read_text(encoding="utf-8"))["sports"]]
    assert gameday.known_sports({k: 0 for k in names}) == ({k: 0 for k in names}, [])


def test_the_gate_writes_and_prints_only_known_sport_keys(tmp_path, monkeypatch, capsys):
    """A key on the data branch with a line break, a space or a comma reaches neither $GITHUB_OUTPUT nor the log's
    plan line; the gate names it, quoted with repr(), on one line of its error output."""
    keys = ("football", *HOSTILE)
    up, series = tmp_path / "upcoming.json", tmp_path / "series.json"
    up.write_text(json.dumps({"schema_version": 1, "sports": {k: {"schedule_url": "x", "games": [sched()]} for k in keys}}))
    series.write_text(json.dumps({"sports": {k: {"name": k, "games": [played("2025-11-15")]} for k in keys}}))
    out = tmp_path.parent / f"{tmp_path.name}-output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    code = gameday.main(["gate", "--event", "workflow_dispatch", "--gameday", "true", "--now", "2026-11-14T14:00:00-05:00",
                         "--upcoming", str(up), "--series", str(series)])
    printed = capsys.readouterr()
    assert code == 0 and out.read_text() == "run=true\nscope=football\n"
    assert printed.out == "run=true scope=football: game-day update: reads football\n"
    [line] = printed.err.splitlines()
    assert line.startswith("gate: left out sport keys") and all(repr(k) in line for k in HOSTILE)


def test_the_gate_stops_when_it_cannot_read_sources_json(tmp_path, monkeypatch, capsys):
    up, series = tmp_path / "upcoming.json", tmp_path / "series.json"
    up.write_text(json.dumps({"schema_version": 1, "sports": {"football": {"schedule_url": "x", "games": [sched()]}}}))
    series.write_text(json.dumps({"sports": {"football": {"name": "Football", "games": []}}}))
    out = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    code = gameday.main(["gate", "--event", "workflow_dispatch", "--gameday", "true", "--now", "2026-11-14T14:00:00-05:00",
                         "--upcoming", str(up), "--series", str(series), "--sources", str(tmp_path / "missing.json")])
    assert code == 1 and out.read_text() == "run=false\nscope=\n" and "could not read" in capsys.readouterr().err


# ---- the watcher's sport keys: the same check (a follow-up to PR #105) ------------------------------------------ #

def hostile_day(tmp_path, monkeypatch, now):
    """A game day whose data files also hold sport keys sources.json does not name, each with a game today."""
    keys = ("football", *HOSTILE)
    up, series = tmp_path / "upcoming.json", tmp_path / "series.json"
    up.write_text(json.dumps({"schema_version": 1, "sports": {k: {"schedule_url": "x", "games": [sched()]} for k in keys}}))
    series.write_text(json.dumps({"sports": {k: {"name": k, "games": [played("2025-11-15")]} for k in keys}}))
    monkeypatch.setattr(gameday, "UPCOMING", up)
    monkeypatch.setattr(gameday, "SERIES", series)
    monkeypatch.setattr(watcher, "now_utc", lambda: watcher.parse_now(now))


def no_hostile_key(text):
    """None of the keys as the data holds them; repr() of the one with a line break is a different text."""
    assert not any(k in text for k in HOSTILE), text


def test_the_watcher_loads_only_known_sports_and_names_the_rest_on_one_line(tmp_path, monkeypatch, capsys):
    hostile_day(tmp_path, monkeypatch, "2026-11-14T14:00")
    _, sports = watcher.load(fetch=False)
    assert list(sports) == ["football"]
    printed = capsys.readouterr()
    [line] = printed.err.splitlines()
    assert printed.out == "" and line.startswith("watcher: left out sport keys in series.json")
    assert all(repr(k) in line for k in HOSTILE)


def test_no_unknown_key_reaches_the_watchers_log_summary_or_relay(tmp_path, monkeypatch, capsys):
    """A whole dry run, from an open window to the relay: the log, the summary and the hand-over name football only."""
    hostile_day(tmp_path, monkeypatch, "2026-11-14T14:00")
    out, page = tmp_path.parent / f"{tmp_path.name}-out.txt", tmp_path.parent / f"{tmp_path.name}-summary.md"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(page))
    args = ["--no-fetch", "--dry-run", "--now", "2026-11-14T14:00"]
    assert watcher.main(["gate", *args]) == 0 and out.read_text() == "watch=true\n"
    assert watcher.main(["watch", *args]) == 0
    log = capsys.readouterr().out
    assert "marked as a relay, handing over football:2026-11-14\n" in log
    assert "- Games watched: football 2026-11-14\n" in page.read_text(encoding="utf-8")
    no_hostile_key(log)
    no_hostile_key(page.read_text(encoding="utf-8"))


def test_a_relay_handed_an_unknown_key_drops_it_and_still_gives_the_other_game_its_final(tmp_path, monkeypatch, capsys):
    hostile_day(tmp_path, monkeypatch, "2026-11-14T17:00")
    data = json.loads(gameday.SERIES.read_text())
    data["sports"]["football"]["games"].append(played("2026-11-14"))                    # the result is in
    gameday.SERIES.write_text(json.dumps(data))
    handed = "curling:2026-11-14,football:2026-11-14,::warning::x:2026-11-14"
    with pytest.raises(ValueError):
        watcher.decode_watched(handed)                                                  # a key cannot hold a colon
    handed = "curling:2026-11-14,football:2026-11-14,baseball --allow-shrink:2026-11-14"
    assert watcher.decode_watched(handed) == {("football", "2026-11-14")}
    err = capsys.readouterr().err
    assert err == ("watcher: left out sport keys in the relay's watched games that scraper/sources.json does not name: "
                   "'baseball --allow-shrink', 'curling'\n")
    started = []
    monkeypatch.setattr(watcher, "dispatch", lambda repo, token, flow, inputs: started.append(flow))
    assert watcher.main(["watch", "--no-fetch", "--relay", "--watched", handed]) == 0
    assert started == ["update-and-deploy.yml"]
    assert "Final updates for: football 2026-11-14\n" in capsys.readouterr().out


def test_every_sport_in_sources_json_round_trips_through_the_relay_input(capsys):
    names = [s["key"] for s in json.loads((ROOT / "scraper" / "sources.json").read_text(encoding="utf-8"))["sports"]]
    games = {(k, "2026-11-14") for k in names}
    assert watcher.decode_watched(watcher.encode_watched(games)) == games and capsys.readouterr().err == ""


def test_the_watcher_never_goes_on_without_sources_json(tmp_path, monkeypatch):
    """In the loop it counts as a failed read: tried again, then the run stops red. Nothing is started unchecked."""
    hostile_day(tmp_path, monkeypatch, "2026-11-14T14:00")
    real = gameday.known_sports
    monkeypatch.setattr(gameday, "known_sports", lambda sports: real(sports, tmp_path / "missing.json"))
    with pytest.raises(OSError):
        watcher.load(fetch=False)
    started = []
    out = watcher.run(watcher.now_utc, lambda s: None, lambda: watcher.load(False), lambda: started.append(1),
                      lambda owed: started.append(2), log=lambda line: None)
    assert out.failed is True and started == []


@pytest.mark.parametrize("text", [None, "{"])
def test_a_relay_that_cannot_read_sources_json_says_so_and_fails(tmp_path, monkeypatch, capsys, text):
    """The message names the file, never the hand-over, which was fine."""
    hostile_day(tmp_path, monkeypatch, "2026-11-14T14:00")
    sources, real = tmp_path / "sources.json", gameday.known_sports
    if text:
        sources.write_text(text)
    monkeypatch.setattr(gameday, "known_sports", lambda sports: real(sports, sources))
    assert watcher.main(["gate", "--no-fetch", "--relay", "--watched", "football:2026-11-14"]) == 1
    err = capsys.readouterr().err
    assert "cannot read scraper/sources.json" in err and "--watched" not in err


def scrape_step() -> dict:
    return next(s for s in flows()["update-and-deploy.yml"]["jobs"]["build"]["steps"] if s.get("name") == "Scrape")


@needs_bash
@pytest.mark.parametrize(("scope", "shrink", "apply", "expected"), [
    ("all", "false", "false", []),
    ("football", "false", "false", ["--only", "football"]),
    ("football,baseball", "true", "true", ["--only", "football,baseball", "--allow-shrink", "--apply-reviewed"]),
    ("football --allow-shrink", "false", "false", ["--only", "football --allow-shrink"]),
    ("a b\nc*", "false", "false", ["--only", "a b\nc*"]),
])
def test_the_scrape_step_passes_the_scope_as_one_argument(tmp_path, scope, shrink, apply, expected):
    """The step's own shell, with `python` replaced by a function that records its arguments one per file."""
    record = tmp_path / "args"
    fake = f'python() {{ shift; i=0; for a in "$@"; do printf "%s" "$a" > "{record.as_posix()}.$i"; i=$((i+1)); done; }}\n'
    result = subprocess.run(["bash", "-e", "-c", fake + scrape_step()["run"]],
                            env={"PATH": os.environ["PATH"], "SCOPE": scope, "ALLOW_SHRINK": shrink,
                                 "APPLY_REVIEWED": apply, "RUNNER_TEMP": str(tmp_path / "rt dir")},
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    got = []
    while (tmp_path / f"args.{len(got)}").exists():
        got.append((tmp_path / f"args.{len(got)}").read_text(encoding="utf-8"))
    assert got == ["--blocked-file", f"{tmp_path / 'rt dir'}/robots-blocked.txt", *expected]


# ---- S7: a hand run on a branch uses main's code (decision 4) ------------------------------------------------ #

def test_the_readme_says_a_branch_run_uses_mains_code_and_the_workflow_still_does():
    """The behavior is unchanged on purpose: every job of the update workflow that checks out code takes main,
    except validate, which takes the run's own ref. The README names the same jobs."""
    jobs = flows()["update-and-deploy.yml"]["jobs"]
    refs = {job: (step.get("with") or {}).get("ref") for name, job, step in checkouts() if name == "update-and-deploy.yml"}
    assert refs == {"gate": "main", "watcher-handoff": "main", "build": "main", "validate": None, "issues": "main"}
    assert set(refs) <= set(jobs)
    para = next(p for p in README.split("\n\n") if p.startswith("**A hand run on a branch uses `main`'s code.**"))
    for job, ref in refs.items():
        assert f"`{job}`" in para, job
    assert "Only `validate` checks out the branch" in para
    assert all(ref == "main" for name, job, step in checkouts() if name == "gameday-watcher.yml"
               for ref in [(step.get("with") or {}).get("ref")])
    assert "watcher's jobs check out `main`" in para
