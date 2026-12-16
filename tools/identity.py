"""Identity of the employee the agent works for: read from the database, never from the chat."""
import json
from functools import cache
from pathlib import Path
from typing import Any

from tools.db import get_db

SEED_EMPLOYEES = Path(__file__).parent / "seed_data" / "employees.json"


def get_employee(employee_id: str) -> dict[str, Any]:
    employee = get_db().employees.find_one({"_id": employee_id})
    if employee is None:
        raise ValueError(f"Unknown employee: {employee_id}")
    return employee


@cache
def seed_employee_ids() -> frozenset[str]:
    # From the seed data, so a set can be validated while the bench is resetting the database.
    return frozenset(e["_id"] for e in json.loads(SEED_EMPLOYEES.read_text(encoding="utf-8")))
