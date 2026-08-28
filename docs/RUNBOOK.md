# Runbook

One complete run, from scratch, on a healthy machine. Estimate: **~3h30**.
Nothing here may be run in parallel — see "mistakes already made".

---

## Preconditions (blocking)

| check | how | why |
|---|---|---|
| **On AC power** | `status.sh` | on battery it suspends after 3 min idle |
| **Recent reboot, 0 standby** | `status.sh` | long standby costs ~30% and only a reboot restores it |
| **Nothing else consuming** | stop other clients | they compete for the same slots and bandwidth |
| **Probe above the floor** | `health.sh` | the final verdict; if it fails, reboot |

Evidence that this matters: on 2026-08-28 the machine slept 8.7 h on battery,
and the same model with the same config dropped from 21.90 to 14.99 tok/s. A
whole sweep was discarded.

---

## Phase 0 — Revalidate the calibration (~30 min, BLOCKING)

Every calibrated number — the `n=3` drafter setting, the 63% acceptance, the
health floor, the expected decode — was measured on build **b10588**. The binary
underneath all of them has since been replaced. Measuring anything else first
confuses "it is the model" with "it is the build".

```bash
python3 scripts/sweep.py --variants sweeps/qwen3.8-27b-q4.yaml \
  --url "$BENCH_URL" --model qwen3.8-27b-q4 \
  --serve-cmd '<your serve script> {flags}' --stop-cmd '<your stop script>' \
  --expect Qwen3.8-27B
```

If the optimum moved, update the configuration **before** anything else runs.
A single decode number on the current build already exists (23.79 tok/s), but
one number is not the n-sweep that justified the setting.

---

## Phase 1 — Speed (~60 min)

For **each** model:

1. `serve.sh <model>` then `health.sh`
2. **Base decode** — 3 probes of 200 tokens
3. **Prefill vs context** — 1k / 8k / 18k, unique prompt each time (no cache)
4. **Decode vs context** — `decode-vs-ctx.sh` (0.2k / 2k / 10k / 30k)
5. Memory footprint and load time (recorded by the sweep driver)
6. **Serving behaviour** — `slot_eviction` and `request_toll`

The last one matters more than it looks. There is a fixed ~4–5 s cost per
request that no drafter touches, so a 1.85× raw decode gain is worth 1.11× on a
100-token answer and *loses* below ~57 tokens — the common case in an agent
loop. A benchmark that only reports steady-state decode overstates what a user
experiences.

**Item 4 is the missing control.** We know Flash-Next drops 52% at 30k, but not
whether Qwen drops the same. Without it we cannot attribute the loss to the
model rather than the Vulkan backend.

---

## Phase 2 — Flag sweep (~25 min)

Baseline plus one variable at a time. For Flash-Next specifically:

| variant | hypothesis |
|---|---|
| `-ot per_layer_token_embd=CPU` | moves the PLE table off the GPU path. **Most promising** — we measured 9.5 GB/token against the ~6 the active parameters justify, and the gap is the PLE |
| `-b 512 -ub 64` | small micro-batch, from the DGX Spark profile |
| `--spec-type ngram-mod` | the only drafter available (the GGUF has no MTP) |
| combination of whichever win | |

Already **refuted** in a clean run (do not repeat): `--cache-type q4_0`
(neutral), `--spec-type draft-mtp` (will not start), `-np 1 -c 32768` (neutral),
`--jinja` (identical output), explicit `-fa on` (neutral).

---

## Phase 3 — Capability (~90 min)

Run **all models on the same tasks, on the same build, in the same session.**
Never compare against a historical number.

- `tasks/02` has **executable** verification: the code is extracted from the
  answer and run against 7 specification tests. Capability without judgment.
- `tasks/01`, `04`, `05` use text anchors — validated in both directions and
  across every model, so the regex is not fitted to one model's phrasing.
- `tasks/03` has no objective measure; it exists for blind human review.

---

## Phase 4 — KV persistence (~15 min)

`slot-cache.sh`: does restoring KV from disk beat re-processing the prompt? The
first turn costs 60–220 s and is the only cost the prefix cache does not cover.

---

## Phase 5 — Recording

Everything into `results/<date>/`: hardware, build, full flags, raw output, and
health probes **before and after** each model.

---

## Mistakes already made (do not repeat)

1. **Running two tests in parallel.** The second sweep restarted the server
   mid-run and destroyed the first one's 60k data point.
2. **Reusing one log file across variants.** The failing variant's error message
   was overwritten by the next one.
3. **Measuring without checking standby before AND after.** An entire sweep was
   discarded.
4. **Comparing different benchmarks.** SWE-bench Verified is not Pro.
5. **Trusting a published config with undeclared hardware.** Of five differences
   in a "recommended" configuration, five did not apply here.
6. **Assuming metadata equals capability.** The Ornith GGUF advertises MTP;
   measured, it is 28% *worse*.
7. **Leaving the harness outside version control.** It was lost entirely when a
   Downloads folder was cleaned. That is why this repository exists.
8. **Writing anchors that match your own phrasing.** The first anchor set needed
   six false-negative fixes, one of them systemic (a missing `re.DOTALL` meant
   no concept split across two lines was ever detected).
9. **Trusting a stop that was never confirmed.** A PowerShell `.Count` returns
   the string `"0"` when nothing is running, so an emptiness test never fired.
   The launcher reported success while the OLD model kept answering, and every
   measurement after it was of the wrong weights. `sweep.py` now refuses to
   start unless `/props` names the model that was asked for.
10. **Measuring what a stub cannot show.** A server that answers instantly
    produces a flat wall-time line, and the toll derived from it is arithmetic
    noise dressed as a result. `request_toll` marks that case degenerate rather
    than reporting it.
