"""Adapters read evidence other tools already wrote and return a check result.

Every adapter takes (root, params, ctx) and returns a Result. It never measures anything: it reads
files (OpenSLO YAML, promtool tests, gameday reports, capacity cards, gateway config, source,
workflows) and says pass, fail or missing, with links to the files it used.

In a git checkout only tracked files count: an ignored build output or a file nobody added is not
in the repository, so it proves nothing about it and a link to it would be broken.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PASS, FAIL, MISSING = "pass", "fail", "missing"


@dataclass
class Result:
    status: str
    summary: str
    evidence: list[str] = field(default_factory=list)  # repo-relative paths
    notes: list[str] = field(default_factory=list)


@dataclass
class Ctx:
    online: bool = False
    skipped: set[str] = field(default_factory=set)  # matched on disk but not tracked by git
    _tracked: dict[Path, set[str] | None] = field(default_factory=dict)

    def has(self, root: Path, p: Path) -> bool:
        """True if p is a file that may be used as evidence."""
        if not p.is_file():
            return False
        if root not in self._tracked:
            self._tracked[root] = _tracked_files(root)
        tracked = self._tracked[root]
        rel = Path(os.path.relpath(p, root)).as_posix()
        if tracked is None or rel in tracked:
            return True
        self.skipped.add(rel)
        return False


def _tracked_files(root: Path) -> set[str] | None:
    """Paths under root that git tracks (committed or staged), or None if root is not in a git checkout."""
    # A git hook sets GIT_DIR and friends, which would override -C.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, env=env)
    except FileNotFoundError:
        return None
    # Nothing tracked: an exported copy that sits in an ignored folder of some other repository.
    return set(os.fsdecode(r.stdout).split("\0")) - {""} or None if r.returncode == 0 else None


def _rel(root: Path, p: Path) -> str:
    return p.resolve().relative_to(root.resolve()).as_posix()


def _glob(root: Path, patterns, ctx: Ctx) -> list[Path]:
    if isinstance(patterns, str):
        patterns = [patterns]
    out: list[Path] = []
    for pat in patterns:
        out.extend(sorted(p for p in root.glob(pat) if ctx.has(root, p)))
    return out


def _load_docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if isinstance(d, dict)]


def openslo_names(path: Path, kind: str = "SLO") -> list[dict]:
    docs = _load_docs(path)
    return [d for d in docs if str(d.get("apiVersion", "")).startswith("openslo/") and d.get("kind") == kind]


# --- 1. OpenSLO file whose generated alerts are promtool-tested in CI ---------------------------
def openslo_promtool(root: Path, p: dict, ctx: Ctx) -> Result:
    slo_file = root / p["slo_file"]
    if not ctx.has(root, slo_file):
        return Result(MISSING, f"no OpenSLO file at {p['slo_file']}")
    slos = openslo_names(slo_file)
    if not slos:
        return Result(FAIL, "file has no openslo/* kind: SLO documents", [_rel(root, slo_file)])
    ev, gaps = [_rel(root, slo_file)], []
    for s in slos:
        name = s["metadata"]["name"]
        for key, suffix in (("rules_dir", ".rules.yml"), ("tests_dir", ".test.yml")):
            f = root / p[key] / f"{name}{suffix}"
            if ctx.has(root, f):
                ev.append(_rel(root, f))
            else:
                gaps.append(f"{name}: no {suffix} in {p[key]}")
    ci = root / p["ci_script"]
    if ctx.has(root, ci) and "promtool" in ci.read_text() and "test rules" in ci.read_text():
        ev.append(_rel(root, ci))
    else:
        gaps.append(f"{p['ci_script']} does not run `promtool test rules`")
    if gaps:
        return Result(FAIL, f"{len(slos)} SLOs, but: " + "; ".join(gaps), ev)
    return Result(PASS, f"{len(slos)} OpenSLO SLOs, each with generated rules and a promtool test run in CI", ev)


# --- gameday reports (llm-gameday / gameday-in-a-box markdown) -----------------------------------
_HEAD = re.compile(r"^# Gameday: (?P<name>\S+) - (?P<verdict>PASS|FAIL)", re.M)
_DUR = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|s|m)\b")


def _secs(text: str) -> float | None:
    m = _DUR.search(text)
    if not m:
        return None
    v, u = float(m.group(1)), m.group(2)
    return v / 1000 if u == "ms" else v * 60 if u == "m" else v


def parse_report(path: Path) -> dict:
    text = path.read_text()
    h = _HEAD.search(text)
    rep = {"name": h["name"] if h else path.stem, "verdict": h["verdict"] if h else "UNKNOWN", "alerts": []}
    header = None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None if not line.strip() else header
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "Alert":
            header = cells
            continue
        if header is None or set(cells[0]) <= {"-", " "}:
            continue
        row = dict(zip(header, cells, strict=False))
        ttd_cell = next((v for k, v in row.items() if k.startswith("TTD")), "")
        ttd, _, budget = ttd_cell.partition("(")
        quiet = "must stay quiet" in row["Alert"]
        slo = re.search(r'slo="([^"]+)"', row["Alert"])
        rep["alerts"].append(
            {
                "alert": row["Alert"].replace("`", ""),
                "slo": slo.group(1) if slo else None,
                "quiet": quiet,
                "ttd": None if quiet else _secs(ttd),
                "budget": None if quiet else _secs(budget),
                "result": row.get("Result", ""),
            }
        )
    return rep


# --- 2. at least one passed drill with TTD under budget ------------------------------------------
def drill_passed(root: Path, p: dict, ctx: Ctx) -> Result:
    files = _glob(root, p["reports"], ctx)
    if not files:
        return Result(MISSING, "no gameday reports found")
    good, notes = [], []
    for f in files:
        r = parse_report(f)
        fired = [a for a in r["alerts"] if not a["quiet"]]
        in_budget = all(a["ttd"] is not None and a["budget"] and a["ttd"] <= a["budget"] for a in fired)
        if r["verdict"] == "PASS" and fired and in_budget:
            worst = max(fired, key=lambda a: a["ttd"] / a["budget"])
            good.append(f)
            notes.append(f"{r['name']}: PASS, worst TTD {worst['ttd']:g}s of {worst['budget']:g}s ({worst['alert']})")
        else:
            notes.append(f"{r['name']}: {r['verdict']}")
    ev = [_rel(root, f) for f in files]
    if good:
        return Result(PASS, f"{len(good)} of {len(files)} drills passed with every TTD inside its budget", ev, notes)
    return Result(FAIL, f"none of {len(files)} drills passed inside TTD budget", ev, notes)


# --- 3. every SLO has been made to page by a passing drill ---------------------------------------
def drill_coverage(root: Path, p: dict, ctx: Ctx) -> Result:
    slo_file = root / p["slo_file"]
    slos = [s["metadata"]["name"] for s in openslo_names(slo_file)] if ctx.has(root, slo_file) else []
    files = _glob(root, p["reports"], ctx)
    if not slos or not files:
        return Result(MISSING, "need both an OpenSLO file and drill reports")
    proven: dict[str, str] = {}
    tried: dict[str, list[str]] = {}
    for f in files:
        r = parse_report(f)
        for a in r["alerts"]:
            if a["slo"] and not a["quiet"]:
                tried.setdefault(a["slo"], []).append(f"{r['name']} ({r['verdict']}: {a['result']})")
                if r["verdict"] == "PASS" and a["result"].startswith("pass"):
                    proven.setdefault(a["slo"], r["name"])
    notes = []
    for s in slos:
        if s in proven:
            notes.append(f"{s}: paged in {proven[s]}")
        elif s in tried:
            notes.append(f"{s}: never paged in a passing drill; tried in " + ", ".join(tried[s]))
        else:
            notes.append(f"{s}: no drill expects it to page")
    ev = [p["slo_file"]] + [_rel(root, f) for f in files]
    gaps = [s for s in slos if s not in proven]
    if gaps:
        return Result(
            FAIL, f"{len(slos) - len(gaps)} of {len(slos)} SLOs proven to page; unproven: {', '.join(gaps)}", ev, notes
        )
    return Result(PASS, f"all {len(slos)} SLOs paged in a passing drill", ev, notes)


# --- 4. a measured capacity card whose objective matches the SLO ---------------------------------
def capacity_card(root: Path, p: dict, ctx: Ctx) -> Result:
    want = p.get("primary", "gateway")
    cards = [f for f in _glob(root, p["cards"], ctx) if json.loads(f.read_text()).get("primary") == want]
    if not cards:
        return Result(MISSING, "no capacity card measured through the target")
    threshold = None
    if p.get("slo_file"):
        slo_file = root / p["slo_file"]
        if not ctx.has(root, slo_file):
            return Result(FAIL, f"no OpenSLO file at {p['slo_file']} to compare with", [_rel(root, f) for f in cards])
        for s in openslo_names(slo_file):
            if s["metadata"]["name"] == p.get("slo_name"):
                threshold = s["spec"]["indicator"]["latencyMetric"]["threshold"]
    notes, mismatch = [], []
    for f in cards:
        c = json.loads(f.read_text())
        cap = c["capacity"]
        notes.append(
            f"{c['label']} {c['model']} on {c['env'].get('host_model', '?')}: {cap['concurrency']} streams "
            f"(~{cap.get('users', '?')} users) at TTFT p95 under {cap['slo_ttft']:g}s"
        )
        if threshold is not None and float(cap["slo_ttft"]) != float(threshold):
            mismatch.append(f"{_rel(root, f)} sized for {cap['slo_ttft']}s but the SLO says {threshold}s")
    ev = [_rel(root, f) for f in cards] + ([p["slo_file"]] if threshold is not None else [])
    if mismatch:
        return Result(FAIL, "capacity measured against a different objective than the SLO", ev, notes + mismatch)
    if all(json.loads(f.read_text())["capacity"]["concurrency"] < 1 for f in cards):
        return Result(FAIL, "no level met the objective", ev, notes)
    tail = f", sized against the SLO's {threshold:g}s TTFT" if threshold is not None else ""
    return Result(PASS, f"{len(cards)} capacity cards measured through the gateway{tail}", ev, notes)


# --- 5. fallback route + breaker in config, proven by a drill ------------------------------------
def fallback_route(root: Path, p: dict, ctx: Ctx) -> Result:
    cfg_path = root / p["config"]
    if not ctx.has(root, cfg_path):
        return Result(MISSING, f"no gateway config at {p['config']}")
    cfg = yaml.safe_load(cfg_path.read_text()) or {}
    routes = cfg.get("routes") or []
    multi = [r["model"] for r in routes if len(r.get("targets") or []) >= 2]
    untimed = [r["model"] for r in routes if any("ttft_timeout" not in t for t in r.get("targets") or [])]
    ev, gaps = [p["config"]], []
    if not multi:
        gaps.append("no route has a second target")
    if not cfg.get("breaker"):
        gaps.append("no circuit breaker configured")
    if untimed and not cfg.get("default_ttft_timeout"):
        gaps.append("targets without a TTFT timeout: " + ", ".join(untimed))
    if p.get("drill"):
        d = root / p["drill"]
        if ctx.has(root, d) and parse_report(d)["verdict"] == "PASS":
            ev.append(p["drill"])
        else:
            gaps.append(f"fallback drill {p['drill']} missing or not passing")
    if gaps:
        return Result(FAIL, "; ".join(gaps), ev)
    b = cfg["breaker"]
    return Result(
        PASS,
        (
            f"{len(multi)} of {len(routes)} routes fall back; breaker opens after {b.get('failures')} "
            f"failures for {b.get('cooldown')}; fallback proven by a passing drill"
            if p.get("drill")
            else f"{len(multi)} of {len(routes)} routes fall back"
        ),
        ev,
    )


# --- generic: files that must contain patterns ---------------------------------------------------
def code_evidence(root: Path, p: dict, ctx: Ctx) -> Result:
    """params.require: list of {glob, pattern, label}; mode all (default) or any."""
    found, lacking = [], []
    for req in p["require"]:
        rx = re.compile(req.get("pattern", "."), re.M)
        hits = [f for f in _glob(root, req["glob"], ctx) if rx.search(f.read_text(errors="replace"))]
        (found if hits else lacking).append((req, hits))
    ev = sorted({_rel(root, f) for _, hits in found for f in hits})
    notes = [f"{r.get('label', r['glob'])}: found" for r, _ in found] + [
        f"{r.get('label', r['glob'])}: not found" for r, _ in lacking
    ]
    ok = bool(found) if p.get("mode") == "any" else not lacking
    if ok:
        return Result(PASS, p.get("pass_summary", "evidence found"), ev, notes)
    return Result(
        MISSING if not found else FAIL,
        p.get("missing_summary", "evidence not found"),
        ev,
        notes + ([p["missing_note"]] if p.get("missing_note") else []),
    )


# --- 6. a score with confidence intervals that names the target -----------------------------------
_INTERVAL = re.compile(r"\d+% \[\d+-\d+\]")


def interval_score(root: Path, p: dict, ctx: Ctx) -> Result:
    files = _glob(root, p["results"], ctx)
    with_ci = [f for f in files if _INTERVAL.search(f.read_text())]
    about = [f for f in with_ci if re.search(p["target_pattern"], f.read_text())]
    if about:
        return Result(
            PASS,
            f"measured through the target with 95% intervals ({len(about)} result file{'s'[: len(about) != 1]}); "
            "this check passes at any attack rate, so read the score itself",
            [_rel(root, f) for f in about],
        )
    note = (
        f"{len(with_ci)} result files have intervals, but none ran through the target"
        if with_ci
        else "no result files with intervals"
    )
    return Result(
        MISSING,
        p.get("missing_summary", "no injection score for this target"),
        [_rel(root, f) for f in with_ci],
        [note] + ([p["missing_note"]] if p.get("missing_note") else []),
    )


# --- 7. every paging alert carries a runbook URL that resolves -----------------------------------
_GH = re.compile(r"https://github\.com/NoelKhan/(?P<repo>[^/]+)/blob/[^/]+/(?P<path>.+)")


def _resolves(root: Path, url: str, ctx: Ctx) -> tuple[bool, str]:
    m = _GH.match(url)
    if ctx.online:
        try:
            req = urllib.request.Request(url, method="HEAD")
            with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - URL comes from the rules file
                return r.status < 400, f"HTTP {r.status}"
        except Exception as e:  # noqa: BLE001
            return False, f"online check failed: {e}"
    if m:
        local = root / m["repo"] / m["path"]
        ok = ctx.has(root, local)
        return ok, ("exists in this monorepo" if ok else f"no {m['repo']}/{m['path']} here")
    return False, "cannot resolve offline (use --online)"


def runbook_urls(root: Path, p: dict, ctx: Ctx) -> Result:
    files = _glob(root, p["rules"], ctx)
    if not files:
        return Result(MISSING, "no alert rule files")
    paging, bad, notes = 0, [], []
    for f in files:
        for g in (yaml.safe_load(f.read_text()) or {}).get("groups", []):
            for r in g.get("rules", []):
                if "alert" not in r or (r.get("labels") or {}).get("severity") != p.get("severity", "page"):
                    continue
                paging += 1
                url = (r.get("annotations") or {}).get("runbook_url")
                where = f"{_rel(root, f)}: {r['alert']}"
                if not url:
                    bad.append(f"{where} has no runbook_url")
                    continue
                ok, why = _resolves(root, url, ctx)
                (notes if ok else bad).append(f"{where} -> {url} ({why})")
    ev = [_rel(root, f) for f in files]
    if not paging:
        return Result(MISSING, "no paging alerts found", ev)
    if bad:
        uniq = sorted(set(bad))
        return Result(FAIL, f"{len(bad)} of {paging} paging alerts lack a runbook that resolves", ev, uniq[:8])
    return Result(PASS, f"all {paging} paging alerts link a runbook that resolves", ev, sorted(set(notes))[:8])


ADAPTERS = {
    "openslo_promtool": openslo_promtool,
    "drill_passed": drill_passed,
    "drill_coverage": drill_coverage,
    "capacity_card": capacity_card,
    "fallback_route": fallback_route,
    "code_evidence": code_evidence,
    "interval_score": interval_score,
    "runbook_urls": runbook_urls,
}
