#!/usr/bin/env python3
"""Resume /props do llama-server.  uso: _props.py <base_url>"""
import json, sys, urllib.request

def main() -> int:
    base = sys.argv[1].rstrip("/")
    try:
        with urllib.request.urlopen(base + "/props", timeout=8) as r:
            d = json.load(r)
    except Exception as e:
        print(f"  erro ao ler /props: {type(e).__name__}")
        return 1
    g = d.get("default_generation_settings") or {}
    modelo = (d.get("model_path") or "?").replace("\\", "/").split("/")[-1]
    print(f"  no ar      : {base}/v1")
    print(f"  modelo     : {modelo}")
    print(f"  slots      : {d.get('total_slots')} | ctx/slot: {g.get('n_ctx')}"
          f" | build: {d.get('build_info')}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
