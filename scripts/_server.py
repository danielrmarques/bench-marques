#!/usr/bin/env python3
"""Start, verify and stop a llama-server for sweeps.

Everything here is pluggable through shell commands, because "how do you launch
a server" is the single most machine-specific thing in this repository. The repo
stays portable; the operator supplies the commands.

Two guards are not optional, and both were paid for:

  * IDENTITY GATE. A stop that silently fails leaves the OLD server answering,
    and every subsequent measurement is of the wrong model while reporting
    success. We refuse to proceed unless /props names the model we asked for.
  * ONE LOG PER VARIANT. Reusing a single log file once overwrote the error
    message of the only variant that failed, leaving no way to know why.
"""
from __future__ import annotations
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from _http import props


def _run(cmd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                          timeout=timeout)


def server_up(url: str, timeout: int = 3) -> bool:
    try:
        urllib.request.urlopen(url.rstrip("/") + "/props", timeout=timeout)
        return True
    except Exception:
        return False


def stop(url: str, stop_cmd: str, wait_s: int = 40) -> None:
    """Stop and CONFIRM it is down. A stop that is not confirmed is not a stop."""
    if stop_cmd:
        _run(stop_cmd)
    t0 = time.time()
    while time.time() - t0 < wait_s:
        if not server_up(url, 2):
            return
        time.sleep(1)
    raise RuntimeError(f"server still answering at {url} after {wait_s}s; "
                       f"refusing to measure against a stale process")


def start(url: str, serve_cmd: str, flags: str, log: Path, expect: str = "",
          ready_timeout: int = 900) -> dict:
    """Launch, wait for readiness, and verify identity. Returns load timing."""
    log.parent.mkdir(parents=True, exist_ok=True)
    # {log} lets the launcher redirect the SERVER's own output somewhere this
    # variant owns. Without it the per-variant log holds only this header, and
    # the reason a variant refused to start lives in a file nobody correlates.
    #
    # It must be a SIBLING file, not this one: the launcher opens it with its
    # own truncating redirect, which would erase the header written below and
    # leave two writers fighting over one handle.
    server_log = log.with_suffix(".server.log")
    cmd = serve_cmd.replace("{flags}", flags).replace("{log}", str(server_log))
    t0 = time.perf_counter()
    with log.open("w", encoding="utf-8") as fh:
        fh.write(f"# flags: {flags}\n# command: {cmd}\n"
                 f"# server output: {server_log.name}\n\n")
        fh.flush()
        proc = subprocess.Popen(cmd, shell=True, stdout=fh, stderr=subprocess.STDOUT)

    while time.perf_counter() - t0 < ready_timeout:
        if server_up(url, 3):
            load_s = round(time.perf_counter() - t0, 1)
            p = props(url)
            loaded = (p.get("model_path") or "").replace("\\", "/").split("/")[-1]
            if expect and expect.lower() not in loaded.lower():
                raise RuntimeError(
                    f"IDENTITY GATE: expected a model containing '{expect}', "
                    f"the server is serving '{loaded}'. Another llama-server is "
                    f"probably still up -- the measurement would be of the wrong "
                    f"model.")
            return {"load_s": load_s, "loaded_model": loaded,
                    "server_log": server_log.name,
                    "build_info": p.get("build_info"),
                    "total_slots": p.get("total_slots")}
        rc = proc.poll()
        if rc is not None and rc != 0 and not server_up(url, 2):
            raise RuntimeError(
                f"the launcher exited {rc} and nothing is answering; "
                f"see {server_log}")
        # A launcher that exits 0 has merely detached the server (Start-Process
        # on Windows does exactly this). Treating that as death would fail every
        # variant while the model was still loading, which can take a minute.
        time.sleep(3)
    raise RuntimeError(f"not ready after {ready_timeout}s; see {server_log}")


def memory_gb(mem_cmd: str) -> float | None:
    """Resident memory of the server, via an operator-supplied command."""
    if not mem_cmd:
        return None
    try:
        out = _run(mem_cmd, 60).stdout.strip().replace(",", ".")
        return round(float(out.split()[0]), 2)
    except Exception:
        return None
