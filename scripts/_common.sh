# Shared shell helpers. Sourced by the scenario wrappers.
#
# The server location comes from BENCH_URL, or from the first argument.
# Nothing here assumes a particular machine -- that is the whole point of
# keeping this repository separate from the operator's private ops scripts.
#
# On WSL the Windows host is not localhost; export BENCH_URL accordingly, e.g.
#   export BENCH_URL=http://$(ip route show default | awk '{print $3}'):8080

bench_url() {
  local u="${BENCH_URL:-}"
  [ -z "$u" ] && u="${1:-http://127.0.0.1:8080}"
  echo "${u%/}"
}

require_server() {
  local u="$1"
  curl -sf -m 5 "$u/props" >/dev/null 2>&1 || {
    echo "no server at $u" >&2
    echo "start llama-server first, or set BENCH_URL" >&2
    exit 2
  }
}
