"""The fixed per-request cost that no drafter touches.

Measured before: 29 tokens cost 3.92 s and 64 tokens cost 4.03 s. Almost all of
that is not per-token work -- it is reading the weights for a tiny batch. It
scales as roughly 4.0 s + 0.11 s per 1k tokens of context.

This is why a 1.85x raw decode gain is worth only 1.11x on a 100-token answer,
and why the drafter LOSES below ~57 tokens. Any speed claim that ignores this
overstates what a user actually experiences in an agent loop, where short tool
calls are the common case.

  _request_toll.py <base_url> [blocks]
"""
from __future__ import annotations
import sys
from _http import BLOCK, completion

LENGTHS = [29, 64, 200]


def run(base: str, blocks: int = 2) -> dict:
    prompt = "Context:\n" + BLOCK * blocks + "\nAnswer by counting upward."
    points = []
    for n in LENGTHS:
        r = completion(base, prompt, n_predict=n)
        points.append({"n_predict": n,
                       "prompt_tokens": r["prompt_tokens"],
                       "generated": r["generated_tokens"],
                       "wall_s": round(r["wall_s"], 2),
                       "decode_tok_s": round(r["decode_tok_s"], 2)})
    # Two points give the line: slope is real per-token cost, intercept is toll.
    a, b = points[0], points[-1]
    dn = (b["generated"] or b["n_predict"]) - (a["generated"] or a["n_predict"])
    slope = (b["wall_s"] - a["wall_s"]) / dn if dn else 0
    out = {"points": points, "context_tokens": points[0]["prompt_tokens"],
           "note": ("the toll is paid once per request regardless of answer "
                    "length; short agent tool-calls pay it in full")}
    # A non-positive slope means longer answers did not take longer, which is
    # not a fast machine -- it is a broken measurement (a stub server, a
    # truncated generation, a clock with no resolution). Reporting an intercept
    # from it would look like a real toll.
    if slope <= 0:
        out["degenerate"] = ("wall time did not grow with answer length; "
                             "no toll can be derived from these points")
        out["fixed_toll_s"] = None
        out["marginal_tok_s"] = None
        return out
    out["fixed_toll_s"] = round(a["wall_s"] - slope * a["generated"], 2)
    out["marginal_tok_s"] = round(1 / slope, 2)
    return out


def main() -> int:
    r = run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2)
    print(f"{'n_predict':>10s} {'generated':>10s} {'wall':>8s} {'decode':>9s}")
    print("-" * 40)
    for p in r["points"]:
        print(f"{p['n_predict']:10d} {p['generated']:10d} {p['wall_s']:7.2f}s "
              f"{p['decode_tok_s']:8.2f}")
    if r.get("degenerate"):
        print(f"\n  DEGENERATE: {r['degenerate']}")
        return 1
    print(f"\n  fixed toll per request : {r['fixed_toll_s']}s")
    print(f"  marginal rate          : {r['marginal_tok_s']} tok/s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
