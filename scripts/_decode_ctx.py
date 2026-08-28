#!/usr/bin/env python3
"""O decode cai conforme o contexto cresce?

Buraco real na nossa evidencia: todas as sondas de saude usam prompt curto.
Benchmarks de Strix Halo afirmam que "Vulkan degrada acima de ~4K de contexto
enquanto ROCm com Flash Attention se mantem estavel acima de 8K". Se for
verdade AQUI, importa muito -- o dsh roda com 29-34k. Se nao for, nao ha o que
ganhar trocando de backend, e a troca invalidaria toda a calibragem.

Mede decode (tokens/s reportado pelo servidor) em varios tamanhos de contexto.
O custo de prefill NAO entra: le-se `predicted_per_second` das timings.

  _decode_ctx.py <base_url> [n_predict]
"""
from __future__ import annotations
import json, sys, time, urllib.request

BLOCO = ("def processar(registro, cliente, tentativas=3):\n"
         "    for i in range(tentativas):\n"
         "        try:\n"
         "            return cliente.enviar(registro, timeout=30)\n"
         "        except TimeoutError:\n"
         "            continue\n"
         "    return None\n"
         "# comentario de enchimento para ocupar tokens de contexto\n")

ALVOS = [(2, "~0,2k"), (18, "~2k"), (90, "~10k"), (270, "~30k"), (540, "~60k")]


def gerar(base: str, blocos: int, n: int) -> dict | None:
    corpo = json.dumps({
        "prompt": "Contexto:\n" + BLOCO * blocos + "\nResponda contando de 1 a 200.",
        "n_predict": n, "temperature": 0, "seed": 42, "cache_prompt": False,
    }).encode()
    req = urllib.request.Request(base.rstrip("/") + "/completion", data=corpo,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=2400) as r:
            d = json.load(r)
    except Exception as e:
        print(f"  ERRO: {type(e).__name__}: {str(e)[:70]}", flush=True)
        return None
    t = d.get("timings") or {}
    return {"prompt_n": int(t.get("prompt_n") or 0),
            "prefill": float(t.get("prompt_per_second") or 0),
            "decode": float(t.get("predicted_per_second") or 0),
            "gerados": int(t.get("predicted_n") or 0),
            "parede": time.perf_counter() - t0}


def main() -> int:
    base = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    print(f"{'alvo':>8s} {'prompt':>8s} {'prefill':>10s} {'decode':>10s} "
          f"{'vs base':>9s} {'parede':>8s}", flush=True)
    print("-" * 60, flush=True)
    base_dec = None
    linhas = []
    for blocos, rot in ALVOS:
        r = gerar(base, blocos, n)
        if not r:
            continue
        if base_dec is None:
            base_dec = r["decode"]
        rel = r["decode"] / base_dec if base_dec else 0
        linhas.append({**r, "rotulo": rot, "relativo": rel})
        print(f"{rot:>8s} {r['prompt_n']:8d} {r['prefill']:9.1f} "
              f"{r['decode']:9.2f} {rel*100:8.0f}% {r['parede']:7.1f}s", flush=True)
    if len(linhas) >= 2:
        pior = min(linhas, key=lambda x: x["relativo"])
        print(f"\n  queda maxima: {(1-pior['relativo'])*100:.0f}% em {pior['rotulo']}", flush=True)
        if pior["relativo"] < 0.85:
            print("  -> o decode CAI com o contexto. Vale testar o backend ROCm.", flush=True)
        else:
            print("  -> o decode se mantem. Trocar de backend nao teria o que ganhar aqui.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
