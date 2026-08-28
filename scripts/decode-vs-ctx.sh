#!/usr/bin/env bash
# Does GENERATION speed fall off as context grows?
#
#   ./decode-vs-ctx.sh [n_predict]
#   BENCH_URL=http://host:8080 ./decode-vs-ctx.sh
#
# This decides whether the ROCm backend is worth testing. Strix Halo reports
# claim Vulkan degrades above ~4K of context while ROCm with Flash Attention
# stays stable above 8K. We never measured it -- every health probe uses a
# short prompt. If decode does not fall off, switching backends would gain
# nothing, and switching would invalidate the entire calibration.
#
# REQUIRES a healthy machine: run your health check first.
set -uo pipefail
cd "$(dirname "$0")" && source ./_common.sh
URL=$(bench_url "${2:-}"); require_server "$URL"
python3 ./_props.py "$URL" | sed 's/^/  /'
echo
echo "WARNING: 60k contexts take minutes in prefill alone. Estimate: 10-20 min."
echo
exec python3 ./_decode_ctx.py "$URL" "${1:-200}"
