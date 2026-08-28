#!/usr/bin/env python3
"""Re-processing the prompt vs restoring a slot's KV from disk.

Turn 1 of every session is the only cost the prefix cache does not cover: that
cache lives in slot RAM and dies with the process. If restoring from disk is
much cheaper, the cost disappears -- the same win LMCache advertises, without
changing inference stacks.

  _slot_cache.py <base_url> [blocks]

Requires a server started with --slot-save-path.
"""
from __future__ import annotations
import sys
from _http import BLOCK, completion, post

SLOT_FILE = "bench-slot-cache-probe"


def run(base: str, blocks: int = 90) -> dict:
    base = base.rstrip("/")
    prompt = "Context:\n" + BLOCK * blocks + "\nAnswer: ok"
    out: dict = {"blocks": blocks}

    # 1. cold prefill -- what turn 1 of a fresh session actually costs
    cold = completion(base, prompt, n_predict=4, cache_prompt=True)
    out["cold_prompt_tokens"] = cold["prompt_tokens"]
    out["cold_prefill_s"] = round(cold["prefill_s"], 2)

    # 2. save that slot's KV
    try:
        _, save_s = post(f"{base}/slots/0?action=save", {"filename": SLOT_FILE})
        out["save_s"] = round(save_s, 2)
    except Exception as e:
        out["error"] = (f"save failed ({type(e).__name__}); the server needs "
                        f"--slot-save-path")
        return out

    # 3. clear it, standing in for a new session or a restarted process
    try:
        post(f"{base}/slots/0?action=erase", {})
    except Exception:
        completion(base, "an entirely unrelated subject", n_predict=4,
                   cache_prompt=True)

    # 4. restore, then 5. re-issue the same prompt
    _, restore_s = post(f"{base}/slots/0?action=restore", {"filename": SLOT_FILE})
    warm = completion(base, prompt, n_predict=4, cache_prompt=True)
    out["restore_s"] = round(restore_s, 2)
    out["reprocessed_tokens"] = warm["prompt_tokens"]
    out["resume_prefill_s"] = round(warm["prefill_s"], 2)

    total = restore_s + warm["prefill_s"]
    out["restore_total_s"] = round(total, 2)
    out["speedup"] = round(cold["prefill_s"] / total, 2) if total else None
    out["worth_it"] = bool(total < cold["prefill_s"] * 0.5)
    return out


def main() -> int:
    r = run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 90)
    if "error" in r:
        print(f"  {r['error']}")
        return 1
    print(f"  cold prefill        : {r['cold_prefill_s']:7.1f}s "
          f"({r['cold_prompt_tokens']} tokens)")
    print(f"  restore + resume    : {r['restore_total_s']:7.1f}s "
          f"(restore {r['restore_s']}s + {r['resume_prefill_s']}s)")
    if r["worth_it"]:
        print(f"  -> WORTH IT: {r['speedup']}x faster. Persisting KV removes the "
              f"turn-1 cost.")
    elif r["speedup"] and r["speedup"] > 1:
        print(f"  -> modest: {r['speedup']}x.")
    else:
        print("  -> NOT worth it: restoring costs as much as re-processing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
