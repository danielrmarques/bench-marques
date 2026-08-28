#!/usr/bin/env bash
# Restaurar KV do disco bate reprocessar o prompt?
#
#   ./slot-cache.sh [blocos]
#
# O turno 1 de cada sessao custa 60-220s de prefill, e e o unico custo que o
# cache de prefixo NAO cobre (ele vive na RAM do slot e morre com o processo).
# O llama.cpp sabe salvar/restaurar a KV de um slot em arquivo. Se restaurar for
# muito mais barato que reprocessar, esse custo desaparece -- e e exatamente o
# que o LMCache promete, sem trocar de pilha.
#
# EXIGE maquina sadia (./health.sh) e servidor com --slot-save-path.
set -uo pipefail
cd "$(dirname "$0")" && source ./_config.sh
IP=$(host_ip); BL="${1:-90}"
curl -sf -m 3 "http://$IP:$PORT/props" >/dev/null 2>&1 || { echo "servidor fora do ar" >&2; exit 2; }
exec python3 ./_slot_cache.py "http://$IP:$PORT" "$BL"
