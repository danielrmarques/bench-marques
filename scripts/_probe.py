#!/usr/bin/env python3
"""A single decode probe.  usage: _probe.py <base_url> [n_predict]

Prints tok/s, or 'error'. This is the cheapest signal that the machine is in a
state worth measuring at all.
"""
from __future__ import annotations
import sys
from _http import completion

PROMPT = ("Explain in detail what a race condition is in concurrent "
          "programming and how to avoid one.")


def run(base: str, n_predict: int = 200) -> dict:
    r = completion(base, PROMPT, n_predict)
    return {"decode_tok_s": round(r["decode_tok_s"], 2),
            "generated_tokens": r["generated_tokens"],
            "wall_s": round(r["wall_s"], 2)}


def main() -> int:
    try:
        r = run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 200)
    except Exception as e:
        print(f"error:{type(e).__name__}")
        return 1
    print(f"{r['decode_tok_s']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
