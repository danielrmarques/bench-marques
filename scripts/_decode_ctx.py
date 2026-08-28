#!/usr/bin/env python3
"""Does decode fall off as context grows?

A real hole in the evidence: every health probe uses a short prompt, but the
agent workload lives at 29-34k. Strix Halo reports claim Vulkan degrades above
~4K while ROCm with Flash Attention stays stable above 8K. If that holds here
it matters a lot. If it does not, there is nothing to gain from switching
backends -- and switching would invalidate the whole calibration.

Prefill cost does NOT contaminate the number: we read predicted_per_second.

  _decode_ctx.py <base_url> [n_predict]
"""
from __future__ import annotations
import sys
from _http import BLOCK, completion

# (blocks of filler, human label) -- roughly 0.2k / 2k / 10k / 30k / 60k tokens
TARGETS = [(2, "~0.2k"), (18, "~2k"), (90, "~10k"), (270, "~30k"), (540, "~60k")]


def blocks_for(tokens: int) -> int:
    """Filler blocks needed to reach roughly `tokens` of prompt.

    Measured at ~58 tokens per block on this filler; the label is corrected
    afterwards from what the server actually reports, so an imprecise estimate
    here costs nothing.
    """
    return max(1, round(tokens / 58))


def run(base: str, n_predict: int = 200, targets=None) -> dict:
    points, baseline = [], None
    for blocks, label in (targets or TARGETS):
        prompt = "Context:\n" + BLOCK * blocks + "\nAnswer by counting from 1 to 200."
        try:
            r = completion(base, prompt, n_predict)
        except Exception as e:
            points.append({"label": label, "error": f"{type(e).__name__}: {str(e)[:70]}"})
            continue
        if baseline is None:
            baseline = r["decode_tok_s"]
        rel = r["decode_tok_s"] / baseline if baseline else 0
        # label from what was actually sent, not from the estimate
        label = f"~{r['prompt_tokens']/1000:.0f}k" if r["prompt_tokens"] >= 1000 \
            else f"~{r['prompt_tokens']}"
        points.append({"label": label, "prompt_tokens": r["prompt_tokens"],
                       "prefill_tok_s": round(r["prefill_tok_s"], 1),
                       "decode_tok_s": round(r["decode_tok_s"], 2),
                       "relative": round(rel, 4),
                       "wall_s": round(r["wall_s"], 1)})
    ok = [p for p in points if "relative" in p]
    worst = min(ok, key=lambda x: x["relative"]) if ok else None
    return {"points": points,
            "baseline_tok_s": round(baseline, 2) if baseline else None,
            "max_drop_pct": round((1 - worst["relative"]) * 100, 1) if worst else None,
            "worst_at": worst["label"] if worst else None,
            # <15% means the ROCm question is settled: not worth the switch
            "context_sensitive": bool(worst and worst["relative"] < 0.85)}


def main() -> int:
    base = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    print(f"{'target':>8s} {'prompt':>8s} {'prefill':>10s} {'decode':>10s} "
          f"{'vs base':>9s} {'wall':>8s}", flush=True)
    print("-" * 60, flush=True)
    res = run(base, n)
    for p in res["points"]:
        if "error" in p:
            print(f"{p['label']:>8s}  ERROR: {p['error']}", flush=True)
            continue
        print(f"{p['label']:>8s} {p['prompt_tokens']:8d} {p['prefill_tok_s']:9.1f} "
              f"{p['decode_tok_s']:9.2f} {p['relative']*100:8.0f}% "
              f"{p['wall_s']:7.1f}s", flush=True)
    if res["max_drop_pct"] is not None:
        print(f"\n  max drop: {res['max_drop_pct']:.0f}% at {res['worst_at']}")
        print("  -> decode DOES fall off with context. Worth testing ROCm."
              if res["context_sensitive"] else
              "  -> decode holds. Switching backends would gain nothing here.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
