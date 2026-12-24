# llm-prr

A production-readiness review (PRR) for LLM services, graded from evidence other tools already wrote.
Every check links to the file or report that proves it, or says **missing**. llm-prr measures nothing
by itself: it reads drill reports, capacity cards, SLO files, alert rules, config, code and CI.

Its first review grades [llm-gateway](https://github.com/NoelKhan/llm-gateway):
[reviews/llm-gateway/review.md](reviews/llm-gateway/review.md) (static HTML next to it).

## Why

Each SRE control around the gateway was built in its own project: SLOs and chaos drills in
llm-gameday, measured capacity in llm-capacity-lab, budgets and fallback in llm-gateway, injection
scores in injection-range and oncall-agent-range. A PRR asks the question none of them asks alone:
is the whole thing ready to carry traffic, and what is still missing?

## Quick start

```bash
make fast                      # venv, ruff, pytest (no network, no models)
make review                    # regrade llm-gateway into reviews/llm-gateway/
.venv/bin/python -m llm_prr review targets/llm-gateway.yaml --min-score 50 --fail-on-blocker
```

`review` prints one line per check, the verdict and the score, and writes `review.json`, `review.md`
and `review.html` with `--out`. Exit code 1 when below `--min-score` or, with `--fail-on-blocker`,
when a blocker check is not passing. `--online` checks runbook URLs over HTTP instead of in the
monorepo. `--link-base URL` makes evidence links absolute; `--link-base github:OWNER` points each one at
that owner's public copy of the project (the committed review uses `github:NoelKhan`).

## How it works

- **Spec** (`targets/*.yaml`): each check has an id, a severity (blocker, major, minor), a reason, an
  adapter and its parameters. Paths are relative to the spec's `root`.
- **Adapters** (`src/llm_prr/adapters.py`) read open formats:

  | adapter            | reads                                                                     |
  | ------------------ | ------------------------------------------------------------------------- |
  | `openslo_promtool` | OpenSLO v1 SLOs, their generated rules, promtool tests and the CI script  |
  | `drill_passed`     | gameday reports: verdict and time to detect against its budget            |
  | `drill_coverage`   | which SLOs have actually paged in a passing drill                         |
  | `capacity_card`    | llm-capacity-lab `card.json`, cross-checked with the SLO's TTFT threshold |
  | `fallback_route`   | gateway routes, breaker and TTFT timeouts, plus a passing fallback drill  |
  | `runbook_urls`     | `runbook_url` on every paging Prometheus alert, and whether it resolves   |
  | `interval_score`   | result tables with 95% intervals that name the target                     |
  | `code_evidence`    | generic: files matching globs and patterns (budgets, metrics, CI, SBOM)   |

- **Only files in git count.** Ignored build output and files nobody has added are left out, and `review`
  names them on stderr. Stage a new report with `git add` before you grade it. Outside a git checkout every
  file counts.
- **Verdict:** `not ready` if any blocker is not passing; `ready with gaps` if anything else is;
  `ready` otherwise. Score = passing checks / all checks.
- **Known limits:** an optional `limits` list in the spec is printed right under the verdict. It never
  changes the score; use it to say what a passing check does not prove.

## Honest limits

- 100/100 means every check passed, not that nothing is wrong. Read "What this score does not cover" at the
  top of the review: for llm-gateway, one alert can still, by simulation, clear while
  streams are being cut.
- It trusts its evidence. A drill report that lies passes; llm-prr checks the report's numbers
  (TTD inside budget), not how they were produced.
- Pattern checks (`code_evidence`) prove that code and tests exist, not that they are right; the
  linked tests do that.
- `interval_score` proves that a score was measured through the target, not that the score is good: it
  passes at any attack rate. For llm-gateway, attack success is 10% [3-26] with no defence and 27% [14-44]
  with a hardened prompt, the same as without the gateway.
- Runbook URLs are resolved inside the monorepo unless you pass `--online`.
- The public copy contains only this folder, so the evidence stage of `ci/run.sh` skips there; the
  committed review shows the result.
- No model is used. A PRR should be deterministic.

## Layout

`src/llm_prr/` (adapters, review, CLI, Jinja templates) · `targets/` (check specs) · `reviews/`
(committed output) · `tests/` (fixtures built in a temp dir) · `ci/run.sh` (local CI).

MIT licence. See [ROADMAP.md](ROADMAP.md) and [CONTRIBUTING.md](CONTRIBUTING.md).
