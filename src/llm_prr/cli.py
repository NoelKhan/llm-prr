"""llm-prr command line: `llm-prr review SPEC [--out DIR] [--min-score N] [--online]`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .adapters import Ctx
from .review import SpecError, load_spec, run_review, write_outputs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="llm-prr", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("review", help="grade a target against its check spec")
    r.add_argument("spec", type=Path)
    r.add_argument("--root", type=Path, help="evidence root (default: the spec's `root`, relative to the spec)")
    r.add_argument("--out", type=Path, help="write review.json/.md/.html here")
    r.add_argument("--min-score", type=int, default=None, help="exit 1 when the score is below this")
    r.add_argument("--fail-on-blocker", action="store_true", help="exit 1 when any blocker check is not passing")
    r.add_argument("--online", action="store_true", help="check runbook URLs over HTTP instead of in the monorepo")
    r.add_argument("--link-base", help="evidence link prefix (github:OWNER links each project's public repo)")
    a = ap.parse_args(argv)

    try:
        spec = load_spec(a.spec)
    except (OSError, SpecError) as e:
        print(f"llm-prr: {e}", file=sys.stderr)
        return 2
    ctx = Ctx(online=a.online)
    rev = run_review(spec, a.root, ctx)
    icon = {"pass": "PASS", "fail": "FAIL", "missing": "MISS"}
    for c in rev["checks"]:
        print(f"{icon[c['status']]:4}  {c['severity']:7}  {c['id']:22} {c['summary']}")
    n = rev["counts"]
    print(
        f"\n{rev['target']}: {rev['verdict'].upper()}  score {rev['score']}/100  "
        f"(pass {n['pass']}, fail {n['fail']}, missing {n['missing']})"
    )
    if ctx.skipped:
        n = len(ctx.skipped)
        what = "1 matching file is" if n == 1 else f"{n} matching files are"
        print(f"{what} not in git, so not counted: {', '.join(sorted(ctx.skipped)[:5])}", file=sys.stderr)
    if a.out:
        for p in write_outputs(rev, a.out, a.link_base):
            print(f"wrote {p}")
    if a.min_score is not None and rev["score"] < a.min_score:
        print(f"score {rev['score']} is below --min-score {a.min_score}", file=sys.stderr)
        return 1
    if a.fail_on_blocker and rev["open_blockers"]:
        print("open blockers: " + ", ".join(rev["open_blockers"]), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
