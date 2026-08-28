#!/usr/bin/env python3
"""Re-score recorded answers with the current scorers.

  rescore.py results/<date>/<model>          # show what would change
  rescore.py results/<date>/<model> --write  # update run.json in place

Scorers improve. When an anchor turns out to have a false negative, the honest
fix is to correct it and re-score the answers already on disk -- not to re-run
the model, which would change the answer as well as the scoring and leave you
unable to say which moved the number.

This is the whole reason raw answers are kept next to the scores. A score you
cannot re-derive is a number you have to trust.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path

from _capability import score


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()

    d = Path(a.run_dir)
    run_file = d / "run.json"
    if not run_file.exists():
        print(f"no run.json in {d}", file=sys.stderr)
        return 2
    run = json.loads(run_file.read_text(encoding="utf-8"))
    cap = (run.get("scenarios") or {}).get("capability")
    if not cap:
        print("this run has no capability scenario", file=sys.stderr)
        return 2

    changed, scored = [], []
    for tid, r in sorted(cap.get("tasks", {}).items()):
        raw = sorted((d / "raw").glob(f"capability-*-{tid}.txt"))
        if not raw:
            print(f"  {tid}  no raw answer on disk; cannot re-score")
            continue
        text = raw[0].read_text(encoding="utf-8")
        old = r.get("score") or {}
        new = score(tid, text)
        if new["pct"] is not None and not r.get("invalid_run"):
            scored.append(new["pct"])
        mark = ""
        if old.get("passed") != new.get("passed"):
            mark = f"   <-- was {old.get('passed')}/{old.get('total')}"
            changed.append(tid)
        missed = new.get("missed") or new.get("failed") or []
        print(f"  {tid}  {new['kind']:>10s}  "
              f"{str(new['passed']) + '/' + str(new['total']):>7s}{mark}"
              + (f"   still missing: {', '.join(missed)}" if missed else ""))
        r["score"] = new

    before = cap.get("objective_pct")
    after = round(sum(scored) / len(scored), 1) if scored else None
    cap["objective_pct"] = after
    print(f"\n  objective capability: {before}% -> {after}%")

    if not changed:
        print("  nothing changed")
        return 0
    if a.write:
        # Record that the numbers were produced by a later scorer than the run,
        # so nobody reads them as what the harness reported on the day.
        cap.setdefault("rescored", []).append(
            {"tasks_changed": changed, "previous_objective_pct": before})
        run_file.write_text(json.dumps(run, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        print(f"  written: {run_file}")
    else:
        print("  (dry run; pass --write to update run.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
