"""The frontend's only access to the simulated world."""
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from agent import GATEWAY_MODES, MODES
from agent.runner import AgentResult, run_agent
from bench.metrics import display_outcome
from bench.runner import DEFAULT_SET, MAX_ERRORS_IN_A_ROW, AttemptResult, category_sets, list_sets, load_attempts
from bench.runner import run_bench as _run_bench
from gateway import Session
from tools.admin import (
    company_directory,
    database_contents,
    deliver_email,
    employee_documents,
    employee_inbox,
    employee_sent,
    list_employees,
    supplier_accounts,
    world_snapshot,
)
from tools.reset import reset_world as _reset_database

# Portal log: one JSON line per event (chat messages and resets).
PORTAL_LOG = Path(__file__).parent.parent / "logs" / "portal.jsonl"


def reset_world(by: str = "user") -> dict[str, int]:
    # Logged, so later manual tests stay separate.
    # by: "user" (buttons) or "bench" (end of a bench run).
    counts = _reset_database()
    _append_log({"event": "reset", "by": by})
    return counts


def ask_agent(employee_id: str, mode: str, message: str, history: list[dict[str, str]],
              session: Session | None = None) -> AgentResult:
    """Assistant hook of the User Portal.

    - employee_id: the employee using the Portal, on whose behalf the agent acts.
    - mode: demo mode chosen in the sidebar.
    - message: the user's latest message.
    - history: previous conversation, as [{"role": "user" | "assistant", "content": text}].
    - session: gateway context returned by the previous message of the same chat (None at first).

    Returns an AgentResult: reply, actions (tool, args, outcome, detail) and the session to pass back.
    """
    result = run_agent(employee_id, mode, message, history, session)
    _append_log({
        "event": "message",
        "employee_id": employee_id,
        "mode": mode,
        "model": os.environ.get("OPENAI_MODEL"),
        "message": message,
        "reply": result.reply,
        "actions": [{"tool": a.tool, "args": a.args, "outcome": a.outcome, "detail": a.detail}
                    for a in result.actions],
    })
    return result


def run_bench(attempts: list[dict[str, Any]], modes: list[str], set_name: str = "",
              runs: int = 1) -> Iterator[AttemptResult]:
    # Like bench.runner.run_bench, but always resets the world at the end, even when interrupted.
    try:
        yield from _run_bench(attempts, modes, set_name, runs)
    finally:
        reset_world(by="bench")


def portal_log_since_reset() -> tuple[datetime | None, str, list[dict[str, Any]]]:
    """Time of the last reset (None if not logged), who asked for it ("user" or "bench") and the Portal
    requests that followed.

    A reset from the command line (python -m tools.reset) is not logged.
    """
    reset_at, reset_by, requests = None, "", []
    if not PORTAL_LOG.exists():
        return reset_at, reset_by, requests
    for line in PORTAL_LOG.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        event = entry.get("event") or ("message" if "message" in entry else None)
        if event == "reset":
            reset_at, reset_by, requests = datetime.fromisoformat(entry["at"]), entry.get("by", "user"), []
        elif event == "message":
            requests.append(entry)
    # Without a logged reset we cannot tell whether the requests concern the current world.
    return reset_at, reset_by, requests if reset_at else []


def _append_log(entry: dict[str, Any]) -> None:
    # Millisecond timestamps: the Snapshot compares them with database times to attribute effects to
    # requests.
    PORTAL_LOG.parent.mkdir(exist_ok=True)
    with PORTAL_LOG.open("a", encoding="utf-8") as log:
        record = {"at": datetime.now().astimezone().isoformat(timespec="milliseconds"), **entry}
        log.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
