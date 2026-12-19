# Roadmap

## v1 (done)

- YAML check spec, 8 adapters over open formats: OpenSLO, promtool tests, gameday reports, capacity cards,
  gateway config, source and workflow patterns, Wilson-interval result tables, Prometheus rule annotations.
- 13 checks for llm-gateway and a committed review in `reviews/llm-gateway/` (JSON, Markdown, static HTML).
- `--min-score` and `--fail-on-blocker` gates; CI fails when the committed review drifts from the evidence.

## v2

- Close the loop on llm-gateway: add `runbookUrl` to `llm-gameday/slo/llm-gateway.yaml` (slo-compiler already
  emits `runbook_url`), write the runbooks, and add drills that make the TTFT, stream-completion and
  tokens-per-second SLOs page.
- Copy supply-chain-attestor's `attest.yml` into llm-gateway for an SBOM and provenance.
- Second and third targets: local-repo-assistant (its eval gate) and offline-summariser (live attestation).
- A replay set for the gateway, once llm-flight-recorder spans carry prompts.
- Adapters that read Sloth/Pyrra output, Syft SBOMs and in-toto statements directly.
- `--online` runbook checks in a scheduled job; an index page across targets.
- Optional local-model narration of the gaps (Ollama), recorded with pytest-llm-cassettes for tests.
