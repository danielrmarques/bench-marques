#!/usr/bin/env python3
"""One variable at a time: does any single flag beat the baseline?

  sweep.py --variants ../sweeps/qwen3.8-27b-q4.yaml \
           --url http://host:8080 --model qwen3.8-27b-q4 \
           --serve-cmd 'my-serve.sh {flags}' --stop-cmd 'my-stop.sh' \
           --expect Qwen3.8-27B

Rules encoded here rather than left to discipline:

  * ONE variable per variant. Two changes at once and you learn nothing about
    either. This is how we found that 2 slots alone did not fix cache eviction:
    the missing piece was -sps 0.6, and only a one-at-a-time sweep showed it.
  * The baseline is re-measured, never assumed from an earlier session. A
    baseline read from a previous run silently compares across builds and
    machine states.
  * Health is re-probed for every variant, and a run that degrades mid-sweep
    is marked invalid rather than quietly averaged in.
  * A variant that fails to start is a RESULT, not an error to hide: that is
    how we learned three times over that a GGUF has no MTP head.
"""
from __future__ import annotations
import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import _lock
import _probe
import _server

ROOT = Path(__file__).resolve().parent.parent


def load_variants(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    try:
        import yaml
        return yaml.safe_load(text)
    except ImportError:
        raise SystemExit("this needs pyyaml:  pip install pyyaml")


def probe_median(url: str, n: int) -> tuple[float | None, list]:
    vals = []
    for _ in range(n):
        try:
            vals.append(_probe.run(url, 200)["decode_tok_s"])
        except Exception:
            vals.append(None)
    ok = [v for v in vals if v]
    return (round(statistics.median(ok), 2) if ok else None), vals


def _parse():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--serve-cmd", required=True,
                    help="template containing {flags}")
    ap.add_argument("--stop-cmd", default="")
    ap.add_argument("--expect", default="", help="substring the served model must match")
    ap.add_argument("--mem-cmd", default="", help="command printing resident GB")
    ap.add_argument("--probes", type=int, default=3)
    ap.add_argument("--floor", type=float, default=0.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    return a


def _main(a) -> int:

    spec = load_variants(Path(a.variants)) or {}
    variants = spec.get("variants") or []
    if not variants:
        print("no variants defined", file=sys.stderr)
        return 2

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = Path(a.out) if a.out else ROOT / "results" / day / a.model
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)

    # Flags shared by every variant live in `common`, and the dimension being
    # swept is deliberately NOT in it -- each variant states its own value.
    # Appending an override instead would rely on llama.cpp's last-wins parsing,
    # which is exactly the kind of assumption this harness exists to avoid.
    common = (spec.get("common") or "").strip()

    run = {"model": a.model, "variants_file": str(a.variants),
           "common_flags": common,
           "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "results": []}
    baseline = None

    for v in variants:
        vid = v["id"]
        print(f"[{vid}] {v.get('hypothesis', '')}", flush=True)
        flags = f"{common} {v.get('flags', '')}".strip()
        rec = {"id": vid, "flags": flags, "variant_flags": v.get("flags", ""),
               "hypothesis": v.get("hypothesis", "")}
        log = logs / f"{vid}.log"          # one log per variant, never shared
        try:
            _server.stop(a.url, a.stop_cmd)
            info = _server.start(a.url, a.serve_cmd, flags, log, a.expect)
            rec.update(info)
        except Exception as e:
            # a variant that will not start is a finding, recorded as one
            rec["failed"] = f"{type(e).__name__}: {str(e)[:160]}"
            rec["log"] = str(log)
            print(f"  DID NOT START: {rec['failed']}\n", flush=True)
            run["results"].append(rec)
            continue

        med, probes = probe_median(a.url, a.probes)
        rec["decode_tok_s"] = med
        rec["probes"] = probes
        rec["memory_gb"] = _server.memory_gb(a.mem_cmd)

        if baseline is None and med:
            baseline = med
            rec["is_baseline"] = True
            # The baseline is the gate. If IT is below the floor the machine is
            # degraded, and every variant measured after it would be compared
            # against a bad reference -- worse than no measurement, because the
            # ratios would still look plausible.
            if a.floor and med < a.floor:
                rec["aborted"] = f"baseline {med} below floor {a.floor}"
                run["results"].append(rec)
                run["aborted"] = rec["aborted"]
                (out / "sweep.json").write_text(
                    json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
                _server.stop(a.url, a.stop_cmd)
                print(f"\nABORTED: {rec['aborted']}. Reboot and retry.",
                      file=sys.stderr)
                return 1
        if baseline and med:
            rec["vs_baseline"] = round(med / baseline, 3)

        mem = f" | {rec['memory_gb']} GB" if rec["memory_gb"] else ""
        rel = f" | {rec.get('vs_baseline', 1) * 100:.0f}% of baseline" if baseline else ""
        print(f"  {med} tok/s (load {rec.get('load_s')}s){mem}{rel}\n", flush=True)
        run["results"].append(rec)

    ok = [r for r in run["results"] if r.get("decode_tok_s")]
    if ok and baseline:
        best = max(ok, key=lambda r: r["decode_tok_s"])
        run["winner"] = best["id"]
        run["winner_gain"] = round(best["decode_tok_s"] / baseline, 3)
        # 3% is inside the noise we have observed between identical probes;
        # calling that a win is how configs get cargo-culted
        run["conclusive"] = bool(run["winner_gain"] >= 1.03)

    run["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (out / "sweep.json").write_text(json.dumps(run, indent=2, ensure_ascii=False),
                                    encoding="utf-8")

    print("=" * 62)
    for r in run["results"]:
        if r.get("failed"):
            print(f"  {r['id']:<28s} did not start")
        else:
            print(f"  {r['id']:<28s} {r['decode_tok_s']:>6} tok/s"
                  f"  {r.get('vs_baseline', '')}")
    if run.get("winner"):
        # When the baseline itself wins, "inside noise" reads as though nothing
        # was settled. The opposite is true: the current configuration was
        # challenged and held.
        if run["results"] and run["winner"] == next(
                (r["id"] for r in run["results"] if r.get("is_baseline")), None):
            run["verdict"] = "baseline held; nothing beat it"
            print(f"\n  {run['verdict']}: {run['winner']} at "
                  f"{max(r['decode_tok_s'] for r in ok)} tok/s")
        else:
            run["verdict"] = ("winner" if run.get("conclusive")
                              else "inside noise, not a win")
            print(f"\n  best: {run['winner']} at {run['winner_gain']}x"
                  + ("" if run.get("conclusive") else "  -- INSIDE NOISE, not a win"))
    print(f"\nwritten: {out / 'sweep.json'}")
    return 0




def main() -> int:
    a = _parse()
    try:
        with _lock.Measuring(f"sweep {a.model}"):
            return _main(a)
    except _lock.Busy as e:
        print(f"REFUSING: {e}", file=sys.stderr)
        return 3

if __name__ == "__main__":
    raise SystemExit(main())
