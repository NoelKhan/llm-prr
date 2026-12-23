"""Load a check spec, run each check's adapter, score it and render JSON, Markdown and HTML."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import yaml
from jinja2 import Environment, PackageLoader, select_autoescape

from .adapters import ADAPTERS, FAIL, MISSING, PASS, Ctx, Result

SEVERITIES = ("blocker", "major", "minor")


class SpecError(ValueError):
    pass


def load_spec(path: Path) -> dict:
    spec = yaml.safe_load(path.read_text()) or {}
    for key in ("target", "checks"):
        if key not in spec:
            raise SpecError(f"{path}: missing '{key}'")
    seen = set()
    for c in spec["checks"]:
        for key in ("id", "title", "adapter", "severity"):
            if key not in c:
                raise SpecError(f"{path}: check {c.get('id', '?')} missing '{key}'")
        if c["adapter"] not in ADAPTERS:
            raise SpecError(f"{path}: check {c['id']}: unknown adapter {c['adapter']}")
        if c["severity"] not in SEVERITIES:
            raise SpecError(f"{path}: check {c['id']}: severity must be one of {SEVERITIES}")
        if c["id"] in seen:
            raise SpecError(f"{path}: duplicate check id {c['id']}")
        seen.add(c["id"])
    spec["_root"] = (path.parent / spec.get("root", ".")).resolve()
    return spec


def run_review(spec: dict, root: Path | None = None, ctx: Ctx | None = None) -> dict:
    root = (root or spec["_root"]).resolve()
    ctx = ctx or Ctx()
    checks = []
    for c in spec["checks"]:
        try:
            res = ADAPTERS[c["adapter"]](root, c.get("params") or {}, ctx)
        except (OSError, KeyError, ValueError, TypeError, yaml.YAMLError) as e:
            res = Result(FAIL, f"adapter error: {type(e).__name__}: {e}")
        checks.append(
            {
                **{k: c[k] for k in ("id", "title", "severity")},
                "why": c.get("why", ""),
                "standard": c.get("standard", ""),
                **asdict(res),
            }
        )
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in (PASS, FAIL, MISSING)}
    score = round(100 * counts[PASS] / len(checks)) if checks else 0
    open_blockers = [c["id"] for c in checks if c["severity"] == "blocker" and c["status"] != PASS]
    if open_blockers:
        verdict = "not ready"
    elif counts[PASS] < len(checks):
        verdict = "ready with gaps"
    else:
        verdict = "ready"
    order = {s: i for i, s in enumerate(SEVERITIES)}
    gaps = sorted((c for c in checks if c["status"] != PASS), key=lambda c: (order[c["severity"]], c["status"]))
    return {
        "target": spec["target"],
        "description": spec.get("description", ""),
        "limits": list(spec.get("limits") or []),
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "root": str(root),
        "score": score,
        "verdict": verdict,
        "counts": counts,
        "open_blockers": open_blockers,
        "top_gaps": [c["id"] for c in gaps[:5]],
        "checks": checks,
    }


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("llm_prr"),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    return env


def write_outputs(review: dict, out: Path, link_base: str | None = None) -> list[Path]:
    """Write review.json/.md/.html. Evidence links are relative to `out` unless link_base is given."""
    out.mkdir(parents=True, exist_ok=True)
    root = Path(review["root"])

    def link(rel: str) -> str:
        if link_base and link_base.startswith("github:"):
            # github:OWNER maps "<project>/<path>" to that owner's public copy of the project.
            project, _, rest = rel.partition("/")
            return f"https://github.com/{link_base[7:]}/{project}/blob/main/{rest}"
        if link_base:
            return link_base.rstrip("/") + "/" + rel
        return os.path.relpath(root / rel, out.resolve()).replace(os.sep, "/")

    public = {k: v for k, v in review.items() if k != "root"}
    paths = [out / "review.json", out / "review.md", out / "review.html"]
    paths[0].write_text(json.dumps(public, indent=2) + "\n")
    env = _env()
    env.filters["link"] = link
    for p, tpl in zip(paths[1:], ("review.md.j2", "review.html.j2"), strict=True):
        p.write_text(env.get_template(tpl).render(r=public))
    return paths
