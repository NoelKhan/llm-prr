.PHONY: ci fast review
ci:
	bash ci/run.sh
fast:
	bash ci/run.sh --fast
review:
	.venv/bin/python -m llm_prr review targets/llm-gateway.yaml --out reviews/llm-gateway --link-base github:NoelKhan
