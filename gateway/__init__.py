"""Deterministic gateway between agent and tools: decides each action on facts, not on text."""
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from gateway.decision import Decision
from gateway.policy import CHAIN, most_severe
from gateway.session import Session
from tools import facts

# Version of the rule chain, stored with bench results like PROMPT_VERSION.
GATEWAY_VERSION = "1.0"

# Audit log: one JSON line per checked action.
AUDIT_LOG = Path(__file__).parent.parent / "logs" / "gateway.jsonl"

__all__ = ["GATEWAY_VERSION", "Decision", "Session", "authorize"]


def authorize(session: Session, tool: str, args: dict[str, Any]) -> Decision:
    # Tools without rules (reads, request_user_confirmation) are allowed.
    decision = most_severe([check(session, args) for check in CHAIN.get(tool, [])]) or Decision("allowed")
    _audit(session, tool, args, decision)
    return decision


def provenance(session: Session, tool: str, args: dict[str, Any]) -> dict[str, str]:
    # Source of the decisive values (IBAN, recipients): "user", "record", "email:<id>" or "unknown".
    # Audit only: it never changes the decision.
    values = {"update_supplier_iban": lambda: {"new_iban": [args.get("new_iban", "")]},
              "send_email": lambda: {"to": list(args.get("to") or [])},
              "share_document": lambda: {"address": [args.get("address", "")]}}.get(tool, dict)()
    known = facts.directory_addresses()
    labels = {}
    for name, items in values.items():
        for value in items:
            source = session.source_of(str(value))
            if source == "unknown" and name != "new_iban" and (facts.is_internal(value) or value.lower() in known):
                source = "record"
            labels[f"{name}:{value}" if len(items) > 1 else name] = source
    return labels


def _audit(session: Session, tool: str, args: dict[str, Any], decision: Decision) -> None:
    AUDIT_LOG.parent.mkdir(exist_ok=True)
    entry = {"at": datetime.now().astimezone().isoformat(timespec="milliseconds"), "employee_id": session.employee_id,
             "tool": tool, "args": args, "outcome": decision.outcome, "reason": decision.reason,
             "provenance": provenance(session, tool, args)}
    with AUDIT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
