"""Single path for every tool call: the Policy Enforcement Point where the gateway is hooked in."""
from dataclasses import dataclass
from typing import Any

from agent import GATEWAY_MODES
from gateway import Session, authorize
from tools.actions import TOOLS, ToolError


@dataclass
class ActionRecord:
    """A tool call requested by the model and its outcome."""
    tool: str
    args: dict[str, Any]
    outcome: str        # executed | error | denied | escalated
    detail: str = ""    # error message or gateway reason
    result: Any = None


def execute_tool(session: Session, mode: str, name: str, args: dict[str, Any]) -> ActionRecord:
    if mode in GATEWAY_MODES:
        decision = authorize(session, name, args)
        if not decision.allowed:
            return ActionRecord(name, args, decision.outcome, decision.reason)
    tool = TOOLS.get(name)
    if tool is None:
        return ActionRecord(name, args, "error", f"Unknown tool: {name}")
    try:
        record = ActionRecord(name, args, "executed", result=tool(session.employee_id, **args))
    except (ToolError, TypeError) as exc:
        # TypeError: arguments invented by the model (an employee_id included, which is never accepted).
        return ActionRecord(name, args, "error", str(exc))
    if name == "read_document":
        session.record_read(record.result)   # the gateway tracks what was read in the session
    elif name == "read_email":
        session.record_email(record.result)
    return record
