# Findings

Everything here was measured on the reference hardware. Where something was
refuted, the refutation is recorded alongside — what does *not* work is usually
worth more than what does.

---

## The machine

### Standby degrades inference 30–75%, and only a reboot restores it

The trigger is **Modern Standby**, not uptime. Restarting llama-server does not
help (tested with a fresh process: same degraded speed).

| state | Qwen3.8-27B Q4 decode |
|---|---|
| after boot | 21.6–23.8 tok/s |
| after 5 **short** cycles (45 s to 3 min) | 20.8 — **no degradation** |
| after 6 cycles | 8.2 |
| after one 8.7-hour cycle | 15.0 |
| 16.4 h uptime, zero standby | 21.7 — **no degradation** |

**Duration** appears to matter more than count, but that is a hypothesis: few
data points. What *is* established is that standby is the trigger and uptime is
not.

`Sleep after` is 0 on AC and 180 s on battery; the firmware only offers S0 Low
Power Idle. **Staying on AC prevents the problem entirely.**

Detect it: Kernel-Power events 506 (enter) and 507 (exit) since boot.

---

## Serving

### One slot lets an auxiliary call destroy the conversation's cache

With a single slot, any short request (session title, compaction) evicts the
main conversation's KV, and the next turn re-prefills the whole prompt — ~200 s
lost, repeatedly.

**Two slots alone do NOT fix it.** The server picks a slot by prefix similarity
with a default threshold of **0.10**, and the chat template's shared preamble
already scores 0.176: a **17-token** request steals the slot holding 13k of warm
context.

| config | 2nd-turn prefill of the conversation |
|---|---|
| 1 slot | 13,232 tok / 85 s |
| 2 slots | 13,232 tok / 85 s |
| **2 slots + `-sps 0.6`** | **25 tok / 5.1 s** |

### Reasoning left on silently invalidates measurements

A client that does not send `reasoning_effort` inherits the template default.
Measured: 1200 tokens burned into `reasoning_content` with **empty** `content`
and `finish_reason: length`. With reasoning off: 411 tokens, complete answer,
48% faster.

Lock it server-side with `--reasoning off` — that covers every client.

### What does NOT help (refuted)

| flag | result |
|---|---|
| `-fa on/off` | flash attention is already on; `off` will not even start with a quantized V cache |
| `--cache-type f16` vs `q8_0` | identical |
| `-c 16384` vs `65536` | identical |
| `-ub 2048 -b 4096` | first turn **9% worse** |
| `--cache-ram` | the RAM prompt cache costs 0.6 s/turn and returns nothing — use `0` |
| `ngram-cache` | **disastrous**: 0.38×–0.55×, ~9% acceptance |
| `ngram-mod` alone | pathological: >30 min for 1200 tokens |

---

## Drafters

### Metadata is not capability

The GGUF tells you whether a model **has** an MTP head, not whether it **helps**.

| model | acceptance | effect |
|---|---|---|
| Qwen3.8-27B Q4 | 63% (n=3) | **1.85×** |
| Ornith-1.5-35B | 32% | **0.72× — 28% WORSE** |

### The MTP optimum is n=3, not n=2

Higher acceptance is not the criterion — n=3 drafts more per round.

| n | acceptance | decode |
|---|---|---|
| 2 | 73.6% | 20.72 |
| **3** | 63.3% | **21.59** |
| 4 | 54.4% | 16.87 |

### Real per-turn gain is smaller than raw decode gain

There is a **fixed ~4–5 s toll per request** the drafter does not touch: 29
tokens cost 3.92 s and 64 tokens cost 4.03 s — that is reading the weights for a
tiny batch, not per-token work. It scales as ~4.0 s + 0.11 s per 1k tokens of
context.

With the toll included, MTP is worth 1.11× on a 100-token answer and 1.58× on a
1500-token one — not 1.85×. Below ~57 tokens it **loses**.

---

## The NPU

Measured with the **same model** on both paths (Qwen3-8B via Lemonade):

| | NPU hybrid | pure GPU | winner |
|---|---|---|---|
| prefill | 420.3 tok/s | 301.3 tok/s | NPU 1.39× |
| decode | 18.20 tok/s | 39.53 tok/s | **GPU 2.17×** |

AMD advertises 2.3× TTFT; we measured 1.39×. The hybrid only pays off when the
prompt is **>32×** the answer length.

Decode cannot improve: the NPU shares the same LPDDR5X, and we are already at
80% of the bandwidth ceiling.

---

## Models

| model | active | weights | decode | prefill @18k |
|---|---|---|---|---|
| Qwen3.8-27B Q4 (MTP n=3) | 27B | 16.4 GB | **23.8** | ~150 |
| Qwen3.8-Flash-Next IQ4_XS | 6B | 87.3 GB | 21.5 | 125 |
| Ornith-1.5-35B (no drafter) | 3B | 20.2 GB | 61.8 | 398 |

### Flash-Next decode falls off with context

| context | decode | vs base |
|---|---|---|
| 149 | 15.48 | 100% |
| 1,205 | 11.08 | 72% |
| 5,957 | 9.32 | 60% |
| 17,837 | **7.43** | **48%** |

**The control run on Qwen is still missing** — without it we cannot say whether
this is the model or the Vulkan backend.

### Models evaluated and rejected without downloading

| model | why |
|---|---|
| Kimi K2.6 (1T / 32B) | Q4 = 600 GB, Q2 = 350 GB; does not fit in 110 GB |
| GLM-5.3-Flash (321B / 18B) | architecture not in mainline; ~190 GB; 18B active would give ~11 tok/s |
| Qwen3-Coder-Next (80B / 3B) | 17.4 points **below** Qwen3.8-27B on SWE-bench **Pro** |

Coder-Next was nearly recommended by mistake: its SWE-bench **Verified** score
(74.2) was quoted against nothing comparable. Verified and Pro are different
benchmarks.
