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
    caps = {k: v for k, v in (run.get("scenarios") or {}).items()
            if k == "capability" or k.startswith("capability:")}
    if not caps:
        print("this run has no capability scenario", file=sys.stderr)
        return 2

    changed_any = []
    for cap_key, cap in sorted(caps.items()):
        lang = cap.get("lang", "en")
        print(f"  [{cap_key}]")
        scored, changed = [], []
        for tid, r in sorted(cap.get("tasks", {}).items()):
            raw = sorted((d / "raw").glob(f"capability-{lang}-{tid}.txt"))
            if not raw:
                print(f"    {tid}  no raw answer on disk; cannot re-score")
                continue
            new = score(tid, raw[0].read_text(encoding="utf-8"))
            old = r.get("score") or {}
            if new["pct"] is not None and not r.get("invalid_run"):
                scored.append(new["pct"])
            mark = ""
            if old.get("passed") != new.get("passed"):
                mark = f"   <-- was {old.get('passed')}/{old.get('total')}"
                changed.append(tid)
            missed = new.get("missed") or new.get("failed") or []
            print(f"    {tid}  {new['kind']:>10s}  "
                  f"{str(new['passed']) + '/' + str(new['total']):>7s}{mark}"
                  + (f"   still missing: {', '.join(missed)}" if missed else ""))
            r["score"] = new

        before = cap.get("objective_pct")
        after = round(sum(scored) / len(scored), 1) if scored else None
        cap["objective_pct"] = after
        print(f"    objective: {before}% -> {after}%")
        if changed:
            changed_any += [f"{cap_key}/{t}" for t in changed]
            # Record that these numbers came from a scorer later than the run,
            # so nobody reads them as what the harness reported on the day.
            cap.setdefault("rescored", []).append(
                {"tasks_changed": changed, "previous_objective_pct": before})

    if not changed_any:
        print("\n  nothing changed")
        return 0
    if a.write:
        run_file.write_text(json.dumps(run, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        print(f"\n  changed: {', '.join(changed_any)}")
        print(f"  written: {run_file}")
    else:
        print(f"\n  would change: {', '.join(changed_any)}")
        print("  (dry run; pass --write to update run.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
