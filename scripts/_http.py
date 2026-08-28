#!/usr/bin/env python3
"""Minimal HTTP helpers shared by the scenario modules.

Deliberately stdlib-only: a benchmark harness that needs its own dependency
tree is one more thing that can differ between two machines being compared.
"""
from __future__ import annotations
import json
import time
import urllib.request

# Filler that survives tokenization without being compressible into nothing.
# Real code, so token counts resemble the agent workload being modelled.
BLOCK = ("def process(record, client, attempts=3):\n"
         "    for i in range(attempts):\n"
         "        try:\n"
         "            return client.send(record, timeout=30)\n"
         "        except TimeoutError:\n"
         "            continue\n"
         "    return None\n"
         "# filler comment to take up context tokens\n")


def post(url: str, body: dict | None = None, timeout: int = 2400) -> tuple[dict, float]:
    """POST JSON, returning (parsed body, wall-clock seconds)."""
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r), time.perf_counter() - t0


def completion(base: str, prompt: str, n_predict: int = 200,
               cache_prompt: bool = False, timeout: int = 2400,
               id_slot: int | None = None) -> dict:
    """One /completion call, returning the server's own timings plus wall time.

    cache_prompt defaults to False so a measurement never silently inherits
    prefill from the previous one -- that mistake makes a slow model look fast.
    """
    body = {"prompt": prompt, "n_predict": n_predict, "temperature": 0,
            "seed": 42, "cache_prompt": cache_prompt}
    # Pinning the slot matters wherever a specific slot's state is under test:
    # with --parallel 2 the server picks a slot by prefix similarity, so a
    # request can land on the slot that was NOT the one just restored, and the
    # measurement silently becomes "cold prefill" again.
    if id_slot is not None:
        body["id_slot"] = id_slot
    d, wall = post(base.rstrip("/") + "/completion", body, timeout)
    t = d.get("timings") or {}
    return {
        "prompt_tokens": int(t.get("prompt_n") or 0),
        "generated_tokens": int(t.get("predicted_n") or 0),
        "prefill_tok_s": float(t.get("prompt_per_second") or 0),
        "decode_tok_s": float(t.get("predicted_per_second") or 0),
        "prefill_s": float(t.get("prompt_ms") or 0) / 1000,
        "wall_s": wall,
        "content": d.get("content") or "",
    }


def props(base: str) -> dict:
    with urllib.request.urlopen(base.rstrip("/") + "/props", timeout=8) as r:
        return json.load(r)
