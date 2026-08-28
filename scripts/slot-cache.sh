#!/usr/bin/env bash
# Does restoring KV from disk beat re-processing the prompt?
#
#   ./slot-cache.sh [blocks]
#   BENCH_URL=http://host:8080 ./slot-cache.sh
#
# Turn 1 of every session costs 60-220 s of prefill, and it is the only cost the
# prefix cache does NOT cover: that cache lives in slot RAM and dies with the
# process. llama.cpp can save/restore a slot's KV to a file. If restoring is
# much cheaper than re-processing, the cost disappears -- which is exactly what
# LMCache promises, without changing stacks.
#
# REQUIRES a healthy machine and a server started with --slot-save-path.
set -uo pipefail
cd "$(dirname "$0")" && source ./_common.sh
URL=$(bench_url "${2:-}"); require_server "$URL"
exec python3 ./_slot_cache.py "$URL" "${1:-90}"
