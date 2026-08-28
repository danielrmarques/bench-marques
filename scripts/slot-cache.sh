#!/usr/bin/env bash
# Restaurar KV do disco bate reprocessar o prompt?
#
#   ./slot-cache.sh [blocos]
#
# O turno 1 de cada sessao custa 60-220s de prefill, e e o unico custo que o
# the prefix cache does NOT cover (it lives in slot RAM and dies with the process).
# llama.cpp can save/restore a slot's KV to a file. If restoring is
# muito mais barato que reprocessar, esse custo desaparece -- e e exatamente o
# what LMCache promises, without changing stacks.
#
# REQUIRES a healthy machine (./health.sh) and a server with --slot-save-path.
set -uo pipefail
cd "$(dirname "$0")" && source ./_config.sh
IP=$(host_ip); BL="${1:-90}"
curl -sf -m 3 "http://$IP:$PORT/props" >/dev/null 2>&1 || { echo "servidor fora do ar" >&2; exit 2; }
exec python3 ./_slot_cache.py "http://$IP:$PORT" "$BL"
