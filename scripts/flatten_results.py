#!/usr/bin/env python3
"""Flatten nested run.json files into one tabular measurements file.

The raw run.json is the detailed record: nested, heterogeneous, faithful to
what the harness saw. That shape is right for an archive and wrong for a
viewer or for `datasets.load_dataset` — both want one row per measurement.

So we emit both, from the same source, at publish time. Never hand-edit the
flat file: it is derived, and a hand-edit is how two sources of truth start.

  flatten_results.py            # writes results/measurements.jsonl
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def rows_for(date: str, model: str, d: dict):
    server = d.get("server") or {}
    base = {"date": date, "model": model,
            "build": server.get("build_info"),
            "backend": "vulkan",
            "slots": server.get("total_slots"),
            "ctx_per_slot": server.get("n_ctx_per_slot")}
    sc = d.get("scenarios") or {}

    if "decode_base" in sc and sc["decode_base"].get("median_tok_s"):
        yield {**base, "scenario": "decode_base", "metric": "decode_tok_s",
               "context_tokens": None, "value": sc["decode_base"]["median_tok_s"],
               "unit": "tok/s"}

    for p in (sc.get("decode_vs_ctx") or {}).get("points", []):
        if p.get("decode_tok_s"):
            yield {**base, "scenario": "decode_vs_ctx", "metric": "decode_tok_s",
                   "context_tokens": p["prompt_tokens"], "value": p["decode_tok_s"],
                   "unit": "tok/s", "relative_to_own_base": p.get("relative")}

    for p in (sc.get("prefill_vs_ctx") or {}).get("points", []):
        if p.get("prefill_tok_s"):
            yield {**base, "scenario": "prefill_vs_ctx", "metric": "prefill_tok_s",
                   "context_tokens": p["prompt_tokens"], "value": p["prefill_tok_s"],
                   "unit": "tok/s", "seconds": p.get("prefill_s")}

    if sc.get("request_toll", {}).get("fixed_toll_s") is not None:
        yield {**base, "scenario": "request_toll", "metric": "fixed_toll_s",
               "context_tokens": sc["request_toll"].get("context_tokens"),
               "value": sc["request_toll"]["fixed_toll_s"], "unit": "s"}

    ev = sc.get("slot_eviction") or {}
    if ev.get("turn2_prompt_tokens") is not None:
        yield {**base, "scenario": "slot_eviction", "metric": "turn2_reprefill_tokens",
               "context_tokens": ev.get("turn1_prompt_tokens"),
               "value": ev["turn2_prompt_tokens"], "unit": "tokens",
               "seconds_saved": ev.get("seconds_saved")}

    for key, cap in sc.items():
        if not key.startswith("capability"):
            continue
        lang = cap.get("lang", key.split(":")[-1])
        if cap.get("objective_pct") is not None:
            yield {**base, "scenario": "capability", "metric": "objective_pct",
                   "language": lang, "context_tokens": None,
                   "value": cap["objective_pct"], "unit": "%"}
        for tid, t in (cap.get("tasks") or {}).items():
            s = t.get("score") or {}
            if s.get("pct") is None:
                continue
            yield {**base, "scenario": "capability", "metric": "task_pct",
                   "language": lang, "task": tid, "scoring": s.get("kind"),
                   "context_tokens": None, "value": s["pct"], "unit": "%"}


def main() -> int:
    rows = []
    for f in sorted(RESULTS.glob("*/*/run.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        rows += list(rows_for(f.parent.parent.name, f.parent.name, d))
    for f in sorted(RESULTS.glob("*/*/sweep.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for r in d.get("results", []):
            if r.get("decode_tok_s"):
                rows.append({"date": f.parent.parent.name, "model": f.parent.name,
                             "build": r.get("build_info"), "backend": "vulkan",
                             "scenario": "flag_sweep", "metric": "decode_tok_s",
                             "variant": r["id"], "flags": r.get("variant_flags"),
                             "context_tokens": None, "value": r["decode_tok_s"],
                             "unit": "tok/s", "vs_baseline": r.get("vs_baseline"),
                             "memory_gb": r.get("memory_gb")})
    # extra experiments in their own JSON shapes (Nemotron context scale, etc.)
    for f in sorted(RESULTS.glob("*/*/context-scale.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        date = f.parent.parent.name; model = f.parent.name
        for pt in d.get("context_scale", []):
            if pt.get("decode_tok_s"):
                ctx = pt.get("prompt_tokens")
                rows.append({"date": date, "model": model,
                             "build": "b10665", "backend": "vulkan",
                             "scenario": "decode_vs_ctx", "metric": "decode_tok_s",
                             "context_tokens": ctx, "value": pt["decode_tok_s"],
                             "unit": "tok/s",
                             "relative_to_own_base": pt.get("retention")})
            if pt.get("prefill_tok_s"):
                rows.append({"date": date, "model": model,
                             "build": "b10665", "backend": "vulkan",
                             "scenario": "prefill_vs_ctx", "metric": "prefill_tok_s",
                             "context_tokens": pt.get("prompt_tokens"),
                             "value": pt["prefill_tok_s"], "unit": "tok/s",
                             "seconds": pt.get("prefill_s")})

    out = RESULTS / "measurements.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(rows)} measurements -> {out.relative_to(ROOT)}")
    import collections
    for k, v in sorted(collections.Counter(r["scenario"] for r in rows).items()):
        print(f"   {v:>4d}  {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
