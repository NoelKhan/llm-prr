#!/usr/bin/env bash
# shellcheck disable=SC2329  # stage_* functions are called indirectly
# llm-prr local CI. Usage: ci/run.sh [--fast]   (STAGES=a,b to pick stages)
#   full : preflight, static, unit, e2e (e2e grades the real evidence; skips outside the Self-made monorepo)
#   fast : preflight, static, unit
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
ROOT=$PWD
FAST=0
for a in "$@"; do
  case "$a" in
    --fast) FAST=1 ;;
    -h|--help) sed -n 2,5p "$0"; exit 0 ;;
    *) echo "unknown option: $a" >&2; exit 64 ;;
  esac
done
if [ -n "${STAGES:-}" ]; then
  IFS=',' read -r -a RUN_STAGES <<<"$STAGES"
elif [ "$FAST" = 1 ]; then
  RUN_STAGES=(preflight static unit)
else
  RUN_STAGES=(preflight static unit e2e)
fi

RUN_ID="$(date +%Y%m%d-%H%M%S)"
OUT="$ROOT/.data/ci/$RUN_ID"
mkdir -p "$OUT"
PY="$ROOT/.venv/bin/python"
BASE_PY="${PRR_BASE_PYTHON:-}"
if [ -z "$BASE_PY" ]; then
  if [ -x /usr/local/bin/python3.13 ]; then BASE_PY=/usr/local/bin/python3.13; else BASE_PY=python3; fi
fi
export PYTHONPYCACHEPREFIX="$ROOT/.data/pycache"
export PIP_CACHE_DIR="$ROOT/.data/pip-cache"
RESULTS=()
FAILED=0
# The committed llm-gateway review must not score below this; raise it as gaps close.
MIN_SCORE="${PRR_MIN_SCORE:-92}"

stage_preflight() {
  if [ ! -x "$PY" ]; then
    echo "creating .venv from $BASE_PY"
    "$BASE_PY" -m venv "$ROOT/.venv" || return 1
  fi
  "$PY" -c 'import sys; assert sys.version_info >= (3, 10), sys.version; print(sys.version)' || return 1
  if ! "$PY" -c 'import llm_prr, yaml, jinja2, pytest, ruff' 2>/dev/null; then
    "$PY" -m pip install -q -e '.[dev]' || return 1
  fi
}

stage_static() {
  "$PY" -m ruff check src tests || return 1
  "$PY" -c 'import yaml, sys; [yaml.safe_load(open(f)) for f in sys.argv[1:]]' targets/*.yaml || return 1
  if command -v shellcheck >/dev/null; then shellcheck ci/*.sh; else echo "shellcheck not installed; skipped"; fi
}

stage_unit() {
  "$PY" -m pytest -q -p no:cacheprovider
}

# Grade llm-gateway from the real evidence in the monorepo, gate on MIN_SCORE, and fail if the
# committed review in reviews/ no longer matches the evidence (regenerate it with `make review`).
stage_e2e() {
  if [ ! -d "$ROOT/../llm-gameday" ]; then echo "SKIP: evidence projects not found (public copy)"; return 0; fi
  "$PY" -m llm_prr review targets/llm-gateway.yaml --out "$OUT/llm-gateway" --min-score "$MIN_SCORE" || return 1
  "$PY" - "$OUT/llm-gateway/review.json" reviews/llm-gateway/review.json <<'PY' || return 1
import json, sys
new, old = (json.load(open(p)) for p in sys.argv[1:])
key = lambda r: (r["verdict"], r["score"], r.get("limits"), [(c["id"], c["status"], c["summary"]) for c in r["checks"]])
if key(new) != key(old):
    sys.exit("reviews/llm-gateway is stale: run `make review` and commit it")
print("committed review matches the evidence")
PY
}

for s in "${RUN_STAGES[@]}"; do
  if ! declare -F "stage_$s" >/dev/null; then echo "unknown stage: $s" >&2; exit 64; fi
  printf '== %s\n' "$s"
  start=$(date +%s)
  stage_"$s" >"$OUT/$s.log" 2>&1
  rc=$?
  dur=$(( $(date +%s) - start ))
  status=pass
  if [ $rc -eq 0 ] && grep -q '^SKIP:' "$OUT/$s.log"; then status=skip; fi
  if [ $rc -ne 0 ]; then status=fail; FAILED=1; fi
  tail -n 3 "$OUT/$s.log" | sed 's/^/   /'
  printf '   -> %s (%ss)\n' "$status" "$dur"
  RESULTS+=("$s|$status|$dur")
  [ $rc -ne 0 ] && break
done

{
  echo "# llm-prr CI $RUN_ID"
  echo
  echo "| stage | result | seconds |"
  echo "|---|---|---|"
  for r in "${RESULTS[@]}"; do IFS='|' read -r n st d <<<"$r"; echo "| $n | $st | $d |"; done
} >"$OUT/report.md"
{
  printf '{"run":"%s","ok":%s,"stages":[' "$RUN_ID" "$([ $FAILED = 0 ] && echo true || echo false)"
  sep=""
  for r in "${RESULTS[@]}"; do IFS='|' read -r n st d <<<"$r"; printf '%s{"name":"%s","result":"%s","seconds":%s}' "$sep" "$n" "$st" "$d"; sep=","; done
  printf ']}\n'
} >"$OUT/report.json"
echo "report: $OUT/report.md"
exit $FAILED
