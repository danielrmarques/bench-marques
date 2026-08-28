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
    # Everything here is pinned to slot 0: this scenario tests THAT slot's
    # persisted state, and letting the server route freely turns a restore into
    # an accidental cold prefill on the other slot -- which is exactly how the
    # first run of this scenario produced a false "not worth it".
    cold = completion(base, prompt, n_predict=4, cache_prompt=True, id_slot=0)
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
                   cache_prompt=True, id_slot=0)

    # 3b. THE CONTROL, and it is not optional. Measure cold again, after the
    # erase but BEFORE the restore. Without it, "restoring does not help" and
    # "erasing does not erase" produce identical numbers, and the first version
    # of this scenario could not tell them apart.
    control = completion(base, prompt, n_predict=4, cache_prompt=True, id_slot=0)
    out["control_prompt_tokens"] = control["prompt_tokens"]
    out["control_prefill_s"] = round(control["prefill_s"], 2)
    out["erase_works"] = control["prompt_tokens"] >= cold["prompt_tokens"] * 0.9
    try:
        post(f"{base}/slots/0?action=erase", {})
    except Exception:
        pass

    # 4. restore, then 5. re-issue the same prompt
    restored, restore_s = post(f"{base}/slots/0?action=restore",
                               {"filename": SLOT_FILE})
    warm = completion(base, prompt, n_predict=4, cache_prompt=True, id_slot=0)
    out["restore_s"] = round(restore_s, 2)
    # The server reports how many tokens it actually restored. Without this,
    # a restore that silently returns nothing looks identical to one that
    # worked and simply did not help.
    out["restored_tokens"] = int((restored or {}).get("n_restored") or 0)
    out["reprocessed_tokens"] = warm["prompt_tokens"]
    out["resume_prefill_s"] = round(warm["prefill_s"], 2)

    total = restore_s + warm["prefill_s"]
    out["restore_total_s"] = round(total, 2)
    ref = out["control_prefill_s"]          # compare against the CONTROL, which
                                            # is a genuine cold prefill on this
                                            # very slot, not against step 1
    out["speedup"] = round(ref / total, 2) if total else None
    out["worth_it"] = bool(total < ref * 0.5)
    # The server can report a successful restore and still re-prefill everything.
    # Say so explicitly rather than letting a 1.0x speedup imply the feature is
    # merely unhelpful.
    out["restore_reported_ok"] = out["restored_tokens"] > 0
    out["reuse_observed"] = warm["prompt_tokens"] < control["prompt_tokens"] * 0.5
    if out["restore_reported_ok"] and not out["reuse_observed"]:
        out["verdict"] = (
            "restore reports success and is fast, but a completion on the "
            "restored slot re-prefills the whole prompt: the KV is repopulated "
            "and NOT reused")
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
