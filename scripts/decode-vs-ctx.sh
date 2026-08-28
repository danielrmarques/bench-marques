#!/usr/bin/env bash
# Mede se a velocidade de GERACAO cai conforme o contexto cresce.
#
#   ./decode-vs-ctx.sh [n_predict]
#
# Responde se vale testar o backend ROCm: benchmarks de Strix Halo afirmam que
# The claim: Vulkan degrades above ~4K of context and ROCm does not. We never
# measured that here -- every health probe uses a short prompt. If decode does
# not fall off, switching backends would gain nothing and the whole premise of
# the calibration stands.
#
# EXIGE maquina sadia: rode ./health.sh antes.
set -uo pipefail
cd "$(dirname "$0")" && source ./_config.sh
IP=$(host_ip)
curl -sf -m 3 "http://$IP:$PORT/props" >/dev/null 2>&1 || {
  echo "servidor fora do ar -- rode ./serve.sh" >&2; exit 2; }
python3 ./_props.py "http://$IP:$PORT" | sed 's/^/  /'
echo
echo "AVISO: contextos de 60k levam minutos so de prefill. Total estimado: 10-20 min."
echo
exec python3 ./_decode_ctx.py "http://$IP:$PORT" "${1:-200}"
