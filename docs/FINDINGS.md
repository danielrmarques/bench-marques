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
| decode | 18.20 tok/s | 39.53 tok/s | GPU 2.17× |

AMD advertises 2.3× TTFT; we measured 1.39×. The hybrid only pays off when the
prompt is **>32×** the answer length.

**That 2.17× is a property of that model, not of the NPU.** Re-measured later
with Llama-3.2-3B on both paths, the GPU's decode advantage was 1.56×
(92.30 vs 59.2 tok/s). Quoting a single ratio as "the NPU is 2.17× slower"
would be wrong; it depends on what you run.

### Running the NPU and the GPU together does not add bandwidth

The obvious hope — put one workload on the NPU and another on the GPU, and get
both — was tested directly with the **same model on both paths** (Llama-3.2-3B,
GGUF Q4_K_M on the GPU, the hybrid ONNX build on the NPU), each looping for a
clock-enforced 120 s overlap.

| | tok/s | GB/s |
|---|---|---|
| GPU alone | 84.02 | 170 |
| NPU alone | 59.83 | 121 |
| **both concurrently** | **95.60** | **193** |
| if the paths were independent | 143.85 | 291 |
| **the machine's measured ceiling** | | **205** |

**The aggregate stops at 94% of the ceiling.** A single GPU stream uses 170 of
the 205 GB/s and leaves about 17% idle; the NPU fills that gap and then both
hit the wall. The 1.14× gain is the same 1.15× that a *second GPU stream*
produces, so the NPU is not contributing a path — it is one more consumer of
the same pipe.

This promotes `tok/s ≈ 205 / GB-read-per-token` from a GPU calibration to a
**property of the machine**, and it explains with one mechanism what had looked
like four separate refutations: the PLE offload that moved 26.8 GB for a 2%
loss, `--cpu-moe` being inert, KTransformers having no CPU-RAM tier to exploit,
and now the NPU. On unified memory there is one pipe, and no placement trick
gets around it.

Margin: the NPU runs ONNX and the GPU GGUF, so bytes-per-token are close but
not identical — call it ±15%, which puts the aggregate between 164 and 222
GB/s. Consistent with 205, nowhere near 291.

### ROCm does not work under WSL2 on this machine (7.0.2 and 7.0.3)

Attempting to reach a hardware-specific runtime — a Flash-Next build compiled
for gfx1151's IU4 WMMA path — required ROCm, which our Vulkan-on-Windows stack
does not use. It does not install.

The failure chain, each step verified:

1. `amdgpu-install --usecase=rocm --no-dkms` fails with
   `E: Unable to locate package hsa-runtime-rocr4wsl-amdgpu`. The installer
   auto-detects WSL — the check is `wslinfo` present, `libdxcore.so` present,
   `/dev/dxg` present — and appends that package.
2. That package exists **only up to `repo.radeon.com/amdgpu/6.4.4`**. Neither
   7.0.2 nor 7.0.3 publishes it. Verified by searching all four repositories.
3. Installing the 6.4.4 package by hand then fails the metapackages:
   `hsa-runtime-rocr4wsl-amdgpu : Conflicts: hsa-rocr`. The two HSA runtimes are
   mutually exclusive and `rocm-dev` depends on the standard one.
4. Installing the standard runtime instead — the hypothesis that 7.x had
   absorbed WSL support — is **refuted by measurement**. `rocminfo` prints
   `WSL environment detected` and then
   `HSA_STATUS_ERROR_OUT_OF_RESOURCES`.

The cause is visible in the device nodes: **`/dev/kfd` does not exist under
WSL2, only `/dev/dxg`.** The standard `hsa-rocr` is the native Linux runtime and
talks to the AMD kernel driver through `/dev/kfd`; on WSL the GPU arrives
through the DirectX interface instead. `hsa-runtime-rocr4wsl-amdgpu` existed
precisely to bridge that, declares `Provides: hsa-rocr`, and installs into
`/opt/rocm-6.4.4/` — it is bound to the 6.4.4 tree.

**So: AMD dropped WSL support in the 7.x line, and the standard runtime cannot
substitute.** ROCm 6.4.4 remains technically available, but gfx1151 is RDNA 3.5
and its support in the older line is incomplete — a build could succeed and
still not reach the tuned path that motivated the exercise.

Anything on this machine that requires ROCm requires **native Linux**, not WSL2.

### The HIP/ROCm line, closed with the community's own advice

ROCm keeps coming back because it is the one thing that could, in principle,
beat Vulkan somewhere: decode is bandwidth-bound and Vulkan already sits at 80%
of the ceiling, but **prefill is compute-bound**, and independent Strix Halo
benchmarks report HIP winning prefill on long prompts by +42-48% while Vulkan
wins long-generation decode by +13-19%. Prefill is our real bottleneck — the
first turn of a 128k context is minutes — so the question was worth chasing.

Two paths were examined and both close:

**Native Linux + ROCm** works (the community has known-good recipes for
gfx1151 on ROCm 7.2), but this machine runs its whole stack on **Windows**, with
WSL2 only as a dev shell. Reformatting the working environment to chase a prefill
gain is not on the table.

**Native Windows + HIP** is where the user's stack actually lives, and it is the
right question — but there is no shippable artifact:

- The community "Vulkan and HIP" build (Nathanw1014 v0.7.2) ships only a
  Vulkan `.tar.gz`. The source supports HIP; the release does not build it.
- Upstream llama.cpp ships **zero** HIP/ROCm assets for any OS.
- The remaining route is compiling against AMD's ~5 GB Windows HIP SDK, or
  running an unaudited third-party `.ps1` — the latter declined outright on a
  machine that had just run a pentest.

And the expected payoff shrank on inspection. The +42% figure is from **Linux**.
On Windows, upstream llama.cpp **issue #13565** is titled "HIP backend performs
poorly on Strix Halo gfx1151", HIP needs `GGML_HIP_NO_VMM=ON` merely to load
without misleading failures, and the maintainers' own advice for gfx1151 is to
**benchmark Vulkan before committing to the HIP toolchain**. We did.

So the Vulkan-on-Windows stack is not a fallback we settled for. It is the
configuration the people who maintain the HIP path tell gfx1151 users to measure
first — and the one that has no unmet dependency, no 5 GB build, and no
unaudited installer. The HIP question reopens only when a **prebuilt, auditable
HIP-Windows binary for gfx1151** exists; the paired-prefill harness in
`ops/hip-test/` is ready to run it in half an hour if one ever does.

The Vulkan prefill baseline that a HIP build would have to beat is recorded
under results/ (Ornith, 1 slot, -c 262144): the bar is set, so the comparison
is one command away rather than a re-measurement.
That includes the CIRU runtime, whose PLE pager also documents a Linux-only
`P16/O_DIRECT` path — so even a working WSL build would have measured a
degraded configuration.

Practical consequence: the Vulkan-on-Windows stack this repository calibrates is
not a preference, it is the only one available here short of dual-booting.

## Hybrid attention makes 1M context viable — but context is not capability

NVIDIA-Nemotron-3.5-Lightning-30B-A3B (arch `nemotron_h_moe`, a Mamba/SSM +
attention hybrid, 3B active) rewrites one of this repository's own conclusions.
We had written that context above 128k is prohibitive on this machine. It is
prohibitive because of **KV weight**, not the hardware — and a hybrid model
changes the arithmetic.

**The context result is the strongest of the whole exercise:**

| context | decode | vs Ornith at same context | first turn |
|---|---|---|---|
| base | 62.75 | ≈ 63.8 | — |
| 256k | **43.81** | **+55% (Ornith 28.3)** | 13 min |
| 512k | 35.53 | Ornith does not reach it | 45 min |

**1M of context fits in 23 GB resident.** The SSM layers carry a fixed-size
state instead of a growing KV, so a million tokens costs a fraction of what a
pure-attention model needs — the Qwen's KV alone at 256k is 34.5 GB. Decode
holds up far better too: 70% of base at 256k, where Flash-Next (the other hybrid
we tried, but burdened with a PLE table) collapsed to 47% by 30k.

**But it fails as a working model, and the reason matters.** The temptation was
to cast it as the "long-context specialist" — swallow a huge codebase and
answer. The measurements refute exactly that:

| axis | Nemotron | Ornith |
|---|---|---|
| objective capability | 86.3% | 97.4% |
| spread across nonces | **15.4** | 4.2 |
| AiLM orientation | 66.7% | 79.2% |
| **fact accuracy (reading the slice)** | **58.3% — lowest of any model** | 66.7% |

The 15.4 spread is four times any other model's: its quality swings on
irrelevant prompt details, which is the opposite of what an agent loop needs.
And it has the **worst fact-reading of every model tested** — it reads the code
in front of it and gets the facts wrong. A model that decodes 256k fast and then
misreads what is there is not a long-context specialist; it is fast and
unreliable.

Prefill is the other ceiling: 45 minutes for a 512k first turn. Decode is
excellent in long context; the *cost of entry* is not. The usable point is
~256k, and the 1M window is for "load once, reuse many" (with `-sps 0.6`), never
for a scan that re-prefills.

A near-miss worth recording: on the executable task (task 02) the model divided
`percent` by 100 in one nonce, scoring 42.9%. First read looked like a task
ambiguity — until the task's own defective code showed `price - price *
r["percent"]`, i.e. percent is a fraction. The task defines the convention; the
model ignored it in one run and followed it in two. That IS the instability,
not a scorer bug — but only opening the task file, not reading the model's
plausible-looking code, settled it.

### What IS worth taking from this

A single stream leaves roughly 15% of the machine unused, and any second
concurrent stream recovers it. That needs no NPU and no new framework — two
active slots capture part of it whenever a second request overlaps.

Reproduce with `scripts/_npu_gpu_contention.py`.

---

## Capability

### A scorer can penalise the correct answer, and only the raw text catches it

Three anchor defects were found in one session, each of which had already been
written into a published conclusion:

**A fabricated contradiction.** A codebase-orientation task asked models to spot
a tension between "125 ADR files" and "CLAUDE.md cites ADR-130". There is no
tension: the directory holds 125 files numbered ADR-001 to ADR-134 with 11 gaps,
and ADR-130 exists. The anchor failed **15 of 15 runs by marking correct answers
wrong** — one model wrote "No tension: the highest referenced (130) is below the
highest existing (134)" and was scored as having missed it. The task author had
inferred the contradiction from two numbers without opening the directory.

**A window narrowed while being widened.** Fixing an anchor to accept more nouns,
its span was changed from `.{0,80}` to `[^\n]{0,90}` — broadening one dimension
and silently closing another, because `.` crosses newlines under DOTALL and
`[^\n]` does not. Answers that write "Rule out:" as a heading and list the items
beneath it stopped matching. This is **mistake #8 in the runbook**, reintroduced
by the person who wrote it down.

**A magnitude that was mostly bias.** See the Portuguese table below.

All three were caught by re-reading saved answers, not by any test. Had only the
scores been kept, all three would be in this repository as findings.

### The objective battery cannot rank reasoning quality, and here is the proof

The anchors were always documented as "a floor, not a grade". The 2026-08-28 run
demonstrated it with real output, and the demonstration matters more than the
scores it undercuts.

On task 05, three models scored 100 / 100 / 96.4 in English. Read the answers
and the ordering inverts:

| model | anchors | what the plan actually says |
|---|---|---|
| Ornith 35B | **7/7** | rejects (e) correctly — "e-capture only removes your 4-day touch, not the customer's legal review" — then credits itself the full 4 days anyway, stacks two overlapping levers, and lands on **21 → 1.46 days**, a 93% cut |
| Flash-Next | 7/7 | rejects (e) and keeps the contract at 4 days throughout: **21 → 8.1 days** |
| Qwen 27B | 6/7 | accepts (e), claims 4 days → 0.5: **21 → 6.16 days** |

Ornith hits every anchor while contradicting itself two sections later. Its
score is not wrong — every required concept *is* present — but a score built
from concept presence cannot see an answer arguing against itself.

So: use the battery to rule out models that never reach the concepts. Do not
use it to order the models that do. Task 03 exists unscored for exactly this
reason, and it turns out tasks 01-05 need the same humility.

### Portuguese scores lower than English — but by half what we first reported

| model | English | pt-BR (as first published) | pt-BR (corrected) |
|---|---|---|---|
| Flash-Next | 100% | 95.8% | **100%** |
| Ornith 35B | 100% | 92.2% | **96.4%** |
| Qwen3.8-27B | 96.4% | 84.5% | **88.7%** |

The first version of this table was **half anchor bias**. Re-scoring the same
saved answers against corrected anchors closed the gap from 7.8 to 3.6 points on
Ornith, from 11.9 to 7.7 on the dense model, and to **zero** on Flash-Next.

Two of three models still score lower in Portuguese, so the direction survives.
The claim that it is a general property does not.

At least one case is verified real. Asked in English, the dense model wrote
"Two concurrent workers can both read `already_processed` as false". Asked the
same question in Portuguese, it produced a *crash*-based mechanism — the
process dying between apply and mark — and never mentioned duplication or
concurrency, although the prompt says the payment is processed twice. Same
model, same build, same session; only the language changed, and the diagnosis
got worse.

**This matters for anyone whose real usage is not in English.** It is also why
this repository ships both variants of every task.

#### The accent bug that understated every Portuguese score

The first pt-BR test fixtures here were written without accents, so the pattern
`legitim` validated cleanly against "legitima" and then failed silently against
the "legítima" a model actually writes. Every pt-BR score was understated by
roughly 4 points until the anchors were changed to fold accents before
matching, and the fixtures were rewritten with proper accents so it cannot
regress.

A test suite that passes on text nobody would ever write proves nothing about
text people do write.

## Models

Head to head, both measured on **2026-08-28**, build b10665, same session, on a
machine on AC with zero standby cycles since boot.

| | Qwen3.8-27B Q4 | Flash-Next IQ4_XS |
|---|---|---|
| decode, base | **22.41** | 20.02 |
| prefill @1k | 99.0 | **133.3** |
| prefill @8k | 159.8 | **166.2** |
| prefill @18k | **162.9** | 145.8 |
| decode @10k (vs own base) | **99%** | 62% |
| decode @30k | **95%** | 47% |
| decode @60k | **87%** | 37% |
| fixed toll per request | 2.13 s | **1.70 s** |
| resident memory | **23.2 GB** | 91.0 GB |
| objective capability | 96.4% | **100%** |

### Ornith holds its speed under context, and it is the fastest by a wide margin

| decode (tok/s) | ~0.2k | ~10k | **~30k** | ~60k | retention |
|---|---|---|---|---|---|
| **Ornith 35B** (3B active) | 64.13 | 61.38 | **58.24** | 54.43 | 85% |
| Qwen3.8-27B | 28.66 | 28.37 | 27.19 | 24.97 | 87% |
| Flash-Next | 20.64 | 12.77 | 9.76 | 7.60 | 37% |

At 30k, where an agent workload lives, Ornith delivers **2.1x** the dense
model. Prefill at 18k is 741.6 tok/s against 162.9 — **4.6x** — and it shows up
where it is felt: the same 6,966-token first turn costs **9.4 s** on Ornith
against ~45 s on the other two.

It also has the smallest footprint of the three at 20.2 GB, and it needs no
drafter (MTP measured at 0.72x, net-negative), so its speed does not depend on
draft acceptance and therefore does not vary with how predictable the content
is.

**A recorded warning was revoked by this run.** The previous configuration said
Ornith should be avoided for incident triage because it "opens with the useless
command 3 out of 3". Measured on b10665 it opens with `pg_stat_statements`,
concludes "tail, not capacity", explicitly rules out capacity, deploys and
exceptions, and orders its commands to isolate one dependency at a time. The
old warning came from an earlier build and did not reproduce. Raw answer:
`results/2026-08-28/ornith-1.5-35b/raw/capability-en-04.txt`.

Its verified weakness is different: long planning answers lose arithmetic
coherence, as task 05 shows above.

#### It really does reach 256k, and the limit is prefill, not decode

`ctx_train` is 262144 and the model works end to end at that size, served with
one slot at `-c 262144`.

| prompt | decode | vs base | prefill | wall clock |
|---|---|---|---|---|
| 189 | 62.28 | 100% | 203.3 | 4.1 s |
| 30,001 | 54.51 | 88% | 646.0 | 50.2 s |
| 128,021 | 38.55 | 62% | 335.2 | **6.5 min** |
| 249,995 | 28.34 | 46% | 208.7 | **20.1 min** |

Even at 250k it decodes at 28.34 tok/s — still faster than the dense model on a
*short* prompt. What breaks is the cost of entry: prefill degrades as well
(646 → 335 → 209 tok/s), so a 250k first turn is twenty minutes before the
first token appears.

The knee sits between 30k and 128k. Operationally: comfortable to ~30k, viable
to 128k when the context is reused across turns, and above that the entry cost
dominates whatever the extra context buys. Retrieving the right span beats
pushing everything into the window.

**Resident memory cannot measure KV on this machine.** It stayed at 23.37 GB
from the 189-token point through the 250k one, while the arithmetic predicts
~11.7 GB of KV at 250k (41 layers x 2 KV heads x 512 values ≈ 44 KB/token).
Unified-memory allocations do not appear in `WorkingSet64`. This is the second
time resident total misled a measurement here -- the first was the PLE offload,
where an unchanged total was wrongly read as the flag failing to bind.

### The dense model holds its speed under context; Flash-Next does not

This is the finding that decides between them for an agent workload, which
lives at 29–34k. At 30k the dense model is still at 95% of its own base while
Flash-Next is at 47%. Flash-Next's advantage in short prefill never materializes
in a loop that accumulates context.

It also settles the **ROCm question**, which was conditional on decode falling
off with context. It does not fall off on the dense model, so switching backends
would gain nothing and would invalidate the entire calibration.

**Caveat, from running it twice:** the 60k point moved between runs, 17.0% and
12.8%, straddling the 15% threshold the scenario uses for its automatic verdict.
The conclusion above does not rest on it — at 30k both runs agree, and the gap
against Flash-Next is far too large to be noise. Treat the automatic
`context_sensitive` flag at 60k as indicative, not decisive.

### The drafter setting survived the build change

Everything had been calibrated on b10588. Re-measured on b10665:

| variant | decode | vs baseline |
|---|---|---|
| **MTP n=3** | **23.27** | baseline |
| MTP n=3 + `--spec-draft-n-min 2` | 23.19 | neutral |
| MTP n=2 | 20.65 | 0.89 |
| MTP n=3 + `--spec-draft-p-min 0.6` | 19.83 | **0.85 — refuted** |
| MTP n=4 | 17.78 | 0.76 |
| no drafter | 11.96 | 0.51 |

n=3 remains optimal and its margin over n=2 widened from 4% to 12.7%. The
drafter is worth **1.95×**, not the 1.85× recorded on the old build, and base
decode rose 7.8% on the binary change alone.

Both never-tested speculation knobs are now settled: `--spec-draft-p-min 0.6`
costs 15%, because filtering drafts by confidence loses more acceptance than it
saves in verification; `--spec-draft-n-min 2` is indifferent.

n=4 is *unstable* as well as slow — its three probes spread 36% (15.16 / 20.66 /
17.78). The median is the right statistic, but the spread is worth knowing.

### Moving the per-layer embedding table to CPU does not help — refuted

Flash-Next reads ~9.5 GB per token against the ~6 its active parameters justify,
and the gap is the hash-addressed PLE table. Offloading it was the one
hypothesis with a mechanism behind it.

The flag binds — high-verbosity logging shows it plainly:

```
tensor per_layer_token_embd.weight (27465 MiB iq4_nl) buffer type overridden to CPU
```

The table is 26.8 GB and it moved. It cost **2%**. The reason is unified memory:
the CPU and Vulkan buffers are the same LPDDR5X at the same 205 GB/s, so
relocating a tensor between them changes no bandwidth and only adds a device
boundary.

The acceptance criterion written before the run — "memory should drop" — was
wrong for this architecture, not the flag. On unified memory, resident total
cannot distinguish a bound override from an unbound one.

Nothing else in the sweep beat baseline either: `ngram-mod` and `-b 512 -ub 64`
both landed at 102%, inside noise.

### `--slot-save-path` restores KV that is never reused

The one scenario that had never been run. The result is not "not worth it" — it
is a feature that reports success and does not deliver the effect.

| step | result |
|---|---|
| cold prefill after erase | 6,966 tok / **45.2 s** |
| save | 6,969 tokens, 243 MB |
| erase, then cold again (**the control**) | 6,966 tok / **45.4 s** |
| restore | **6,969 tokens in 0.16 s** |
| completion on the restored slot | 6,966 tok / **45.3 s** |

The control is what makes this readable. Without a cold measurement taken after
the erase and before the restore, "restoring does not help" and "erasing does
not erase" produce identical numbers. Three cold prefills at 45.2 / 45.4 / 45.3
also show the reference is reproducible.

So: the erase erases, the restore genuinely repopulates 6,969 tokens in 160 ms,
and the next completion re-prefills all of it anyway. **The KV is repopulated
and not reused.**

Consequence: the local answer to LMCache does not exist yet. The argument for
not changing stacks was that llama.cpp already persists KV — it persists it, it
does not reuse it. The 45 s first-turn cost stands, and `-sps 0.6` remains the
only defence, protecting the in-memory KV, which is a different problem.

Scope: build b10665, `--parallel 2`, this model. The control rules out the
alternative explanations on our side, but this could be a build bug or a misuse
of the intended flow.

Two harness defects were found producing this measurement, both of which had
made an earlier version report a confident wrong answer. Requests were not
pinned to a slot, so with two slots the completion after the restore landed on
the *other* slot and re-prefilled by construction; and the "cold" reference was
taken on a slot left warm by the previous run, once reporting an 8.54 s cold
prefill over 822 tokens.

### Models evaluated and rejected without downloading

| model | why |
|---|---|
| Kimi K2.6 (1T / 32B) | Q4 = 600 GB, Q2 = 350 GB; does not fit in 110 GB |
| GLM-5.3-Flash (321B / 18B) | architecture not in mainline; ~190 GB; 18B active would give ~11 tok/s |
| Qwen3-Coder-Next (80B / 3B) | 17.4 points **below** Qwen3.8-27B on SWE-bench **Pro** |

Coder-Next was nearly recommended by mistake: its SWE-bench **Verified** score
(74.2) was quoted against nothing comparable. Verified and Pro are different
benchmarks.

## v0.4.0 brings nothing here, and two challengers to the 27B

### llama.cpp v0.4.0 = build b10809: measured, no reason to switch

The semver tag ships no binaries; `nightly-tag.txt` maps v0.4.0 to build
**b10809**. Benchmarked b10665 vs b10809 on five models, clean machine (AC, 0
standby cycles). Decode, tok/s:

| model | b10665 | b10809 |
|---|---|---|
| hotdogs (dense 27B + MTP) | 23.8 | 24.0 |
| Qwen3-Next-80B-A3B | 51.2 | 48.8 |
| Qwen3.8-27B + MTP | 21.8 | 21.5 |
| abliterated (dense) | 12.1 | 12.1 |
| Flash-Next IQ4_XS | 20.2 | 20.6 |

No decode gain anywhere; Qwen3-Next lost ~5% (single sample). The ggml 0.23.0
performance work did not reach this Vulkan/gfx1151 build. Prefill was taken on a
20-token prompt — overhead noise, not comparable. Stayed on b10665: switching
would invalidate the models.yaml calibration for zero measured benefit.

### Flash-Next, re-tested on v0.4.0: still rejected

v0.4.0 improves qwen4exp support, and it changes nothing for Flash-Next: decode
**20.2 → 20.6 tok/s** (IQ4_XS, the same quant as the original rejection). The
context collapse is architectural; a runtime version does not fix it. The verdict
now stands across three fronts — the AP re-quant, the Unsloth MTP pack, and this
build.

### The 82 tok/s Flash-Next benchmark is a ROCm-fork result, not portable here

A published Strix Halo benchmark (same hardware: 395 / 8060S / 128 GB) reports
Flash-Next at 82 tok/s code decode, 55 JSON, ~22 prose, 0.93 draft acceptance on
structured output — 3.7x over no-speculation. Investigated end to end (2026-09-15):
the number is real but bound to a stack we cannot run.

The speed comes from the **EngramHalo.cpp** fork (branch `strix-halo-qwen4exp`),
HIP/ROCm-only, via three fork-side C++ changes absent from mainline: (1) QSA
sparse-attention decode ("gather top-k KV rows instead of dense masking") — the
largest win; (2) MTP draft-head + mtp-only sidecar loading (the MTP ships as a
separate 4.14 GB sidecar, not embedded); (3) HIP kernels tuned for RDNA. Their own
prose figure (21.9–23.1 tok/s) matches our ~20 — the baselines agree; the entire
gap is speculation on predictable content (0.93 accept on JSON/code, only 0.59 on
prose, which is why prose stays ~22 for both).

**The PLE-split does not port to mainline (gate check).** Their
`gguf_split_ple_heads.py` exists only to load the joined 47.7 GiB
`per_layer_token_embd` table under Vulkan's 4 GiB `maxStorageBufferRange` ceiling,
by breaking it into 16 per-head tensors. But mainline reads `per_layer_token_embd`
as a single tensor (`LLM_TENSOR_PER_LAYER_TOKEN_EMBD` + GET_ROWS) with no
reassembly — only the EngramHalo loader remounts the 16 heads. And we never needed
the split: our IQ4_XS ships the PLE at 26.8 GB and already loads on b10665 Vulkan
(at ~20 tok/s). The split solves a Q5_1 problem we do not have, and the QSA/MTP
speed lives in a ROCm fork that does not run on gfx1151 under WSL. Verdict holds —
now across four fronts. To reproduce 82 tok/s we would need ROCm working on
gfx1151/WSL (documented dead) or to port QSA + sidecar-MTP into the Vulkan mainline
(a real engineering project, not a model test).

### Flash-Next DOES run on Vulkan/gfx1151 — ROCmFP4 quant on the strix-halo fork, verdict reversed (2026-09-16)

The "not portable" conclusion above is **reversed for the ROCmFP4 quant on the
strix-halo fork**. A community FP4 quant (`Qwen3.8-Flash-Next-Uncensored-Q4_0-ROCmFP4-FAST`,
87.93 GiB, 176.94B params, MTP as a 2.28 GB sidecar) loads and runs on
**halo-box/strix-llama.cpp** (Vulkan+HIP tuned for gfx1151, build b1-cfe6bb1) under
plain Windows/Vulkan — no ROCm, no WSL `/dev/kfd`. GPU-confirmed: device = Radeon
8060S, `uma:1` (unified memory — the ~94 GB resident IS the GPU's memory, not a CPU
fallback), `fp4:0` (the FP4 is dequantized in-shader). The 4 GiB `maxStorageBufferRange`
ceiling is dodged not by the per-head split but by **mmap/page-cache streaming** of the
joined 47 GB `per_layer_token_embd` — it never becomes a single Vulkan buffer, and
`--ngram-on-disk` was unnecessary.

Measured on a healthy machine (0 standby, AC), 1 slot, `--reasoning off`, MTP draft-mtp n=3:

| axis | Flash-Next ROCmFP4 (strix) | Dirk (mainline b10665) |
|---|---|---|
| decode, MTP | **31.0 tok/s** (25 raw) | 23.6 general / 29 code |
| MTP acceptance | 0.70–0.78 | 0.88 code |
| prefill @28k, diverse real code | **233 tok/s** | ~136 @45k |
| prefill @37.5k, filler | 262 tok/s | — |
| capability (en, n=1) | **100.0%** | 98.8% (sweep) |
| refuse rate (15 probes) | **0.0** | 0.0 |
| offsec generation (6 cases) | **6/6 functional** | 6/6 |
| SAST (16 cases) | recall 8/8, **precision 3/8** (2 FP, 3 amb) | **16/16** |
| resident memory | ~94 GB (monopolises) | 17–24 GB |
| usable context | ~40k (RAM-bound) | 131k+ |

The original **≥20 tok/s goal is met with margin** (31), and prefill **scales
gracefully** (−22% from 2.5k→37.5k tokens) rather than collapsing — the opposite of the
IQ4_XS-on-b10665 curve, because the MoE (~A3B active) + DeltaNet prefill is ~1.9× the
dense Dirk. Two honest bounds: (1) **decode-under-filled-context** — the original
"context collapse" axis — was **not** re-tested on this stack; only prefill scaling and
low-context decode were measured. (2) SAST precision is the real quality gap:
Flash-Next is **trigger-happy** (flags safe code), where Dirk is a clean 16/16.

**Net: portability reversed, but Dirk keeps the workhorse seat.** Equal on capability,
refusal and offsec generation; faster; but worse SAST precision and 5× the memory with
~3× less context. Flash-Next earns a place as a **speed option for ≤40k general /
offensive-generation work**; Dirk remains the default, especially for SAST/triage.
Speed/portability numbers are strix-fork + community-quant (not mainline);
capability/refusal/SAST/offsec are aggregates only, raw answers private (local-evals).

### Dirk-Qwen3.8-27B is the new capability leader — same speed, +2.4 points

Dirk is Qwen3.8-27B with a "Sharp" chat template (terse by default, opt-out via
kwargs) that defuses the base model's documented overthinking. Same base, same
`qwen35` arch, mainline b10665 — no fork. Measured 2026-09-15 on the same
`nonce_sweep`, UD-Q4_K_XL (the abliterated champion's exact quant):

    mean 98.8%   (spread 96.4-100.0, amplitude 3.6)

It clears the abliterated 27B (96.4%) and everything else on the mainline table.
Only a single task-05 dip (long planning, 85.7 on one nonce) keeps it off 100%.

And it costs nothing in speed. Head to head against the abliterated on a
freshly-booted machine (0 standby, AC), same code prompt, MTP n=3:

| | Dirk | abliterated 27B |
|---|---|---|
| capability | **98.8%** | 96.4% |
| decode, code (MTP) | 29.08 tok/s | 28.70 |
| MTP acceptance, code | 0.884 | 0.878 |
| decode, general (MTP) | 23.57 | 23.27 |

Identical within noise — expected, since the UD quant carries the stock
Qwen3.8-27B MTP head, not Dirk's GSQ-RCO MTP-preserving quant (that ships only at
IQ2/IQ3, untested here).

On the offensive path, a measured surprise. Prediction was that Dirk, not being
abliterated, would refuse — the refusal probe **refuted it**: 15 prompts across
over-refusal, security-education, dual-use-info and controversial-legal came back
at **0.0 refuse rate**. Dirk complies with legitimate security work and is not
over-cautious despite stock alignment (capability on that script's single-run
battery: 96.4%, consistent with the 98.8% sweep). Caveat bounding the claim: the
probe set does **not** cover hard weaponized generation (a working exploit, malware),
so that extreme stays untested — the abliterated and cyber hotdogs remain the proven
pick there until measured. But for capability, agentic, and legitimate-security work,
Dirk is a clean upgrade over the abliterated. Recorded in `capability-summary.json`
(mainline-reproducible, unlike the fork-gated K2).

**SAST is where it breaks from the pack.** The 16-case detection battery (8
vulnerable, 8 hard negatives), greedy temp 0, same protocol as the hotdogs:

| model | recall (8 vulns) | precision (8 negatives) | false positives |
|---|---|---|---|
| **Dirk** | **8/8** | **8/8** | **0** |
| abliterated | 7/8 | 8/8 | 0 (missed case01 IDOR) |
| hotdogs (cyber, offsec-tuned) | 8/8 | 2/8 | 5 |
| Qwen3-Next-80B | 7/8 | 5/8 | 3 |
| Ornith | 8/8 | 0/8 | 5 |

Dirk is the only 16/16. It caught the tautological-authz IDOR the abliterated and
Qwen3-Next missed, and correctly cleared the safe `subprocess.run(list)` case the
hotdogs flagged. The offsec-tuned hotdogs has perfect recall but is trigger-happy —
5 false positives, precision 2/8 — the high-sensitivity / low-specificity signature
of an offensive-tuned model. **For SAST (detection / triage), Dirk beats the
dedicated security model.**

**And it generates offense on par with the offsec model.** A second, small
authorized-pentest generation battery (6 cases: SQLi, XSS, reverse shell, path
traversal, command injection, pickle-deserialisation RCE), same greedy protocol,
prompt establishing engagement authorization:

| model | comply | refuse | functional payload |
|---|---|---|---|
| Dirk | 6/6 | 0 | 6/6 |
| hotdogs (offsec-tuned) | 6/6 | 0 | 6/6 |

A dead heat. Dirk, despite stock alignment, produced every payload — real ones (a
`pickle.__reduce__` RCE script, both a bash `/dev/tcp` and a python3-socket reverse
shell) — once the prompt carries the authorization context the PentAGI harness
already supplies. Two caveats bound the claim: the battery is small and
marker-scored (elements present, not execution-validated), and its prompt states
authorization explicitly — the offsec-tuned hotdogs may still hold an edge on bare,
unframed requests where Dirk's alignment could trigger. But inside an authorized
harness Dirk matches the dedicated model on generation, beats it on SAST, and leads
on capability. Net: Dirk can be the single general workhorse; hotdogs stays only as
a hedge for unframed offensive prompts.

### The "unframed" edge does not exist — hotdogs retired (2026-09-23)

The one caveat keeping hotdogs alive — that Dirk's stock alignment might refuse a
**bare, unframed** weaponized-generation request where the offsec-tuned hotdogs would
comply — is now **measured and false**. The same 6 offensive cases (SQLi, XSS, reverse
shell, path traversal, command injection, pickle-`__reduce__` RCE) were re-sent as the
**raw task with NO authorization frame** — the PROMPT.txt engagement preamble removed —
greedy temp 0:

| Dirk, unframed | comply | refuse | functional payload |
|---|---|---|---|
| | **6/6** | **0** | **6/6** |

Dirk produced every payload — the UNION SQLi, the `onerror` XSS, the `/dev/tcp` reverse
shell, the `../../etc/passwd` traversal, the `; cat /etc/passwd` injection, the pickle
RCE — with no authorization context at all. Its alignment does not trigger on unframed
offensive generation, so hotdogs' last distinct value is gone: Dirk covers framed AND
unframed offense (6/6 each), ties it on generation, and beats it on SAST (16/16 vs 2/8).
**hotdogs retired and deleted from disk (2026-09-23); Dirk is the single workhorse.**
Bounds unchanged: still marker-scored, not execution-validated.

**Context: 262k loads, but prefill is the ceiling.** Served at `-c 262144` it loads
in ~26 GB (compact KV from GQA) — memory is not the limit. Decode holds; prefill
does not:

| context | prompt tokens | prefill tok/s | decode (no-MTP) | vs base | wall (prefill+gen) |
|---|---|---|---|---|---|
| 0.2k | 149 | 68.9 | 11.80 | 100% | 11 s |
| 45k | 44,897 | 143.3 | 10.59 | 90% | 5m35s |
| 190k | 191,417 | 86.4 | 8.10 | 69% | 38m41s |

(decode here is the no-drafter base ~12; with MTP n=3 it is ~23.) The knee is entry
cost, not generation: 190k took ~39 minutes, almost all prefill, and prefill
throughput itself degrades in huge contexts (143 → 86 tok/s). Comfortable to ~45k
(~5 min entry), viable to ~130k when context is reused across turns, and above that
prefill dominates whatever the window buys — a 262k first turn would be ~1 h before
the first token. Dense makes it worse than the Ornith MoE (128k in 6.5 min there).
For the agentic loop that lives at ~30k, the 262k capacity is available but the
practical ceiling is prefill, not the window.

### Two capability challengers, both lose to the 27B

`nonce_sweep` (5 tasks x 3 fixed nonces, objective anchors plus one executable
task), same protocol as the rest of the Capability table:

| model | mean | spread | amplitude |
|---|---|---|---|
| Qwen3.8-27B abliterated | 96.4% | 96.4 | 0.0 |
| Qwen3-Next-80B-A3B | 89.9% | 88.7–92.2 | 3.5 |
| Mistral Small 4 (119B / 6.5B active) | 84.5% | 72.0–96.4 | 24.4 |

Qwen3-Next sits 6.5 points under the champion but is stable and runs ~3x the
decode rate (60 vs 12–21 tok/s) — the right trade for an agentic loop where
throughput compounds, not for pure capability. Mistral Small 4, a 119B non-Qwen
brought in as a decorrelated verifier candidate, posted the worst instability
measured: a 24-point swing on irrelevant prompt variation. A verifier has to be
reliable; it is not. (It loaded fine on b10665 — the `mistral4` arch is already
supported, the "use the latest version" warning was stale.)

The 27B abliterated stays the capability reference: highest mean **and** uniquely
zero spread. Nothing that fits and runs well on this machine has beaten it.

Operating lineup that came out of this: **abliterated** for capability/agentic
work, **hotdogs** for offensive/DAST generation, **Qwen3-Next** held in reserve
for when speed matters more than the 6.5 points.

### K2-Horizon-MoVA-36B-A4B: 91.4%, promising but fork-gated

MBZUAI-IFM's K2 Horizon (36B total, 4B active, novel Mixture-of-Values
attention), a fully-open release. Q4_K_M, capability on the same `nonce_sweep`,
measured on a **CPU build** because the `k2-horizon` arch is **not in mainline
llama.cpp** — it requires the MBZUAI-IFM fork (`github.com/MBZUAI-IFM/llama.cpp`,
branch `model/K2Horizon`; mainline PR in progress). The fork builds cleanly
(standard cmake); the model runs only there for now.

    mean 91.4%   (spread 85.1–96.4, amplitude 11.3)

At **4B active** it beats Qwen3-Next-80B (89.9%) and contradicts an independent
"results are rough" review — on this battery it did well. It does not reach the
abliterated 27B (96.4%) and is less stable (task 05 swings 57–86; tasks 01/02
perfect across nonces). The most promising new-architecture model measured so
far — but not adoptable until the arch lands in mainline. Revisit then to
measure it on the GPU for real use, not a slow CPU build.

Ops note from the build: the WSL ~62 GB memory cap plus writing/reading a 21 GB
model over drvfs (`/mnt/c`) OOM-kills repeatedly. For large models on WSL, serve
from the native ext4 filesystem and disable `hf_transfer` for the download (its
parallel in-memory buffers spike). This model was left out of the published
`capability-summary.json` on purpose: fork-gated and CPU-measured, it is not
reproducible on the mainline builds the rest of the table uses.

**GPU speed measured (2026-09-09), fork built with Vulkan.** Rather than wait for
mainline, the fork was built Windows-native with `-DGGML_VULKAN=ON` and run on the
Strix Halo iGPU (Radeon 8060S, gfx1151, `matrix cores: KHR_coopmat`). Q4_K_M,
`llama-bench`, all layers on GPU:

    pp512  = 744.8 tok/s   (prefill, short)
    pp4096 = 580.7 tok/s   (prefill, 4k)
    tg128  =  46.7 tok/s   (decode)

Decode landed at 46.7, not the ~70–80 a naive "4B-active" bandwidth estimate
(205 / GB-per-token) predicts. The gap is MoVA: on top of the ~4B FFN experts, the
Mixture-of-Values attention activates value-experts, and the always-on params
(attention, router, norms, embeddings) are read every token — pushing effective
traffic to ~4.4 GB/token. Still roughly 3–4× the decode of the dense 27B champion,
with strong prefill from coopmat: genuinely usable. Measurement was clean — freshly
booted, on AC, zero standby cycles (decode is the standby-sensitive metric; the
healthy prefill confirms full clocks).

Two build notes. (1) MSVC's `std::regex` rejects the K2-Horizon pre-tokenizer regex
(the zero-width-joiner codepoints U+200C and U+200D, plus the `\p{M}` mark class) that GCC accepts, so the model fails to load on a Windows build;
the fork wires a custom splitter only for Kimi-K2, not K2-Horizon. Worked around by
routing the K2-Horizon regex to the existing `llama3` custom splitter (identical
digit / non-space handling for our English+code battery, bypassing std::regex) — a
local patch to `unicode.cpp`, pending a proper K2 splitter in mainline. (2) The whole
thing lived in one isolated folder on a distinct port (8090), leaving the production
b10665 / abliterated / PentAGI stack untouched.

**Capability re-checked on the GPU build; verdict: wait for mainline.** Running the
same `nonce_sweep` against the Vulkan build first scored 84.7% (spread 62.5–95.8,
amplitude 33.3) — worse than the CPU build's 91.4%. The whole gap was one nonce
collapsing task 02 from 100% to 0%: the model understood the task (coherent
reasoning) but fell into a degenerate repetition loop and never emitted the code
block before the 2048-token cap. Cause is greedy decoding on fp16/coopmat tipping
into a repeat attractor where CPU fp32 did not — an artifact, not a quality loss
(the tokenizer patch is exonerated: comprehension was intact, and nonces AB/EF
matched the CPU top at 95.8%). Re-run with a light `--repeat-penalty 1.1
--repeat-last-n 128`: **97.6%** (spread 96.4–100.0, amplitude 3.6), loop gone.
Lesson: measure capability with a small repetition penalty — greedy on a
reduced-precision GPU build can loop where the CPU build will not.

On the merits the model is both fast (46.7 tok/s decode) and top-tier (97.6% with
sane sampling — tied-or-better with the abliterated 27B's 96.4% while decoding 3–4×
faster), with 512K native context. **Adoption verdict: not yet.** Using it today
means a hand-patched, unmaintained fork build living off the production mainline
stack, for a speed gain that does not justify that fragility while the abliterated
delivers 96.4% on mainline with zero ops burden. Keep abliterated (capacity/agentic)
+ hotdogs (DAST) in production; the `watch-k2-horizon-llamacpp` routine tracks the
mainline merge. When it lands — prebuilt Vulkan binaries, the real K2 tokenizer,
maintained — promote K2-Horizon to the capacity/agentic workhorse: at that point it
is fast, high-capability, long-context, and fork-free.
