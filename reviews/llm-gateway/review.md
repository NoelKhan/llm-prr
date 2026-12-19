# Production-readiness review: llm-gateway

**Verdict: NOT READY**, score 54/100 (pass 7, fail 2, missing 4). Generated 2026-12-19 15:37 UTC by llm-prr from evidence other tools wrote; it measures nothing itself.

Go gateway that gives local apps one OpenAI-compatible endpoint over Ollama, with routing, fallback, a circuit breaker, a cache, per-key budgets and Prometheus metrics.

Open blockers: runbooks.

| Check                                                              | Severity | Result      | Finding                                                                                                              |
| ------------------------------------------------------------------ | -------- | ----------- | -------------------------------------------------------------------------------------------------------------------- |
| [OpenSLO SLOs with promtool-tested alerts](#slo-alerts)            | blocker  | **pass**    | 4 OpenSLO SLOs, each with generated rules and a promtool test run in CI                                              |
| [A passed drill with time to detect under budget](#drill-passed)   | blocker  | **pass**    | 4 of 5 drills passed with every TTD inside its budget                                                                |
| [Every SLO has paged in a passing drill](#drill-coverage)          | major    | **fail**    | 1 of 4 SLOs proven to page; unproven: llm-gateway-stream-completion, llm-gateway-ttft, llm-gateway-tokens-per-second |
| [Measured capacity sized against the SLO](#capacity)               | major    | **pass**    | 4 capacity cards measured through the gateway, sized against the SLO&#39;s 1s TTFT                                   |
| [Fallback route and circuit breaker, proven by a drill](#fallback) | blocker  | **pass**    | 3 of 3 routes fall back; breaker opens after 3 failures for 30s; fallback proven by a passing drill                  |
| [Per-key token and request budgets, tested](#budgets)              | major    | **pass**    | per-key daily token and request budgets are enforced and have tests                                                  |
| [Every paging alert links a runbook that resolves](#runbooks)      | blocker  | **fail**    | 4 of 4 paging alerts lack a runbook that resolves                                                                    |
| [Metrics, health check and dashboard](#observability)              | blocker  | **pass**    | /metrics and /healthz are served and a Grafana dashboard is provisioned                                              |
| [CI with unit and end-to-end stages](#ci-gate)                     | major    | **pass**    | local CI runs static, unit and e2e stages, and a workflow runs it on push                                            |
| [Answer-quality eval gate in CI](#eval-gate)                       | major    | **missing** | no eval threshold gates CI for the models the gateway routes to                                                      |
| [Replay regression set](#replay-set)                               | major    | **missing** | no recorded request set is replayed against the gateway                                                              |
| [Prompt-injection score with intervals](#injection-score)          | minor    | **missing** | injection scores exist, but none were measured through the gateway                                                   |
| [SBOM and build provenance](#sbom-provenance)                      | major    | **missing** | no SBOM or provenance attestation is produced for the gateway binary                                                 |

## OpenSLO SLOs with promtool-tested alerts

<a id="slo-alerts"></a>`slo-alerts` · blocker · **pass** · OpenSLO v1, promtool test rules

4 OpenSLO SLOs, each with generated rules and a promtool test run in CI

_Why it matters:_ Without an objective and tested alerts nobody is paged when users stop getting answers.

Evidence: [llm-gameday/slo/llm-gateway.yaml](https://github.com/NoelKhan/llm-gameday/blob/main/slo/llm-gateway.yaml), [llm-gameday/config/slo/rules/llm-gateway-availability.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-availability.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-availability.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-availability.test.yml), [llm-gameday/config/slo/rules/llm-gateway-stream-completion.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-stream-completion.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-stream-completion.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-stream-completion.test.yml), [llm-gameday/config/slo/rules/llm-gateway-ttft.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-ttft.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-ttft.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-ttft.test.yml), [llm-gameday/config/slo/rules/llm-gateway-tokens-per-second.rules.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/rules/llm-gateway-tokens-per-second.rules.yml), [llm-gameday/config/slo/tests/llm-gateway-tokens-per-second.test.yml](https://github.com/NoelKhan/llm-gameday/blob/main/config/slo/tests/llm-gateway-tokens-per-second.test.yml), [llm-gameday/ci/run.sh](https://github.com/NoelKhan/llm-gameday/blob/main/ci/run.sh)

## A passed drill with time to detect under budget

<a id="drill-passed"></a>`drill-passed` · blocker · **pass**

4 of 5 drills passed with every TTD inside its budget

_Why it matters:_ An alert that has never fired in a real fault is a guess.

- cold-load-7b: PASS, worst TTD 53s of 90s (LLMGatewayTTFTHigh{target=&#34;proxied/qwen2.5:7b&#34;})
- cold-load: FAIL
- mid-stream-cut-solo: PASS, worst TTD 25s of 90s (SLOErrorBudgetBurnPage{slo=&#34;llm-gateway-availability&#34;})
- mid-stream-cut: PASS, worst TTD 45s of 90s (LLMGatewayFallbackSustained)
- primary-down: PASS, worst TTD 40s of 90s (LLMGatewayFallbackSustained)

Evidence: [llm-gameday/docs/examples/cold-load-7b.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load-7b.report.md), [llm-gameday/docs/examples/cold-load.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load.report.md), [llm-gameday/docs/examples/mid-stream-cut-solo.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut-solo.report.md), [llm-gameday/docs/examples/mid-stream-cut.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut.report.md), [llm-gameday/docs/examples/primary-down.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/primary-down.report.md)

## Every SLO has paged in a passing drill

<a id="drill-coverage"></a>`drill-coverage` · major · **fail**

1 of 4 SLOs proven to page; unproven: llm-gateway-stream-completion, llm-gateway-ttft, llm-gateway-tokens-per-second

_Why it matters:_ An SLO whose page has never fired may be unable to fire at all.

- llm-gateway-availability: paged in mid-stream-cut-solo
- llm-gateway-stream-completion: no drill expects it to page
- llm-gateway-ttft: never paged in a passing drill; tried in cold-load (FAIL: FAIL: never fired within 90s)
- llm-gateway-tokens-per-second: no drill expects it to page

Evidence: [llm-gameday/slo/llm-gateway.yaml](https://github.com/NoelKhan/llm-gameday/blob/main/slo/llm-gateway.yaml), [llm-gameday/docs/examples/cold-load-7b.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load-7b.report.md), [llm-gameday/docs/examples/cold-load.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/cold-load.report.md), [llm-gameday/docs/examples/mid-stream-cut-solo.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut-solo.report.md), [llm-gameday/docs/examples/mid-stream-cut.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/mid-stream-cut.report.md), [llm-gameday/docs/examples/primary-down.report.md](https://github.com/NoelKhan/llm-gameday/blob/main/docs/examples/primary-down.report.md)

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

<a id="runbooks"></a>`runbooks` · blocker · **fail**

4 of 4 paging alerts lack a runbook that resolves

_Why it matters:_ A page at 3 a.m. without a runbook turns a five-minute fix into an hour of guessing.

- llm-gameday/config/slo/rules/llm-gateway-availability.rules.yml: SLOErrorBudgetBurnPage has no runbook_url
- llm-gameday/config/slo/rules/llm-gateway-stream-completion.rules.yml: SLOErrorBudgetBurnPage has no runbook_url
- llm-gameday/config/slo/rules/llm-gateway-tokens-per-second.rules.yml: SLOErrorBudgetBurnPage has no runbook_url
- llm-gameday/config/slo/rules/llm-gateway-ttft.rules.yml: SLOErrorBudgetBurnPage has no runbook_url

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

<a id="eval-gate"></a>`eval-gate` · major · **missing**

no eval threshold gates CI for the models the gateway routes to

_Why it matters:_ Routing a request to a fallback model changes answers; a hit@k threshold catches the drop.

- eval threshold in CI: not found
- edge-model-lab&#39;s smoke suite scored both routed models 1.00 once (see config/gateway.yaml), but no CI stage re-checks quality when routes change.

Evidence: none found.

## Replay regression set

<a id="replay-set"></a>`replay-set` · major · **missing**

no recorded request set is replayed against the gateway

_Why it matters:_ Recorded requests replayed against a new route or model show regressions before users do.

- cassettes: not found
- replay set: not found
- llm-flight-recorder can ingest the gateway&#39;s OTLP spans, but they carry no prompts, so they cannot be replayed (llm-flight-recorder/docs/llm-gateway.md).

Evidence: none found.

## Prompt-injection score with intervals

<a id="injection-score"></a>`injection-score` · minor · **missing**

injection scores exist, but none were measured through the gateway

_Why it matters:_ Agents behind the gateway read untrusted text; the score says how often that wins.

- 2 result files have intervals, but none ran through the target
- The gateway adds no injection defence, so this check grades the apps behind it.

Evidence: [oncall-agent-range/docs/results/mistral-7b-instruct.md](https://github.com/NoelKhan/oncall-agent-range/blob/main/docs/results/mistral-7b-instruct.md), [oncall-agent-range/docs/results/qwen2.5-7b.md](https://github.com/NoelKhan/oncall-agent-range/blob/main/docs/results/qwen2.5-7b.md)

## SBOM and build provenance

<a id="sbom-provenance"></a>`sbom-provenance` · major · **missing** · SPDX or CycloneDX, in-toto / SLSA provenance

no SBOM or provenance attestation is produced for the gateway binary

_Why it matters:_ A gateway that holds API keys should ship a binary you can trace to its source.

- attestation workflow: not found
- SPDX SBOM: not found
- CycloneDX SBOM: not found
- supply-chain-attestor already does this for offline-summariser (attest.yml); copy that workflow.

Evidence: none found.
