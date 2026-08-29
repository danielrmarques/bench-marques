#!/usr/bin/env python3
"""Build results/index.json — the manifest the viewer reads.

Derived, never hand-written: run this after a benchmark and commit the result.
The viewer fetches this file, then each run it names, so there is exactly one
source of truth (this repository) and the published page is a window onto it
rather than a copy of it.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def main() -> int:
    runs = []
    for run_file in sorted(RESULTS.glob("*/*/run.json")):
        d = json.loads(run_file.read_text(encoding="utf-8"))
        rel = run_file.relative_to(RESULTS).as_posix()
        sweep = run_file.parent / "sweep.json"
        runs.append({
            "date": run_file.parent.parent.name,
            "model": run_file.parent.name,
            "run": rel,
            "sweep": sweep.relative_to(RESULTS).as_posix() if sweep.exists() else None,
            "build": (d.get("server") or {}).get("build_info"),
            "scenarios": sorted(d.get("scenarios") or {}),
        })
    idx = {"generated_from": "scripts/make_index.py", "runs": runs}
    (RESULTS / "index.json").write_text(
        json.dumps(idx, indent=2) + "\n", encoding="utf-8")
    print(f"indexed {len(runs)} run(s):")
    for r in runs:
        print(f"  {r['date']}  {r['model']:<22s} {len(r['scenarios'])} scenarios"
              f"{'  +sweep' if r['sweep'] else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
