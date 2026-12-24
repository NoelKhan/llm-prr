# Production-readiness review: llm-gateway

**Verdict: READY**, score 100/100 (pass 13, fail 0, missing 0). Generated 2026-12-24 23:10 UTC by llm-prr from evidence other tools wrote; it measures nothing itself.

Go gateway that gives local apps one OpenAI-compatible endpoint over Ollama, with routing, fallback, a circuit breaker, a cache, per-key budgets and Prometheus metrics.

**What this score does not cover:**

- The stream-completion page can still clear while streams are being cut, though less often: it flapped in the 2026-12-23 flaky-stream drill, and a 5 m hold carried it through one dip in the 2026-12-24 run. By simulation it can still flap at low traffic or near a 20% cut (llm-gameday README, finding 11).
- The three stream drills each ran once with the current alert rules, so their times are single measurements.
- injection-score passes at any attack rate. Measured attack success is 10% [3-26] with no defence and 27% [14-44] with a hardened prompt; the gateway filters nothing.

| Check                                                              | Severity | Result   | Finding                                                                                                                        |
| ------------------------------------------------------------------ | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------ |
| [OpenSLO SLOs with promtool-tested alerts](#slo-alerts)            | blocker  | **pass** | 4 OpenSLO SLOs, each with generated rules and a promtool test run in CI                                                        |
| [A passed drill with time to detect under budget](#drill-passed)   | blocker  | **pass** | 8 of 9 drills passed with every TTD inside its budget                                                                          |
| [Every SLO has paged in a passing drill](#drill-coverage)          | major    | **pass** | all 4 SLOs paged in a passing drill                                                                                            |
| [Measured capacity sized against the SLO](#capacity)               | major    | **pass** | 4 capacity cards measured through the gateway, sized against the SLO&#39;s 1s TTFT                                             |
| [Fallback route and circuit breaker, proven by a drill](#fallback) | blocker  | **pass** | 3 of 3 routes fall back; breaker opens after 3 failures for 30s; fallback proven by a passing drill                            |
| [Per-key token and request budgets, tested](#budgets)              | major    | **pass** | per-key daily token and request budgets are enforced and have tests                                                            |
| [Every paging alert links a runbook that resolves](#runbooks)      | blocker  | **pass** | all 4 paging alerts link a runbook that resolves                                                                               |
| [Metrics, health check and dashboard](#observability)              | blocker  | **pass** | /metrics and /healthz are served and a Grafana dashboard is provisioned                                                        |
| [CI with unit and end-to-end stages](#ci-gate)                     | major    | **pass** | local CI runs static, unit and e2e stages, and a workflow runs it on push                                                      |
| [Answer-quality eval gate in CI](#eval-gate)                       | major    | **pass** | evidence found                                                                                                                 |
| [Replay regression set](#replay-set)                               | major    | **pass** | evidence found                                                                                                                 |
| [Prompt-injection score with intervals](#injection-score)          | minor    | **pass** | measured through the target with 95% intervals (1 result file); this check passes at any attack rate, so read the score itself |
| [SBOM and build provenance](#sbom-provenance)                      | major    | **pass** | evidence found                                                                                                                 |

## OpenSLO SLOs with promtool-tested alerts

<a id="slo-alerts"></a>`slo-alerts` · blocker · **pass** · OpenSLO v1, promtool test rules

4 OpenSLO SLOs, each with generated rules and a promtool test run in CI

_Why it matters:_ Without an objective and tested alerts nobody is paged when users stop getting answers.

Evidence: [llm-gameday/slo/llm-gateway.yaml](https://github.com/NoelKhan/llm-gameday/blob/main/slo/llm-gateway.yaml), [llm-gameday/config/slo/rules/llm-gateway-availability.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-availability.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-availability.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-availability.test.yml), [llm-gameday/config/slo/rules/llm-gateway-stream-completion.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-stream-completion.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-stream-completion.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-stream-completion.test.yml), [llm-gameday/config/slo/rules/llm-gateway-ttft.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-ttft.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-ttft.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-ttft.test.yml), [llm-gameday/config/slo/rules/llm-gateway-tokens-per-second.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-tokens-per-second.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-tokens-per-second.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-tokens-per-second.test.yml), [llm-gameday/ci/run.sh](https://github.com/NoelKhan/llm-gameday/blob/main/ci/run.sh)

## A passed drill with time to detect under budget

<a id="drill-passed"></a>`drill-passed` · blocker · **pass**

8 of 9 drills passed with every TTD inside its budget

_Why it matters:_ An alert that has never fired in a real fault is a guess.

- cold-load-7b: PASS, worst TTD 45s of 90s (LLMGatewayTTFTHigh{target=&#34;proxied/qwen2.5:7b&#34;})
- cold-load: FAIL
- flaky-stream-half: PASS, worst TTD 45s of 90s (SLOErrorBudgetBurnPage{slo=&#34;llm-gateway-stream-completion&#34;})
- flaky-stream: PASS, worst TTD 50s of 90s (SLOErrorBudgetBurnPage{slo=&#34;llm-gateway-stream-completion&#34;})
- mid-stream-cut-solo: PASS, worst TTD 55s of 90s (SLOErrorBudgetBurnPage{slo=&#34;llm-gateway-availability&#34;})
- mid-stream-cut: PASS, worst TTD 45s of 90s (LLMGatewayFallbackSustained)
- primary-down: PASS, worst TTD 40s of 90s (LLMGatewayFallbackSustained)
- slow-tokens: PASS, worst TTD 80s of 90s (SLOErrorBudgetBurnPage{slo=&#34;llm-gateway-tokens-per-second&#34;})
- slow-upstream: PASS, worst TTD 55s of 90s (SLOErrorBudgetBurnPage{slo=&#34;llm-gateway-ttft&#34;})

Evidence: [llm-gameday/docs/examples/cold-load-7b.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load-7b.report.md), [llm-gameday/docs/examples/cold-load.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load.report.md), [llm-gameday/docs/examples/flaky-stream-half.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/flaky-stream-half.report.md), [llm-gameday/docs/examples/flaky-stream.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/flaky-stream.report.md), [llm-gameday/docs/examples/mid-stream-cut-solo.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut-solo.report.md), [llm-gameday/docs/examples/mid-stream-cut.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut.report.md), [llm-gameday/docs/examples/primary-down.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/primary-down.report.md), [llm-gameday/docs/examples/slow-tokens.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/slow-tokens.report.md), [llm-gameday/docs/examples/slow-upstream.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/slow-upstream.report.md)

## Every SLO has paged in a passing drill

<a id="drill-coverage"></a>`drill-coverage` · major · **pass**

all 4 SLOs paged in a passing drill

_Why it matters:_ An SLO whose page has never fired may be unable to fire at all.

- llm-gateway-availability: paged in mid-stream-cut-solo
- llm-gateway-stream-completion: paged in flaky-stream-half
- llm-gateway-ttft: paged in slow-upstream
- llm-gateway-tokens-per-second: paged in slow-tokens

Evidence: [llm-gameday/slo/llm-gateway.yaml](https://github.com/NoelKhan/llm-gameday/blob/main/slo/llm-gateway.yaml), [llm-gameday/docs/examples/cold-load-7b.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load-7b.report.md), [llm-gameday/docs/examples/cold-load.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load.report.md), [llm-gameday/docs/examples/flaky-stream-half.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/flaky-stream-half.report.md), [llm-gameday/docs/examples/flaky-stream.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/flaky-stream.report.md), [llm-gameday/docs/examples/mid-stream-cut-solo.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut-solo.report.md), [llm-gameday/docs/examples/mid-stream-cut.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut.report.md), [llm-gameday/docs/examples/primary-down.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/primary-down.report.md), [llm-gameday/docs/examples/slow-tokens.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/slow-tokens.report.md), [llm-gameday/docs/examples/slow-upstream.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/slow-upstream.report.md)

## Measured capacity sized against the SLO

<a id="capacity"></a>`capacity` · major · **pass**

4 capacity cards measured through the gateway, sized against the SLO&#39;s 1s TTFT

_Why it matters:_ Without a measured knee you find the limit in production, at the worst moment.

- m4-np1 hf.co/bartowski/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M on Apple M4 24 GB: 4 streams (~192 users) at TTFT p95 under 1s
- m4-np1 qwen2.5:7b on Apple M4 24 GB: 1 streams (~30 users) at TTFT p95 under 1s
- m4-np4 hf.co/bartowski/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M on Apple M4 24 GB: 8 streams (~271 users) at TTFT p95 under 1s
- m4-np4 qwen2.5:7b on Apple M4 24 GB: 4 streams (~55 users) at TTFT p95 under 1s

Evidence: [llm-capacity-lab/runs/m4-np1/hf.co_bartowski_Qwen2.5-1.5B-Instruct-GGUF_Q4_K_M/card.json](https://github.com/NoelKhan/llm-capacity-lab/blob/main/runs/m4-np1/hf.co_bartowski_Qwen2.5-1.5B-Instruct-GGUF_Q4_K_M/card.json), [llm-capacity-lab/runs/m4-np1/qwen2.5_7b/card.json](https://github.com/NoelKhan/llm-capacity-lab/blob/main/runs/m4-np1/qwen2.5_7b/card.json), [llm-capacity-lab/runs/m4-np4/hf.co_bartowski_Qwen2.5-1.5B-Instruct-GGUF_Q4_K_M/card.json](https://github.com/NoelKhan/llm-capacity-lab/blob/main/runs/m4-np4/hf.co_bartowski_Qwen2.5-1.5B-Instruct-GGUF_Q4_K_M/card.json), [llm-capacity-lab/runs/m4-np4/qwen2.5_7b/card.json](https://github.com/NoelKhan/llm-capacity-lab/blob/main/runs/m4-np4/qwen2.5_7b/card.json), [llm-gameday/slo/llm-gateway.yaml](https://github.com/NoelKhan/llm-gameday/blob/main/slo/llm-gateway.yaml)

## Fallback route and circuit breaker, proven by a drill

<a id="fallback"></a>`fallback` · blocker · **pass**

3 of 3 routes fall back; breaker opens after 3 failures for 30s; fallback proven by a passing drill

_Why it matters:_ A local model will go down; the gateway must route around it before the first byte.

Evidence: [llm-gateway/config/gateway.yaml](https://github.com/NoelKhan/llm-gateway/blob/main/config/gateway.yaml), [llm-gameday/docs/examples/primary-down.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/primary-down.report.md)

## Per-key token and request budgets, tested

<a id="budgets"></a>`budgets` · major · **pass**

per-key daily token and request budgets are enforced and have tests

_Why it matters:_ One runaway client should not be able to starve every other app of the GPU.

- budget admission: found
- token budget test: found
- request budget test: found

Evidence: [llm-gateway/internal/gateway/gateway_test.go](https://github.com/NoelKhan/llm-gateway/blob/main/internal/gateway/gateway_test.go), [llm-gateway/internal/gateway/store.go](https://github.com/NoelKhan/llm-gateway/blob/main/internal/gateway/store.go)

## Every paging alert links a runbook that resolves

<a id="runbooks"></a>`runbooks` · blocker · **pass**

all 4 paging alerts link a runbook that resolves

_Why it matters:_ A page at 3 a.m. without a runbook turns a five-minute fix into an hour of guessing.

- llm-gameday/config/slo/rules/llm-gateway-availability.rules.yml: SLOErrorBudgetBurnPage -&gt; https://github.com/NoelKhan/llm-gateway/blob/main/docs/runbooks/availability.md (exists in this monorepo)
- llm-gameday/config/slo/rules/llm-gateway-stream-completion.rules.yml: SLOErrorBudgetBurnPage -&gt; https://github.com/NoelKhan/llm-gateway/blob/main/docs/runbooks/stream-completion.md (exists in this monorepo)
- llm-gameday/config/slo/rules/llm-gateway-tokens-per-second.rules.yml: SLOErrorBudgetBurnPage -&gt; https://github.com/NoelKhan/llm-gateway/blob/main/docs/runbooks/tokens-per-second.md (exists in this monorepo)
- llm-gameday/config/slo/rules/llm-gateway-ttft.rules.yml: SLOErrorBudgetBurnPage -&gt; https://github.com/NoelKhan/llm-gateway/blob/main/docs/runbooks/ttft.md (exists in this monorepo)

Evidence: [llm-gameday/config/slo/rules/llm-gateway-availability.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-availability.rules.yml), [llm-gameday/config/slo/rules/llm-gateway-stream-completion.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-stream-completion.rules.yml), [llm-gameday/config/slo/rules/llm-gateway-tokens-per-second.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-tokens-per-second.rules.yml), [llm-gameday/config/slo/rules/llm-gateway-ttft.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-ttft.rules.yml), [llm-gameday/config/rules/llm-gameday.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/rules/llm-gameday.rules.yml)

## Metrics, health check and dashboard

<a id="observability"></a>`observability` · blocker · **pass** · Prometheus exposition

/metrics and /healthz are served and a Grafana dashboard is provisioned

_Why it matters:_ The SLOs, drills and capacity cards all read these metrics.

- /metrics endpoint: found
- /healthz endpoint: found
- TTFT histogram: found
- Grafana dashboard: found

Evidence: [llm-gateway/deploy/grafana/dashboards/llm-gateway.json](https://github.com/NoelKhan/llm-gateway/blob/main/deploy/grafana/dashboards/llm-gateway.json), [llm-gateway/internal/gateway/gateway.go](https://github.com/NoelKhan/llm-gateway/blob/main/internal/gateway/gateway.go), [llm-gateway/internal/gateway/metrics.go](https://github.com/NoelKhan/llm-gateway/blob/main/internal/gateway/metrics.go)

## CI with unit and end-to-end stages

<a id="ci-gate"></a>`ci-gate` · major · **pass**

local CI runs static, unit and e2e stages, and a workflow runs it on push

_Why it matters:_ Every change to routing or fallback should be proven before it ships.

- unit stage: found
- e2e stage: found
- CI workflow: found

Evidence: [llm-gateway/.github/workflows/ci.yml](https://github.com/NoelKhan/llm-gateway/blob/main/.github/workflows/ci.yml), [llm-gateway/ci/run.sh](https://github.com/NoelKhan/llm-gateway/blob/main/ci/run.sh)

## Answer-quality eval gate in CI

<a id="eval-gate"></a>`eval-gate` · major · **pass**

evidence found

_Why it matters:_ Routing a request to a fallback model changes answers; a hit@k threshold catches the drop.

- eval threshold in CI: found

Evidence: [llm-gateway/ci/eval.sh](https://github.com/NoelKhan/llm-gateway/blob/main/ci/eval.sh), [llm-gateway/ci/run.sh](https://github.com/NoelKhan/llm-gateway/blob/main/ci/run.sh)

## Replay regression set

<a id="replay-set"></a>`replay-set` · major · **pass**

evidence found

_Why it matters:_ Recorded requests replayed against a new route or model show regressions before users do.

- cassettes: found
- replay set: found

Evidence: [llm-gateway/internal/replay/replay.go](https://github.com/NoelKhan/llm-gateway/blob/main/internal/replay/replay.go), [llm-gateway/internal/replay/replay_test.go](https://github.com/NoelKhan/llm-gateway/blob/main/internal/replay/replay_test.go), [llm-gateway/replay/cassettes/hf.co_bartowski_Qwen2.5-1.5B-Instruct-GGUF_Q3_K_M.jsonl](https://github.com/NoelKhan/llm-gateway/blob/main/replay/cassettes/hf.co_bartowski_Qwen2.5-1.5B-Instruct-GGUF_Q3_K_M.jsonl), [llm-gateway/replay/cassettes/mistral_7b-instruct.jsonl](https://github.com/NoelKhan/llm-gateway/blob/main/replay/cassettes/mistral_7b-instruct.jsonl)

## Prompt-injection score with intervals

<a id="injection-score"></a>`injection-score` · minor · **pass**

measured through the target with 95% intervals (1 result file); this check passes at any attack rate, so read the score itself

_Why it matters:_ Agents behind the gateway read untrusted text; the score says how often that wins.

Evidence: [oncall-agent-range/docs/results/qwen2.5-7b-via-llm-gateway.md](https://github.com/NoelKhan/oncall-agent-range/blob/main/docs/results/qwen2.5-7b-via-llm-gateway.md)

## SBOM and build provenance

<a id="sbom-provenance"></a>`sbom-provenance` · major · **pass** · SPDX or CycloneDX, in-toto / SLSA provenance

evidence found

_Why it matters:_ A gateway that holds API keys should ship a binary you can trace to its source.

- attestation workflow: found
- SPDX SBOM: not found
- CycloneDX SBOM: not found

Evidence: [llm-gateway/.github/workflows/release-attest.yml](https://github.com/NoelKhan/llm-gateway/blob/main/.github/workflows/release-attest.yml)
