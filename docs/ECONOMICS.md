# Economics

Grounded on the G4 field guide to AI cost (2026-08-06), a gross-margin
simulator for operating a self-hosted inference cluster as a business. Its
central claim is right and worth adopting:

> "A pergunta central não é 'quanto custa um token?', mas **quanto da capacidade
> comprada consegue ser vendida ao preço planejado**."

Capacity is perishable. You buy it before demand exists, size it for peak, and
it depreciates while idle. The binding constraint is the utilization curve, not
the price of a token.

That framework was built for a different machine than ours, and applying it
honestly to a single-user workstation produces a conclusion the framework
itself cannot state.

---

## Why the framework does not transfer directly

| | the guide's model | this repository's machine |
|---|---|---|
| purpose | sells tokens as a service | does one person's work |
| hardware | 9 nodes, 72 GPUs, US$3.6M | one dual-use laptop |
| concurrent streams | 250 | 1–2 |
| utilization baseline | ~62%, break-even ~14% | a few percent |
| revenue per token | yes | none |

With no revenue, gross margin is undefined and the guide's principal formula
cannot be evaluated. Worse, our regime is the one its own model identifies as
ruinous: a single user never approaches the utilization that justifies bought
capacity.

## The hinge is hardware attribution, and it is an accounting choice

Run the guide's own method twice, changing only whether the machine's cost is
charged to inference. Measured decode of 22.41 tok/s (dense 27B, build b10665):

| accounting | US$ per million output tokens |
|---|---|
| energy only (hardware is dual-use, sunk) | **0.08 – 0.12** |
| \+ 5-year linear depreciation, 1 h/day of generation | ~17.20 |
| \+ 5-year linear depreciation, 24×7 generation | ~0.91 |
| cheapest API in the guide (DeepSeek V4 Flash, output) | 0.28 |

**Charge the hardware and local inference never wins, not even running flat out
all year.** Treat the machine as sunk — it was bought to be a workstation and
exists regardless — and the marginal cost is electricity, which beats every API
in the guide's table.

The two accountings give opposite answers, and the difference is entirely
bookkeeping, not engineering. That is the most useful thing the guide gives us:
it shows that the case for local inference is **not** cost per token.

## At this scale, cost is not a decision variable

Parameters: 12 h/day ceiling, 40% of hours billed at a residential tariff
(~US$0.19/kWh), the rest on corporate power at no direct cost, hardware
attributed at zero.

| duty cycle | output tokens/year | energy | same volume on the cheapest API |
|---|---|---|---|
| 15% (agent loop: mostly waiting) | 53M | **US$11/yr** | US$15/yr |
| 35% | 124M | US$17/yr | US$35/yr |
| 100% (generating non-stop) | 353M | US$35/yr | US$99/yr |

The gap between running locally and buying the cheapest API is between US$4 and
US$64 per year. **No decision should be made on that.** Sensitivity to the one
number we could not measure — wall power draw, somewhere between 80 W and
130 W — moves the total by less than US$17/year, which is why we did not chase
it with external instrumentation.

The honest conclusion is that the economic question dissolves. Local inference
here has to be justified on data residency, offline operation, absence of
per-call metering, and a latency floor — none of which the guide models,
because a cluster built to sell tokens has no such concerns.

## The cost that IS real: resident memory

A dual-use machine has a scarce resource the guide has no concept of, because a
DGX does nothing else. Measured on the same day:

| model | resident | left for everything else (128 GB machine) |
|---|---|---|
| dense 27B Q4 | 23.2 GB | ~105 GB |
| Flash-Next IQ4_XS | 91.0 GB | ~15 GB |

The 68 GB difference is the actual price of the larger model, paid continuously
in RAM the rest of the work cannot use. On this machine that is the budget
worth optimizing, not dollars.

## What we adopt from the guide

**The concurrency constraint.** `replicas = max(output ÷ capacity, streams ÷
concurrency)` — capacity is bounded by both, not by tokens alone. Our
`slot_eviction` scenario measures exactly this constraint at n=1 user.

**Cache economics.** The guide assumes an 80% cache hit rate for agentic
workloads with a stable prefix, and prices a cache read roughly 10x below full
input. `--slot-prompt-similarity 0.6` is the local lever for the same
mechanism: measured, turn 2 re-prefilled **4 tokens instead of 6,966**. We
denominate the win in seconds rather than dollars, but it is the same lever.

**Its own caveat**, which is this repository's thesis stated by someone else:

> "Benchmarks públicos reduzem a incerteza, mas não substituem um teste com seu
> prompt, cache, distribuição de contexto e software de serving."

## What the guide leaves out that we measure

**Prefill versus decode.** Explicitly out of scope there
("diferenças de throughput entre prefill, decode, reasoning e cache hit"). It
matters: measured here, Flash-Next holds an acceptable decode while its prefill
*degrades* above 8k. Aggregate token accounting would rate the two models
equivalent.

**Cost per request.** There is a fixed ~2.1 s toll per request that no flag
removes. In an agent loop full of short tool calls, per-token accounting
understates the real cost — the same error that makes a drafter look worth
1.85x when it delivers 1.11x on a 100-token answer.

**Capability lost to quantization.** The guide cites FP4/NVFP4 checkpoints as
though they were the model. Our capability battery exists to price that.

## Assumptions in the numbers above

- Residential tariff US$0.19/kWh; the guide's Brazilian *industrial* figure is
  US$0.159/kWh and residential runs higher.
- Wall draw 80–130 W under sustained inference; **estimated, not measured**.
  The Windows power meter reports zero on this hardware and battery discharge
  rate is only readable off AC.
- API prices as published in the guide on 2026-08-06, output tokens only. The
  DeepSeek V4 Flash figure is marked there as pre-increase.
- The guide's own weak points are inherited where cited: the DGX H200 price is
  labelled a hypothesis with no quotation attached, and several serving
  benchmarks carry low confidence or are marked under audit.
