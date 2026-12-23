"""Tests run against a small fake monorepo built in tmp_path: no network, no models, no siblings."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from llm_prr import adapters as A
from llm_prr.cli import main
from llm_prr.review import SpecError, load_spec, run_review, write_outputs

SLO = """\
apiVersion: openslo/v1
kind: SLO
metadata: {name: svc-availability}
spec: {indicator: {ratioMetric: {bad: x, total: y}}}
---
apiVersion: openslo/v1
kind: SLO
metadata: {name: svc-ttft}
spec: {indicator: {latencyMetric: {histogram: h, threshold: 1}}}
"""

REPORT = """\
# Gameday: {name} - {verdict}

| Alert | Pending | Firing | Notified | TTD (budget) | TTR (budget) | Result |
| ----- | ------- | ------ | -------- | ------------ | ------------ | ------ |
| `SLOErrorBudgetBurnPage{{slo="svc-availability"}}` | +5s | +20s | +20s | {ttd} (90s) | 30s (120s) | {result} |
| `SLOErrorBudgetBurnPage{{slo="svc-ttft"}}` (must stay quiet) | - | - | - | - (watched 90s) | - | pass: stayed quiet |

## Load
"""

RULES = """\
groups:
- name: g
  rules:
  - record: r
    expr: vector(1)
  - alert: Page
    expr: vector(1)
    labels: {{severity: page}}
    annotations: {annotations}
  - alert: Ticket
    expr: vector(1)
    labels: {{severity: ticket}}
"""


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text))
    return p


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    write(tmp_path, "gd/slo/svc.yaml", SLO)
    for n in ("svc-availability", "svc-ttft"):
        write(tmp_path, f"gd/rules/{n}.rules.yml", RULES.format(annotations="{}"))
        write(tmp_path, f"gd/tests/{n}.test.yml", "tests: []\n")
    write(tmp_path, "gd/ci/run.sh", "promtool test rules ./*.test.yml\n")
    write(
        tmp_path,
        "gd/reports/down.report.md",
        REPORT.format(name="down", verdict="PASS", ttd="40s", result="pass: fired and cleared in time"),
    )
    write(
        tmp_path,
        "gd/reports/slow.report.md",
        REPORT.format(name="slow", verdict="FAIL", ttd="-", result="FAIL: never fired within 90s"),
    )
    card = {
        "label": "m4",
        "model": "m",
        "primary": "gateway",
        "env": {"host_model": "Mac"},
        "capacity": {"concurrency": 4, "users": 55, "slo_ttft": 1.0},
    }
    write(tmp_path, "cap/runs/m4/m/card.json", json.dumps(card))
    write(
        tmp_path,
        "gw/config.yaml",
        """\
        breaker: {failures: 3, cooldown: 30s}
        default_ttft_timeout: 30s
        routes:
          - model: fast
            targets: [{backend: o, model: a, ttft_timeout: 10s}, {backend: o, model: b, ttft_timeout: 10s}]
        """,
    )
    write(tmp_path, "runbook/docs/availability.md", "# runbook\n")
    return tmp_path


CTX = A.Ctx()
OS_PARAMS = {
    "slo_file": "gd/slo/svc.yaml",
    "rules_dir": "gd/rules",
    "tests_dir": "gd/tests",
    "ci_script": "gd/ci/run.sh",
}


def test_openslo_promtool_pass_and_gaps(repo: Path) -> None:
    r = A.openslo_promtool(repo, OS_PARAMS, CTX)
    assert r.status == A.PASS and "2 OpenSLO SLOs" in r.summary
    assert "gd/tests/svc-ttft.test.yml" in r.evidence
    (repo / "gd/tests/svc-ttft.test.yml").unlink()
    (repo / "gd/ci/run.sh").write_text("pytest\n")
    r = A.openslo_promtool(repo, OS_PARAMS, CTX)
    assert r.status == A.FAIL and "svc-ttft: no .test.yml" in r.summary and "promtool" in r.summary
    assert A.openslo_promtool(repo, {**OS_PARAMS, "slo_file": "nope.yaml"}, CTX).status == A.MISSING


def test_parse_report_reads_verdict_ttd_and_quiet_rows(repo: Path) -> None:
    rep = A.parse_report(repo / "gd/reports/down.report.md")
    assert rep["verdict"] == "PASS"
    page, quiet = rep["alerts"]
    assert (page["slo"], page["ttd"], page["budget"], page["quiet"]) == ("svc-availability", 40.0, 90.0, False)
    assert quiet["quiet"] and quiet["ttd"] is None
    assert A._secs("850 ms") == 0.85 and A._secs("2m") == 120


def test_drill_passed_needs_ttd_inside_budget(repo: Path) -> None:
    p = {"reports": "gd/reports/*.report.md"}
    r = A.drill_passed(repo, p, CTX)
    assert r.status == A.PASS and "1 of 2" in r.summary
    assert any("worst TTD 40s of 90s" in n for n in r.notes)
    write(repo, "gd/reports/down.report.md", REPORT.format(name="down", verdict="PASS", ttd="95s", result="pass"))
    assert A.drill_passed(repo, p, CTX).status == A.FAIL
    assert A.drill_passed(repo, {"reports": "none/*.md"}, CTX).status == A.MISSING


def test_drill_coverage_flags_slos_that_never_paged(repo: Path) -> None:
    r = A.drill_coverage(repo, {"slo_file": "gd/slo/svc.yaml", "reports": "gd/reports/*.md"}, CTX)
    assert r.status == A.FAIL and "unproven: svc-ttft" in r.summary
    assert "svc-availability: paged in down" in r.notes
    assert "svc-ttft: no drill expects it to page" in r.notes


def test_capacity_card_cross_checks_the_slo_threshold(repo: Path) -> None:
    p = {"cards": "cap/runs/*/*/card.json", "slo_file": "gd/slo/svc.yaml", "slo_name": "svc-ttft"}
    r = A.capacity_card(repo, p, CTX)
    assert r.status == A.PASS and "4 streams" in r.notes[0]
    card = json.loads((repo / "cap/runs/m4/m/card.json").read_text())
    card["capacity"]["slo_ttft"] = 2.0
    (repo / "cap/runs/m4/m/card.json").write_text(json.dumps(card))
    assert A.capacity_card(repo, p, CTX).status == A.FAIL
    assert A.capacity_card(repo, {**p, "primary": "direct"}, CTX).status == A.MISSING


def test_fallback_route(repo: Path) -> None:
    p = {"config": "gw/config.yaml", "drill": "gd/reports/down.report.md"}
    assert A.fallback_route(repo, p, CTX).status == A.PASS
    assert A.fallback_route(repo, {**p, "drill": "gd/reports/slow.report.md"}, CTX).status == A.FAIL
    write(repo, "gw/config.yaml", "routes: [{model: a, targets: [{model: a}]}]\n")
    r = A.fallback_route(repo, {"config": "gw/config.yaml"}, CTX)
    assert r.status == A.FAIL and "second target" in r.summary and "breaker" in r.summary


def test_code_evidence_modes(repo: Path) -> None:
    req = [
        {"glob": "gw/config.yaml", "pattern": "breaker", "label": "breaker"},
        {"glob": "gw/*.go", "label": "go code"},
    ]
    assert A.code_evidence(repo, {"require": req}, CTX).status == A.FAIL  # one found, one not
    assert A.code_evidence(repo, {"require": req, "mode": "any"}, CTX).status == A.PASS
    r = A.code_evidence(repo, {"require": req[1:], "missing_note": "copy X"}, CTX)
    assert r.status == A.MISSING and "copy X" in r.notes


def test_interval_score_needs_the_target(repo: Path) -> None:
    write(repo, "range/results.md", "| none | 81% [63-92] (22/27) |\n")
    p = {"results": "range/*.md", "target_pattern": "llm-gateway"}
    r = A.interval_score(repo, p, CTX)
    assert r.status == A.MISSING and "none ran through the target" in r.notes[0]
    write(repo, "range/results.md", "via llm-gateway\n| none | 81% [63-92] (22/27) |\n")
    r = A.interval_score(repo, p, CTX)  # 81% attack success still passes, so the finding has to say so
    assert r.status == A.PASS and "passes at any attack rate" in r.summary


def test_runbook_urls_only_grade_paging_alerts(repo: Path) -> None:
    p = {"rules": "gd/rules/*.rules.yml"}
    r = A.runbook_urls(repo, p, CTX)
    assert r.status == A.FAIL and "2 of 2" in r.summary and "no runbook_url" in r.notes[0]
    ok = "{runbook_url: https://github.com/NoelKhan/runbook/blob/main/docs/availability.md}"
    bad = "{runbook_url: https://github.com/NoelKhan/runbook/blob/main/docs/missing.md}"
    write(repo, "gd/rules/svc-availability.rules.yml", RULES.format(annotations=ok))
    write(repo, "gd/rules/svc-ttft.rules.yml", RULES.format(annotations=bad))
    r = A.runbook_urls(repo, p, CTX)
    assert r.status == A.FAIL and "1 of 2" in r.summary and "no runbook/docs/missing.md here" in r.notes[0]
    write(repo, "gd/rules/svc-ttft.rules.yml", RULES.format(annotations=ok))
    assert A.runbook_urls(repo, p, CTX).status == A.PASS


def spec_file(repo: Path, checks: str) -> Path:
    return write(
        repo,
        "prr/targets/svc.yaml",
        "target: svc\nroot: ../..\nchecks:\n" + textwrap.indent(textwrap.dedent(checks), "  "),
    )


GOOD = """\
- id: slo
  title: SLOs
  severity: blocker
  adapter: openslo_promtool
  params: {slo_file: gd/slo/svc.yaml, rules_dir: gd/rules, tests_dir: gd/tests, ci_script: gd/ci/run.sh}
- id: cov
  title: coverage
  severity: major
  adapter: drill_coverage
  params: {slo_file: gd/slo/svc.yaml, reports: gd/reports/*.md}
- id: broken
  title: adapter error is a fail, not a crash
  severity: minor
  adapter: fallback_route
  params: {}
"""


def test_review_scores_and_verdicts(repo: Path) -> None:
    rev = run_review(load_spec(spec_file(repo, GOOD)))
    assert [c["status"] for c in rev["checks"]] == ["pass", "fail", "fail"]
    assert rev["score"] == 33 and rev["verdict"] == "ready with gaps" and rev["top_gaps"] == ["cov", "broken"]
    assert "adapter error: KeyError" in rev["checks"][2]["summary"]
    (repo / "gd/ci/run.sh").write_text("")
    assert run_review(load_spec(spec_file(repo, GOOD)))["verdict"] == "not ready"


@pytest.mark.parametrize(
    "bad, msg",
    [
        ("- {id: a, title: t, severity: blocker, adapter: nope}\n", "unknown adapter"),
        ("- {id: a, title: t, severity: urgent, adapter: drill_passed}\n", "severity"),
        ("- {id: a, title: t, adapter: drill_passed}\n", "missing 'severity'"),
        (
            "- {id: a, title: t, severity: minor, adapter: drill_passed}\n- {id: a, title: t, severity: minor, "
            "adapter: drill_passed}\n",
            "duplicate",
        ),
    ],
)
def test_spec_validation(repo: Path, bad: str, msg: str) -> None:
    with pytest.raises(SpecError, match=msg):
        load_spec(spec_file(repo, bad))


def test_outputs_link_every_piece_of_evidence(repo: Path) -> None:
    rev = run_review(load_spec(spec_file(repo, GOOD)))
    out = repo / "prr/reviews/svc"
    js, md, html = write_outputs(rev, out)
    data = json.loads(js.read_text())
    assert "root" not in data and data["target"] == "svc"
    assert "[gd/slo/svc.yaml](../../../gd/slo/svc.yaml)" in md.read_text()
    page = html.read_text()
    assert page.startswith("<!DOCTYPE html>") and 'href="../../../gd/ci/run.sh"' in page
    assert "READY WITH GAPS" in page
    _, md2, _ = write_outputs(rev, out, link_base="https://example.test/blob/main")
    assert "(https://example.test/blob/main/gd/slo/svc.yaml)" in md2.read_text()
    _, md3, _ = write_outputs(rev, out, link_base="github:octo")
    assert "(https://github.com/octo/gd/blob/main/slo/svc.yaml)" in md3.read_text()


def test_known_limits_sit_under_the_verdict_and_never_change_the_score(repo: Path) -> None:
    spec = load_spec(spec_file(repo, GOOD))
    plain = run_review(spec)
    assert plain["limits"] == []
    assert "What this score does not cover" not in write_outputs(plain, repo / "plain")[1].read_text()
    noted = run_review({**spec, "limits": ["each drill ran once"]})
    assert (noted["score"], noted["verdict"]) == (plain["score"], plain["verdict"])
    for path in write_outputs(noted, repo / "noted")[1:]:
        text = path.read_text()
        first_check = text.index(noted["checks"][0]["title"])
        assert text.index("What this score does not cover") < text.index("each drill ran once") < first_check


def test_cli_min_score_and_blocker_gate(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec = spec_file(repo, GOOD)
    assert main(["review", str(spec), "--out", str(repo / "out")]) == 0
    assert (repo / "out/review.html").is_file()
    assert main(["review", str(spec), "--min-score", "50"]) == 1
    assert "below --min-score 50" in capsys.readouterr().err
    assert main(["review", str(spec), "--fail-on-blocker"]) == 0
    assert main(["review", str(repo / "missing.yaml")]) == 2


# --- only files git tracks count as evidence ------------------------------------------------------
SBOM = {"require": [{"glob": "gw/**/*.spdx.json", "label": "SPDX SBOM"}]}


def git_init(root: Path) -> None:
    write(root, ".gitignore", ".data/\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)


def test_ignored_and_untracked_files_are_not_evidence(repo: Path) -> None:
    git_init(repo)
    write(repo, "gw/.data/sqlite.spdx.json", "{}")  # ignored build output
    write(repo, "gw/new.spdx.json", "{}")  # never added
    ctx = A.Ctx()
    r = A.code_evidence(repo, SBOM, ctx)
    assert r.status == A.MISSING and r.evidence == []
    assert ctx.skipped == {"gw/.data/sqlite.spdx.json", "gw/new.spdx.json"}
    subprocess.run(["git", "-C", str(repo), "add", "gw/new.spdx.json"], check=True)
    r = A.code_evidence(repo, SBOM, A.Ctx())
    assert r.status == A.PASS and r.evidence == ["gw/new.spdx.json"]


def test_named_files_must_be_tracked_too(repo: Path) -> None:
    git_init(repo)
    runbook = {"rules": "gd/rules/*.rules.yml"}
    ok = "{runbook_url: https://github.com/NoelKhan/runbook/blob/main/docs/availability.md}"
    for n in ("svc-availability", "svc-ttft"):
        write(repo, f"gd/rules/{n}.rules.yml", RULES.format(annotations=ok))
    fallback = {"config": "gw/config.yaml", "drill": "gd/reports/down.report.md"}
    assert A.openslo_promtool(repo, OS_PARAMS, A.Ctx()).status == A.PASS
    assert A.fallback_route(repo, fallback, A.Ctx()).status == A.PASS
    assert A.runbook_urls(repo, runbook, A.Ctx()).status == A.PASS
    # Still on disk, no longer in git
    gone = ["gd/tests/svc-ttft.test.yml", "gd/reports/down.report.md", "runbook/docs/availability.md"]
    subprocess.run(["git", "-C", str(repo), "rm", "-q", "--cached", *gone], check=True)
    assert "svc-ttft: no .test.yml" in A.openslo_promtool(repo, OS_PARAMS, A.Ctx()).summary
    assert A.fallback_route(repo, fallback, A.Ctx()).status == A.FAIL
    assert A.runbook_urls(repo, runbook, A.Ctx()).status == A.FAIL
    subprocess.run(["git", "-C", str(repo), "rm", "-q", "--cached", "gd/slo/svc.yaml", "gw/config.yaml"], check=True)
    coverage = {"slo_file": "gd/slo/svc.yaml", "reports": "gd/reports/*.md"}
    assert A.openslo_promtool(repo, OS_PARAMS, A.Ctx()).status == A.MISSING
    assert A.drill_coverage(repo, coverage, A.Ctx()).status == A.MISSING
    assert A.fallback_route(repo, fallback, A.Ctx()).status == A.MISSING
    capacity = {"cards": "cap/runs/*/*/card.json", "slo_file": "gd/slo/svc.yaml", "slo_name": "svc-ttft"}
    r = A.capacity_card(repo, capacity, A.Ctx())
    assert r.status == A.FAIL and "no OpenSLO file" in r.summary and "gd/slo/svc.yaml" not in r.evidence


def test_every_file_counts_outside_a_git_checkout(repo: Path) -> None:
    write(repo, "gw/a.spdx.json", "{}")
    assert A.code_evidence(repo, SBOM, A.Ctx()).status == A.PASS
    # An exported copy inside some other repository: that repository tracks nothing here
    outer = repo.parent / "outer"
    copy = outer / "export"
    write(copy, "gw/a.spdx.json", "{}")
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    assert A.code_evidence(copy, SBOM, A.Ctx()).status == A.PASS


def test_git_hook_variables_do_not_point_at_another_repository(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    git_init(repo)
    other = repo.parent / "other"
    write(other, "x.txt", "x\n")
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    subprocess.run(["git", "-C", str(other), "add", "-A"], check=True)
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(other / ".git/index"))
    ctx = A.Ctx()
    assert A.fallback_route(repo, {"config": "gw/config.yaml"}, ctx).status == A.PASS
    write(repo, "gw/.data/x.spdx.json", "{}")
    assert A.code_evidence(repo, SBOM, ctx).status == A.MISSING


def test_cli_says_which_files_it_left_out(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    checks = """\
    - id: sbom
      title: SBOM
      severity: minor
      adapter: code_evidence
      params: {require: [{glob: "gw/**/*.spdx.json", label: SBOM}]}
    """
    spec = spec_file(repo, checks)
    git_init(repo)
    write(repo, "gw/.data/x.spdx.json", "{}")
    assert main(["review", str(spec)]) == 0
    out = capsys.readouterr()
    assert "MISS" in out.out and "1 matching file is not in git" in out.err and "gw/.data/x.spdx.json" in out.err
