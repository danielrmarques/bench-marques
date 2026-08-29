#!/usr/bin/env python3
"""Do the NPU and the GPU share memory bandwidth, or do they add?

The whole calibration in this repository rests on one number: ~205 GB/s, 80% of
the 256 GB/s theoretical ceiling of this machine's LPDDR5X. Every speed
prediction comes from `tok/s ~= 205 / GB-read-per-token`, and it was measured
with the GPU alone.

The NPU pulls from the SAME physical memory. So either:

  * they CONTEND -- aggregate throughput stays at the ceiling and each side
    slows by roughly what the other consumes. That promotes the 205 GB/s figure
    from "a GPU number" to "a property of the machine", true for any accelerator
    on it; or
  * they ADD -- the NPU has a path the GPU does not, aggregate exceeds the
    ceiling, and the rule is incomplete.

Either answer is worth having, which is why the experiment is worth running.

METHOD. Three phases, decode-bound throughout (decode is bandwidth-bound;
prefill is compute-bound and would measure the wrong thing):

  1. GPU alone, N repetitions      -> A
  2. NPU alone, N repetitions      -> B
  3. BOTH concurrently             -> A', B'

Read the result as the retention fractions A'/A and B'/B:

    A'/A + B'/B  ~= 1.0   full contention (one shared pipe)
    A'/A + B'/B  ~= 2.0   independent paths
    in between            partial sharing

This ratio form is deliberate: it needs no estimate of bytes-per-token for
either runtime, which would otherwise have to be inferred from two different
quantization formats and would carry the error into the conclusion.

  _npu_gpu_contention.py --gpu-url URL --npu-url URL --npu-model NAME
"""
from __future__ import annotations
import argparse
import json
import statistics
import sys
import threading
import time
import urllib.request

PROMPT = ("Explain in detail what a race condition is in concurrent "
          "programming and how to avoid one.")


def chat(url: str, model: str | None, n_predict: int, timeout: int = 600) -> dict:
    """One decode-bound request against an OpenAI-compatible endpoint."""
    body = {"messages": [{"role": "user", "content": PROMPT}],
            "temperature": 0, "max_tokens": n_predict, "stream": False}
    if model:
        body["model"] = model
    req = urllib.request.Request(url.rstrip("/") + "/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    wall = time.perf_counter() - t0
    u = d.get("usage") or {}
    out = u.get("completion_tokens") or 0
    return {"tokens": out, "wall_s": wall,
            "tok_s": (out / wall) if wall > 0 else 0.0}


def series(url, model, n_predict, reps, label, sink=None, until=None):
    """Fixed reps when measuring alone; loop until a deadline when measuring
    concurrently.

    The first version of this ran a fixed rep count on both sides at once. They
    finish at different speeds, so the faster side went idle and the slower
    side's last request ran UNOPPOSED -- inflating the apparent aggregate. The
    GPU samples showed it plainly: [33.89, 33.35, 44.55], that last one taken
    after the NPU had stopped. Concurrency has to be enforced by a shared clock,
    not by hoping both sides take the same time.
    """
    vals = []
    i = 0
    while True:
        if until is not None:
            if time.monotonic() >= until:
                break
        elif i >= reps:
            break
        i += 1
        t_start = time.monotonic()
        try:
            r = chat(url, model, n_predict)
        except Exception as e:
            print(f"    {label} rep {i}: ERROR {type(e).__name__}", flush=True)
            continue
        # only count a sample that finished INSIDE the overlap window
        if until is None or time.monotonic() <= until:
            vals.append(r["tok_s"])
    med = statistics.median(vals) if vals else None
    if sink is not None:
        sink[label] = {"median_tok_s": med, "samples": [round(v, 2) for v in vals],
                       "n": len(vals)}
    return med


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu-url", required=True)
    ap.add_argument("--npu-url", required=True)
    ap.add_argument("--npu-model", required=True)
    ap.add_argument("--gpu-model", default=None)
    ap.add_argument("--n-predict", type=int, default=200)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--window", type=int, default=90,
                    help="seconds of enforced overlap in the concurrent phase")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    res = {"n_predict": a.n_predict, "reps": a.reps}

    print("1. GPU alone", flush=True)
    gpu_alone = series(a.gpu_url, a.gpu_model, a.n_predict, a.reps, "gpu_alone", res)
    print(f"   {gpu_alone} tok/s\n", flush=True)

    print("2. NPU alone", flush=True)
    npu_alone = series(a.npu_url, a.npu_model, a.n_predict, a.reps, "npu_alone", res)
    print(f"   {npu_alone} tok/s\n", flush=True)

    if not (gpu_alone and npu_alone):
        print("one side produced no measurement; cannot compare", file=sys.stderr)
        return 1

    print(f"3. BOTH concurrently ({a.window}s of enforced overlap)", flush=True)
    both = {}
    deadline = time.monotonic() + a.window
    tg = threading.Thread(target=series,
                          args=(a.gpu_url, a.gpu_model, a.n_predict, 0,
                                "gpu_both", both, deadline))
    tn = threading.Thread(target=series,
                          args=(a.npu_url, a.npu_model, a.n_predict, 0,
                                "npu_both", both, deadline))
    # both loop until the same clock deadline, so neither runs unopposed
    tg.start(); tn.start(); tg.join(); tn.join()
    res.update(both)
    gpu_both = (both.get("gpu_both") or {}).get("median_tok_s")
    npu_both = (both.get("npu_both") or {}).get("median_tok_s")
    print(f"   GPU {gpu_both} tok/s ({both['gpu_both']['n']} amostras) | "
          f"NPU {npu_both} tok/s ({both['npu_both']['n']} amostras)\n", flush=True)

    if not (gpu_both and npu_both):
        print("concurrent phase incomplete", file=sys.stderr)
        return 1

    rg, rn = gpu_both/gpu_alone, npu_both/npu_alone
    total = rg + rn
    res.update({"gpu_retention": round(rg, 3), "npu_retention": round(rn, 3),
                "sum_of_retentions": round(total, 3)})
    verdict = ("independent paths — the NPU does not compete for the GPU's bandwidth"
               if total >= 1.75 else
               "full contention — one shared memory pipe, the ceiling is the machine's"
               if total <= 1.25 else
               "partial sharing")
    res["verdict"] = verdict

    print("=" * 62)
    print(f"  GPU  {gpu_alone:6.2f} -> {gpu_both:6.2f} tok/s   keeps {rg*100:5.1f}%")
    print(f"  NPU  {npu_alone:6.2f} -> {npu_both:6.2f} tok/s   keeps {rn*100:5.1f}%")
    print(f"\n  sum of retentions: {total:.2f}   (1.0 = one shared pipe, 2.0 = independent)")
    print(f"  -> {verdict}")

    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(res, indent=2))
        print(f"\n  written: {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
