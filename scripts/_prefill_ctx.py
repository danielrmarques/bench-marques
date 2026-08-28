#!/usr/bin/env python3
"""Prefill throughput against prompt size.

Separate from decode because the two are bound by different things: prefill is
compute-bound and saturates, decode is memory-bandwidth-bound. A model can win
on one and lose on the other -- Flash-Next does exactly that.

Every prompt is unique, so no measurement inherits a warm cache.

  _prefill_ctx.py <base_url>
"""
from __future__ import annotations
import sys
from _http import BLOCK, completion

TARGETS = [(9, "~1k"), (72, "~8k"), (160, "~18k")]


def run(base: str, targets=None) -> dict:
    points = []
    for i, (blocks, label) in enumerate(targets or TARGETS):
        # a unique marker per call defeats any prefix cache
        prompt = (f"# run marker {i}-{label}\nContext:\n" + BLOCK * blocks
                  + "\nAnswer with the single word: ok")
        try:
            r = completion(base, prompt, n_predict=4)
        except Exception as e:
            points.append({"label": label, "error": type(e).__name__})
            continue
        points.append({"label": label, "prompt_tokens": r["prompt_tokens"],
                       "prefill_tok_s": round(r["prefill_tok_s"], 1),
                       "prefill_s": round(r["prefill_s"], 1)})
    ok = [p for p in points if "prefill_tok_s" in p]
    peak = max(ok, key=lambda x: x["prefill_tok_s"]) if ok else None
    return {"points": points,
            "peak_tok_s": peak["prefill_tok_s"] if peak else None,
            "peak_at": peak["label"] if peak else None,
            # prefill that falls after its peak means it is degrading, not saturating
            "degrades_after_peak": bool(
                ok and peak and ok[-1]["prefill_tok_s"] < peak["prefill_tok_s"] * 0.95
                and ok[-1] is not peak)}


def main() -> int:
    res = run(sys.argv[1])
    print(f"{'target':>8s} {'prompt':>8s} {'prefill tok/s':>15s} {'seconds':>9s}")
    print("-" * 44)
    for p in res["points"]:
        if "error" in p:
            print(f"{p['label']:>8s}  ERROR: {p['error']}")
            continue
        print(f"{p['label']:>8s} {p['prompt_tokens']:8d} "
              f"{p['prefill_tok_s']:15.1f} {p['prefill_s']:8.1f}s")
    if res["peak_tok_s"]:
        print(f"\n  peak {res['peak_tok_s']} tok/s at {res['peak_at']}"
              + ("  -- and it DEGRADES beyond that, it does not merely saturate"
                 if res["degrades_after_peak"] else "  -- saturates, does not degrade"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
