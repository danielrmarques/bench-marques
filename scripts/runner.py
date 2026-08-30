#!/usr/bin/env python3
"""Run scenarios against one served model and record everything.

  runner.py --url http://host:8080 --model qwen3.8-27b-q4 \
            --scenarios decode_base,prefill_vs_ctx,capability

Design rules, each of them paid for by a wasted run:

  * SERIAL, always. Two tests in parallel once meant the second restarted the
    server mid-run and destroyed the first one's 60k data point.
  * Health probe BEFORE and AFTER. A whole sweep was discarded because the
    machine degraded halfway through and nothing recorded it.
  * The raw answer is kept, not just the score. A score you cannot re-examine
    is a number you have to trust.
  * Nothing is compared against a historical number. The runner records the
    build; comparison happens later, between runs that declare the same one.
"""
from __future__ import annotations
import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import _capability
import _decode_ctx
import _prefill_ctx
import _lock
import _probe
import _request_toll
import _slot_eviction
import _slot_cache
from _http import props

ROOT = Path(__file__).resolve().parent.parent


def machine_state(cmd: str | None) -> dict:
    """Whatever the operator's state command prints, recorded verbatim.

    Kept pluggable because 'is it on AC and how many standby cycles' is
    platform-specific, and this repository must stay portable.
    """
    st = {"python": platform.python_version(), "platform": platform.platform()}
    if cmd:
        try:
            st["probe"] = subprocess.run(cmd, shell=True, capture_output=True,
                                         text=True, timeout=60).stdout.strip()
        except Exception as e:
            st["probe_error"] = f"{type(e).__name__}"
    return st


def health(url: str, n: int = 3) -> dict:
    """n decode probes; the median is the number that counts."""
    vals = []
    for _ in range(n):
        try:
            vals.append(_probe.run(url, 200)["decode_tok_s"])
        except Exception as e:
            vals.append(None)
            print(f"    probe failed: {type(e).__name__}", flush=True)
    ok = [v for v in vals if v]
    return {"probes": vals,
            "median_tok_s": round(statistics.median(ok), 2) if ok else None}


SPEED = {
    "decode_base": lambda url, a: health(url, 3),
    "prefill_vs_ctx": lambda url, a: _prefill_ctx.run(url),
    "decode_vs_ctx": lambda url, a: _decode_ctx.run(
        url, targets=[(_decode_ctx.blocks_for(int(t)), f"~{int(t)//1000}k")
                      for t in a.ctx_targets.split(",") if t.strip()] or None),
    "slot_eviction": lambda url, a: _slot_eviction.run(url, a.blocks),
    "request_toll": lambda url, a: _request_toll.run(url),
    "kv_persistence": lambda url, a: _slot_cache.run(url, a.blocks),
    "capability": lambda url, a: _capability.run(url, a.lang, a.tasks or None,
                                                 a.max_tokens),
}


def _parse():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True, help="model id used as the folder name")
    ap.add_argument("--scenarios", default="decode_base,prefill_vs_ctx,capability")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--tasks", default="", help="comma-separated, e.g. 01,04")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--blocks", type=int, default=90)
    ap.add_argument("--ctx-targets", default="",
                    help="comma-separated prompt sizes in tokens for "
                         "decode_vs_ctx, e.g. 200,30000,128000,250000")
    ap.add_argument("--state-cmd", default="",
                    help="shell command whose output records machine state")
    ap.add_argument("--floor", type=float, default=0.0,
                    help="abort if the opening health probe is below this tok/s")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    return a


def _main(a) -> int:
    a.tasks = [t.strip() for t in a.tasks.split(",") if t.strip()]

    wanted = [s.strip() for s in a.scenarios.split(",") if s.strip()]
    unknown = [s for s in wanted if s not in SPEED]
    if unknown:
        print(f"unknown scenario(s): {', '.join(unknown)}", file=sys.stderr)
        print(f"available: {', '.join(SPEED)}", file=sys.stderr)
        return 2

    try:
        p = props(a.url)
    except Exception as e:
        print(f"no server at {a.url}: {type(e).__name__}", file=sys.stderr)
        return 2

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = Path(a.out) if a.out else ROOT / "results" / day / a.model
    (out / "raw").mkdir(parents=True, exist_ok=True)

    # Running a second set of scenarios for the same model on the same day used
    # to OVERWRITE the first. The scenarios are deliberately run in separate
    # invocations -- a speed pass, then a capability pass -- so overwriting
    # silently destroyed the earlier record. Merge instead, and keep each
    # invocation's own health probes under the scenarios it actually covered.
    prior = {}
    run_file = out / "run.json"
    if run_file.exists():
        try:
            prior = json.loads(run_file.read_text(encoding="utf-8"))
        except Exception:
            prior = {}

    run = {
        "model": a.model,
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "server": {
            "build_info": p.get("build_info"),
            "model_path": p.get("model_path"),
            "total_slots": p.get("total_slots"),
            "n_ctx_per_slot": (p.get("default_generation_settings") or {}).get("n_ctx"),
        },
        "machine_state_before": machine_state(a.state_cmd),
        "scenarios": dict(prior.get("scenarios") or {}),
        "passes": list(prior.get("passes") or []),
    }

    print(f"model   : {a.model}")
    print(f"build   : {run['server']['build_info']}")
    print(f"output  : {out}\n")

    print("health probe (before)", flush=True)
    before = health(a.url, 3)
    run["health_before"] = before
    this_pass = {"scenarios": wanted,
                 "started_utc": run["started_utc"],
                 "health_before": before}
    print(f"  median {before['median_tok_s']} tok/s\n", flush=True)
    if a.floor and (not before["median_tok_s"] or before["median_tok_s"] < a.floor):
        run["aborted"] = f"opening probe below floor {a.floor}"
        (out / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
        print(f"ABORTED: below the floor of {a.floor} tok/s. Reboot, then retry.",
              file=sys.stderr)
        return 1

    for name in wanted:                       # strictly serial, never parallel
        print(f"[{name}]", flush=True)
        t0 = time.perf_counter()
        try:
            res = SPEED[name](a.url, a)
        except Exception as e:
            res = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
            print(f"  ERROR: {res['error']}", flush=True)
        res["elapsed_s"] = round(time.perf_counter() - t0, 1)
        # the full answers live in raw/, keeping run.json readable
        if name == "capability" and "tasks" in res:
            for tid, r in res["tasks"].items():
                if "answer" in r:
                    (out / "raw" / f"capability-{a.lang}-{tid}.txt").write_text(
                        r.pop("answer"), encoding="utf-8")
        # Capability is keyed by language: a model's score is not
        # language-invariant, so pt-BR is a DIFFERENT result, not a newer
        # version of the English one. Sharing the key would silently discard
        # whichever ran first.
        #
        # decode_vs_ctx is keyed by its target set for the same reason. A fine
        # curve (0.2k-60k) and an extended one (up to 250k) are different
        # measurements, and running the second used to erase the first --
        # exactly the loss the language keying was introduced to stop.
        if name == "capability":
            key = f"{name}:{a.lang}"
        elif name == "decode_vs_ctx" and a.ctx_targets:
            key = f"{name}:{a.ctx_targets.replace(' ', '')}"
        else:
            key = name
        run["scenarios"][key] = res
        print(f"  done in {res['elapsed_s']}s\n", flush=True)

    print("health probe (after)", flush=True)
    after = health(a.url, 3)
    run["health_after"] = after
    run["machine_state_after"] = machine_state(a.state_cmd)
    this_pass["health_after"] = after
    print(f"  median {after['median_tok_s']} tok/s", flush=True)

    # A machine that degraded mid-run invalidates everything above it.
    if before["median_tok_s"] and after["median_tok_s"]:
        drift = after["median_tok_s"] / before["median_tok_s"]
        run["health_drift"] = round(drift, 3)
        if drift < 0.85:
            run["invalid_run"] = (
                f"machine degraded {(1-drift)*100:.0f}% during the run; "
                f"these numbers are not comparable")
            print(f"\n  WARNING: {run['invalid_run']}", flush=True)

    run["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    this_pass["finished_utc"] = run["finished_utc"]
    if run.get("invalid_run"):
        this_pass["invalid_run"] = run["invalid_run"]
    run["passes"].append(this_pass)
    (out / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False),
                                  encoding="utf-8")
    print(f"\nwritten: {out / 'run.json'}")
    return 0




def main() -> int:
    a = _parse()
    try:
        with _lock.Measuring(f"runner {a.model}: {a.scenarios}"):
            return _main(a)
    except _lock.Busy as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 3

if __name__ == "__main__":
    raise SystemExit(main())
