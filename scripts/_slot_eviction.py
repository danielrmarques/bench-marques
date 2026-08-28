#!/usr/bin/env python3
"""Does a tiny auxiliary request steal the slot holding the conversation?

This is the highest-impact serving finding we have, and it had no script.

With one slot, any short request (a session title, a compaction) evicts the
conversation's KV and the next turn re-prefills everything -- around 200 s,
repeatedly. Two slots alone do NOT fix it: the server picks a slot by prefix
similarity with a default threshold of 0.10, and the chat template's shared
preamble already scores 0.176. A 17-token request wins a slot holding 13k of
warm context.

A plain decode probe cannot see any of this. It needs two requests of very
different lengths, in order.

  _slot_eviction.py <base_url> [blocks]

Interpretation: turn 2 should re-prefill almost nothing. If it re-prefills the
whole prompt, the conversation's slot was taken -- raise --slot-prompt-similarity.
"""
from __future__ import annotations
import sys
from _http import BLOCK, completion

# Deliberately shares the opening of the long prompt: that shared preamble is
# precisely what makes a short request score high enough to steal the slot.
SHORT = "Context:\nSummarize the above in three words."


def run(base: str, blocks: int = 120) -> dict:
    long_prompt = "Context:\n" + BLOCK * blocks + "\nAnswer: ok"

    turn1 = completion(base, long_prompt, n_predict=4, cache_prompt=True)
    aux = completion(base, SHORT, n_predict=8, cache_prompt=True)
    turn2 = completion(base, long_prompt, n_predict=4, cache_prompt=True)

    kept = turn2["prompt_tokens"] < turn1["prompt_tokens"] * 0.25
    return {
        "blocks": blocks,
        "turn1_prompt_tokens": turn1["prompt_tokens"],
        "turn1_prefill_s": round(turn1["prefill_s"], 1),
        "aux_prompt_tokens": aux["prompt_tokens"],
        "turn2_prompt_tokens": turn2["prompt_tokens"],
        "turn2_prefill_s": round(turn2["prefill_s"], 1),
        "seconds_saved": round(turn1["prefill_s"] - turn2["prefill_s"], 1),
        "cache_survived": kept,
    }


def main() -> int:
    r = run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 120)
    print(f"  turn 1 (cold)      : {r['turn1_prompt_tokens']:>6} tok / "
          f"{r['turn1_prefill_s']:.1f}s")
    print(f"  auxiliary request  : {r['aux_prompt_tokens']:>6} tok")
    print(f"  turn 2 (same text) : {r['turn2_prompt_tokens']:>6} tok / "
          f"{r['turn2_prefill_s']:.1f}s")
    print()
    if r["cache_survived"]:
        print(f"  -> the conversation KEPT its slot; {r['seconds_saved']:.1f}s saved.")
    else:
        print("  -> the conversation LOST its slot: turn 2 re-prefilled the whole")
        print("     prompt. Raise --slot-prompt-similarity (0.6 works here).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
