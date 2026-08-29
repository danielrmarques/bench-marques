#!/usr/bin/env python3
"""Run the capability scenarios against a served model and score them.

  _capability.py <base_url> [--lang en|pt-BR] [--tasks 01,04] [--max-tokens N]

Scoring is deliberately mixed, because the tasks are not the same kind of thing:

  task 02          executable -- the code is extracted and run against 7 tests
  tasks 01, 04, 05 anchors    -- did the required concept appear at all
  task 03          unscored   -- kept for blind human review

The anchors are a FLOOR, not a grade. A text can name the right constraint and
still conclude nonsense. Anything that claims to rank models on reasoning
quality from a regex is lying; this only rules out the models that never got
near the concept.
"""
from __future__ import annotations
import argparse
import json
import re
import secrets
import sys
import time
import urllib.request
from pathlib import Path

from anchors import ANCHORS
from check_executable import evaluate as run_executable_tests

ROOT = Path(__file__).resolve().parent.parent
TASK_IDS = ["01", "02", "03", "04", "05"]


def task_files(lang: str) -> dict[str, Path]:
    d = ROOT / "tasks" if lang == "en" else ROOT / "tasks" / lang
    out = {}
    for p in sorted(d.glob("*.md")):
        m = re.match(r"(\d{2})-", p.name)
        if m:
            out[m.group(1)] = p
    return out


def ask(base: str, prompt: str, max_tokens: int, timeout: int = 1800) -> dict:
    """One chat completion. Returns text plus the server's own timings."""
    body = json.dumps({
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0, "seed": 42, "max_tokens": max_tokens,
        # belt and braces: some templates default reasoning ON, which burns the
        # budget and returns empty content with finish_reason: length
        "reasoning_effort": "none",
    }).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/v1/chat/completions", data=body,
        headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    wall = time.perf_counter() - t0
    ch = (d.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    u = d.get("usage") or {}
    return {
        "text": msg.get("content") or "",
        "reasoning_len": len(msg.get("reasoning_content") or ""),
        "finish_reason": ch.get("finish_reason"),
        "completion_tokens": u.get("completion_tokens"),
        "prompt_tokens": u.get("prompt_tokens"),
        "wall_s": round(wall, 1),
    }


def score(task_id: str, text: str) -> dict:
    """Objective score for one answer, or None where none exists."""
    if task_id == "02":
        v = run_executable_tests(text)
        return {"kind": "executable", "passed": v["passed"], "total": 7,
                "pct": round(100 * v["passed"] / 7, 1),
                "failed": sorted(k for k, ok in v.get("tests", {}).items() if not ok),
                "extraction_error": v.get("error")}
    for key, fn in ANCHORS.items():
        if key.startswith(task_id):
            hits = {k: v for k, v in fn(text).items() if not k.startswith("_")}
            n = sum(hits.values())
            return {"kind": "anchors", "passed": n, "total": len(hits),
                    "pct": round(100 * n / len(hits), 1),
                    "missed": [k for k, v in hits.items() if not v]}
    return {"kind": "unscored", "passed": None, "total": None, "pct": None}


def run(base: str, lang: str = "en", only: list[str] | None = None,
        max_tokens: int = 2048, fixed_nonce: str | None = None) -> dict:
    files = task_files(lang)
    results = {}
    for tid in (only or TASK_IDS):
        p = files.get(tid)
        if not p:
            results[tid] = {"error": f"task {tid} not found for lang={lang}"}
            continue
        # Each run gets a fresh nonce. The tasks carry a {{NONCE}} placeholder
        # so an identical prompt is never sent twice: it defeats a server-side
        # prompt cache returning a stored answer, and makes a memorized answer
        # visible. Sending the placeholder literally, as this did at first,
        # gets the signalling without any of the protection.
        # A random nonce defeats memorization for a standalone run. For a
        # controlled A/B between two models a FIXED nonce is what you want: both
        # see an identical prompt, so the score delta is the model, not the
        # prompt drift the random nonce would otherwise inject (~4 points,
        # measured -- one anchor on one task flipping between runs).
        nonce = fixed_nonce or secrets.token_hex(8)
        prompt = p.read_text(encoding="utf-8").replace("{{NONCE}}", nonce)
        try:
            a = ask(base, prompt, max_tokens)
        except Exception as e:
            results[tid] = {"task": p.name, "nonce": nonce,
                            "error": f"{type(e).__name__}: {str(e)[:90]}"}
            continue
        s = score(tid, a["text"])
        # An empty answer that was cut off is a config failure, not a capability
        # result -- flag it loudly instead of recording a legitimate-looking 0.
        suspect = (not a["text"].strip()) or (
            a["finish_reason"] == "length" and a["reasoning_len"] > 0)
        results[tid] = {"task": p.name, "nonce": nonce, "score": s,
                        "answer": a["text"],
                        "finish_reason": a["finish_reason"],
                        "completion_tokens": a["completion_tokens"],
                        "prompt_tokens": a["prompt_tokens"],
                        "reasoning_len": a["reasoning_len"],
                        "wall_s": a["wall_s"],
                        "invalid_run": suspect}
    scored = [r["score"] for r in results.values()
              if "score" in r and r["score"]["pct"] is not None
              and not r.get("invalid_run")]
    return {"lang": lang, "tasks": results,
            "objective_pct": round(sum(s["pct"] for s in scored) / len(scored), 1)
            if scored else None,
            "scored_tasks": len(scored)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--tasks", default="")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    only = [t.strip() for t in a.tasks.split(",") if t.strip()] or None
    res = run(a.base_url, a.lang, only, a.max_tokens)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    for tid, r in res["tasks"].items():
        if "error" in r:
            print(f"  {tid}  ERROR: {r['error']}")
            continue
        s = r["score"]
        flag = "  <-- INVALID (empty or truncated)" if r["invalid_run"] else ""
        shown = "n/a" if s["pct"] is None else f"{s['passed']}/{s['total']} ({s['pct']}%)"
        print(f"  {tid}  {s['kind']:>10s}  {shown:>16s}  {r['wall_s']:>6.1f}s{flag}")
    if res["objective_pct"] is not None:
        print(f"\n  objective capability: {res['objective_pct']}% "
              f"over {res['scored_tasks']} scored tasks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
