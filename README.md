# bench-marques

Reproducible local-LLM benchmarks on **AMD Ryzen AI MAX+ 395 (Strix Halo)** with
llama.cpp / Vulkan.

This is not a table of numbers. It is the **method**, what was **refuted**, and
why. Much of the value is in what does *not* work — every refutation here cost a
measurement run, and saves yours.

It exists because there is very little public data for this architecture, and
because most numbers that circulate come from different hardware without saying
so. One "recommended" configuration we tested differed from ours in **five**
flags: none of the five improved anything here, and each failure has an
identified cause.

By [Daniel Marques](https://github.com/danielrmarques). The name is a pun on the
author's surname — bench-marques.

## Reference hardware

| | |
|---|---|
| CPU / GPU | AMD Ryzen AI MAX+ 395 / Radeon 8060S (unified memory) |
| RAM | 127 GB LPDDR5X-8000, 256-bit |
| **Measured effective bandwidth** | **205 GB/s** (80% of the 256 GB/s theoretical) |
| Usable weight budget | ~110 GB |
| Backend | Vulkan (llama.cpp) |
| OS | Windows 11 Pro + WSL2 |

## The rule that predicts speed on this machine

```
MoE:   tok/s ~= 205 / (1.0 GB per billion ACTIVE parameters)
Dense: tok/s ~= 205 / (file size in GB)
```

Validated on 4 models within 10% error, including outside its domain (different
backend, different quantization: predicted 41.9, measured 39.53).

**Where it FAILS:** models with per-layer embeddings. On Qwen3.8-Flash-Next it
predicted 34 tok/s and the measurement was 21.5 — **58% over**, because the
hash-addressed PLE table does not show up in the active-parameter count.

## Layout

```
scripts/       portable measurement tooling
tasks/         capability evaluation scenarios (English)
tasks/pt-BR/   the same scenarios in Portuguese
results/       raw measurements, one folder per run
docs/          method, pitfalls, and the record of what was refuted
```

The scenarios ship in two languages because a model's score is not
language-invariant, and the original measurements were taken in Portuguese.
English is the default; if you compare against a published number here, use
the same variant it was produced with.

### Scoring

Two of the five scenarios are scored without human judgment:

- **Task 02** runs the generated code against 7 specification tests
  (`scripts/check_executable.py`). Either it passes or it does not.
- **Tasks 01, 04 and 05** use text anchors (`scripts/anchors.py`) that detect
  whether the required *concept* appeared. This is a floor, not a grade — a
  text can cite the right constraint and still conclude nonsense.

Task 03 has no objective measure: a multi-file plan cannot be checked by term
presence.

Both scorers have versioned tests that validate them **in both directions** —
a good answer must score, and a plausible-but-wrong answer must not:

```bash
cd scripts && python3 test_anchors.py && python3 test_executable.py
```

That second direction is not ceremony. It caught an anchor that accepted
"we do not have enough capacity" as evidence the model had ruled capacity out,
and a test set where the deliberately buggy code scored 5/7 because the chosen
numbers happened to hide the rounding bug.

## Running it

`scenarios.yaml` is the catalogue: every scenario states its question, its
method, its artifact, and what it decides. It also carries the standing audit
of what has and has not been measured, so a gap does not depend on anyone
remembering it.

```bash
export BENCH_URL=http://127.0.0.1:8080     # where llama-server answers

# scenarios reachable over HTTP against an already-served model
python3 scripts/runner.py --url "$BENCH_URL" --model qwen3.8-27b-q4 \
  --scenarios decode_base,prefill_vs_ctx,decode_vs_ctx,slot_eviction,request_toll,capability \
  --floor 14.0

# scenarios that need the server restarted between variants
python3 scripts/sweep.py --variants sweeps/qwen3.8-27b-q4.yaml \
  --url "$BENCH_URL" --model qwen3.8-27b-q4 \
  --serve-cmd '<your serve script> {flags}' --stop-cmd '<your stop script>' \
  --expect Qwen3.8-27B
```

Both write to `results/<date>/<model>/`, keeping the raw answers alongside the
scores. `--floor` aborts before wasting an hour if the opening health probe is
below the machine's known-good threshold.

The harness enforces the things that are easy to promise and easy to forget:
scenarios run strictly serially, health is probed before *and* after, a run
that degraded more than 15% mid-way is marked invalid rather than published,
each sweep variant gets its own log file, and a sweep refuses to start unless
the server reports the model that was actually requested.

## Contributing data

If you have Strix Halo (or nearby hardware) and want to compare, the tooling in
`scripts/` is portable. What we ask alongside any number:

- **exact model and quantization** (the GGUF filename)
- **llama.cpp build** and backend (Vulkan / ROCm / CUDA)
- **the full server command line**
- **machine state**: on AC power? how many standby cycles since boot?
- **prefill and decode reported separately**, each with its context size

A number without that context is not comparable — which is precisely the problem
this repository exists to fix.

## License

MIT — Copyright (c) 2026 Daniel Marques. See [LICENSE](LICENSE).
