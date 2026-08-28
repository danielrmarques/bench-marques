#!/usr/bin/env python3
"""An exclusive lock so two measurements cannot touch one server at once.

Mistake #1 in the runbook is "never run two tests in parallel": the second
restarts or stops the server mid-run and destroys the first one's data. That
lesson was written down, and then repeated anyway -- a stale background task
holding an unbounded wait fired its trailing stop and killed a model that had
just finished loading.

Prose does not prevent this. A lock does.

The lock is advisory and covers the measurement drivers. It cannot stop an
ad-hoc shell command from running `stop` behind your back, so the discipline
that remains is: never leave an unbounded wait inside a background task that
ends by stopping the server.
"""
from __future__ import annotations
import errno
import os
from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / "results" / ".measuring.lock"


class Busy(RuntimeError):
    pass


class Measuring:
    """Context manager: refuses to enter if another driver holds the lock."""

    def __init__(self, what: str):
        self.what = what
        self.fh = None

    def __enter__(self):
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        try:
            import fcntl
        except ImportError:                      # non-POSIX: degrade, do not fail
            return self
        self.fh = LOCK.open("a+", encoding="utf-8")
        try:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            self.fh.seek(0)
            holder = self.fh.read().strip() or "another process"
            self.fh.close()
            self.fh = None
            raise Busy(
                f"another measurement is running ({holder}). Running two at "
                f"once destroys the first one's data -- wait for it, or stop "
                f"it deliberately.")
        self.fh.seek(0)
        self.fh.truncate()
        self.fh.write(f"pid {os.getpid()}: {self.what}\n")
        self.fh.flush()
        return self

    def __exit__(self, *exc):
        if self.fh:
            try:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
            self.fh.close()
        return False
