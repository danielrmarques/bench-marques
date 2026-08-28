#!/usr/bin/env python3
"""Uma sonda de decode.  uso: _probe.py <base_url> [n_predict]
Prints 'tok/s' or 'error'. cache_prompt=false so prefill is not inherited."""
import json, sys, urllib.request

def main() -> int:
    base = sys.argv[1].rstrip("/")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    body = json.dumps({
        "prompt": "Explique em detalhe o que e uma condicao de corrida em "
                  "programacao concorrente e como evita-la.",
        "n_predict": n, "temperature": 0, "seed": 42, "cache_prompt": False,
    }).encode()
    req = urllib.request.Request(base + "/completion", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            t = (json.load(r).get("timings") or {})
    except Exception as e:
        print(f"error:{type(e).__name__}")
        return 1
    print(f"{t.get('predicted_per_second', 0):.2f}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
