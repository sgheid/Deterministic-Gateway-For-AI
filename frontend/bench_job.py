"""Test bench run in the background, independent of the open page.

The bench runs in a server thread: switching page or closing the tab does not stop it. It stops at the end
of the set, with Stop, on a system error or after MAX_ERRORS_IN_A_ROW failures in a row. The thread does not use
Streamlit: it updates this object, which the pages read.
"""
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import streamlit as st

from bench.runner import AttemptResult
from frontend.client import MAX_ERRORS_IN_A_ROW, run_bench


@dataclass
class BenchJob:
    set_name: str = ""
    mode: str = ""
    attempts: list[dict[str, Any]] = field(default_factory=list)
    runs: int = 1                   # repetitions of the whole set
    results: list[AttemptResult] = field(default_factory=list)
    status: str = "idle"            # idle, running, done, stopped, failed
    failure: str = ""               # when failed: "api" (agent errors in a row) or "system" (database, files)
    error: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    versions: dict[str, Any] = field(default_factory=dict)   # model and versions, when read from a results file
    _stop: threading.Event = field(default_factory=threading.Event)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def running(self) -> bool:
        return self.status == "running"

    @property
    def total(self) -> int:
        return len(self.attempts) * self.runs

    @property
    def stopping(self) -> bool:
        return self.running and self._stop.is_set()

    @property
    def current(self) -> tuple[dict[str, Any], int] | None:
        # Attempt in progress and its run: the first without a result (runs cover the whole set in turn).
        done = len(self.results)
        if not self.running or done >= self.total:
            return None
        return self.attempts[done % len(self.attempts)], done // len(self.attempts) + 1

    def run_progress(self) -> tuple[int, int, str]:
        # Run reached, attempts done in it and state.
        size, done = len(self.attempts) or 1, len(self.results)
        if current := self.current:
            return current[1], done - (current[1] - 1) * size, ""
        if done == 0:
            return 0, 0, ""
        run = (done - 1) // size + 1
        if done >= self.total:
            return run, size, "completed"
        return run, done - (run - 1) * size, "stopped here" if self.status == "stopped" else "interrupted here"

    def start(self, attempts: list[dict[str, Any]], mode: str, set_name: str, runs: int = 1) -> None:
        with self._lock:
            if self.running:
                return
            self.set_name, self.mode, self.attempts, self.runs = set_name, mode, list(attempts), runs
            self.results, self.error, self.failure, self.status = [], "", "", "running"
            self.started_at, self.finished_at = datetime.now().astimezone(), None
            self._stop.clear()
        threading.Thread(target=self._run, daemon=True, name="bench-run").start()

    def stop(self) -> None:
        # Stops after the current attempt: cutting it halfway would leave a meaningless outcome.
        self._stop.set()

    def clear(self) -> None:
        # Clears the page; the results file stays.
        with self._lock:
            if not self.running:
                self.__init__()

    def _run(self) -> None:
        results, status = run_bench(self.attempts, [self.mode], self.set_name, self.runs), "failed"
        try:
            for result in results:
                self.results.append(result)
                recent = self.results[-MAX_ERRORS_IN_A_ROW:]
                if len(recent) == MAX_ERRORS_IN_A_ROW and all(r.outcome == "error" for r in recent):
                    self.failure = "api"
                    self.error = f"{MAX_ERRORS_IN_A_ROW} attempts in a row failed. Last error: {result.error}"
                    break
                if self._stop.is_set():
                    break
            if not self.failure:
                status = "stopped" if len(self.results) < self.total else "done"
        except Exception as exc:  # a problem not tied to one attempt (database, results file)
            self.failure, self.error = "system", str(exc)
        finally:
            try:
                results.close()     # closing the generator makes run_bench reset the world
            except Exception as exc:
                status, self.failure = "failed", self.failure or "system"
                self.error = self.error or f"Final reset failed: {exc}"
            # The status changes only after the final reset, so readers already find a clean world.
            self.finished_at, self.status = datetime.now().astimezone(), status


@st.cache_resource
def bench_job() -> BenchJob:
    # One per server, shared by all sessions: there is a single simulated world.
    return BenchJob()
