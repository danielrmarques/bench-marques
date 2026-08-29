---
title: bench-marques
emoji: 📊
colorFrom: blue
colorTo: green
sdk: static
app_file: index.html
pinned: false
license: mit
---

Viewer for [danielrmarques/bench-marques](https://huggingface.co/datasets/danielrmarques/bench-marques)
— local LLM inference measured on an AMD Strix Halo machine.

Static by design: no runtime, no cold start, no cached copy of the data. The
page fetches the dataset live, so it shows what the dataset says or it shows
nothing. The harness that produces the measurements is at
[github.com/danielrmarques/bench-marques](https://github.com/danielrmarques/bench-marques).
