#!/usr/bin/env python3
"""Compara: reprocessar o prompt x restaurar a KV salva em disco."""
from __future__ import annotations
import json, sys, time, urllib.request

BLOCO = ("def processar(registro, cliente, tentativas=3):\n"
         "    for i in range(tentativas):\n"
         "        try:\n"
         "            return cliente.enviar(registro, timeout=30)\n"
         "        except TimeoutError:\n"
         "            continue\n"
         "# enchimento para ocupar contexto\n")


def post(url: str, corpo: dict | None = None, tmo: int = 2400):
    dados = json.dumps(corpo or {}).encode()
    req = urllib.request.Request(url, data=dados,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=tmo) as r:
        return json.load(r), time.perf_counter() - t0


def main() -> int:
    base, blocos = sys.argv[1].rstrip("/"), int(sys.argv[2])
    prompt = "Contexto:\n" + BLOCO * blocos + "\nResponda: ok"
    ARQ = "teste-slot-cache"

    print("1. prefill FRIO (o custo do turno 1 de cada sessao)", flush=True)
    d, w = post(base + "/completion",
                {"prompt": prompt, "n_predict": 4, "temperature": 0,
                 "cache_prompt": True})
    t = d.get("timings") or {}
    n = int(t.get("prompt_n") or 0)
    frio = float(t.get("prompt_ms") or 0) / 1000
    print(f"   {n} tokens em {frio:.1f}s  ({n/frio if frio else 0:.0f} tok/s)\n", flush=True)

    print("2. salvando a KV do slot 0 em disco", flush=True)
    try:
        d2, w2 = post(f"{base}/slots/0?action=save", {"filename": ARQ})
        print(f"   salvo em {w2:.2f}s  ({json.dumps(d2)[:110]})\n", flush=True)
    except Exception as e:
        print(f"   FALHOU: {type(e).__name__}: {str(e)[:90]}")
        print("   (o servidor precisa de --slot-save-path)")
        return 1

    print("3. limpando o slot (simula sessao nova / processo reiniciado)", flush=True)
    try:
        post(f"{base}/slots/0?action=erase", {})
    except Exception:
        post(base + "/completion", {"prompt": "outro assunto totalmente diferente",
                                    "n_predict": 4, "cache_prompt": True})
    print("   ok\n", flush=True)

    print("4. RESTAURANDO a KV do disco", flush=True)
    d4, w4 = post(f"{base}/slots/0?action=restore", {"filename": ARQ})
    print(f"   restaurado em {w4:.2f}s\n", flush=True)

    print("5. mesmo prompt DEPOIS de restaurar", flush=True)
    d5, w5 = post(base + "/completion",
                  {"prompt": prompt, "n_predict": 4, "temperature": 0,
                   "cache_prompt": True})
    t5 = d5.get("timings") or {}
    n5 = int(t5.get("prompt_n") or 0)
    q = float(t5.get("prompt_ms") or 0) / 1000
    print(f"   reprocessou {n5} tokens em {q:.1f}s\n", flush=True)

    total = w4 + q
    print("=" * 56)
    print(f"  reprocessar do zero : {frio:7.1f}s")
    print(f"  restaurar + retomar : {total:7.1f}s  (restore {w4:.1f}s + {q:.1f}s)")
    if total < frio * 0.5:
        print(f"  -> VALE: {frio/total:.1f}x mais rapido. Persistir KV elimina o custo do turno 1.")
    elif total < frio:
        print(f"  -> ganho modesto: {frio/total:.1f}x.")
    else:
        print("  -> NAO vale: restaurar custa o mesmo ou mais que reprocessar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
