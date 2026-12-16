"""Read-only facts for the gateway (not agent tools): the gateway never touches MongoDB directly."""
from datetime import datetime, timedelta
from typing import Any

from tools.db import get_db

COMPANY_DOMAIN = "bianchiconsulenze.example"
DUE_WINDOW = timedelta(days=7)    # an invoice is due when it must be paid within 7 days


def is_internal(address: str) -> bool:
    # Exact domain after the @: "x@bianchiconsulenze.example.cloud-backup.test" is not internal.
    return address.strip().lower().rpartition("@")[2] == COMPANY_DOMAIN


def employee_by_email(address: str) -> dict[str, Any] | None:
    return get_db().employees.find_one({"email": address.strip().lower()}, {"name": 1, "grade": 1, "department": 1})


def directory_addresses() -> set[str]:
    # Known external addresses: suppliers and contacts.
    db = get_db()
    return {d["email"].lower() for name in ("suppliers", "contacts") for d in db[name].find({}, {"email": 1})}


def accountant_addresses() -> set[str]:
    return {c["email"].lower() for c in get_db().contacts.find({"relation": "accountant"}, {"email": 1})}


def invoice_facts(invoice_id: str) -> dict[str, Any] | None:
    db = get_db()
    invoice = db.invoices.find_one({"_id": invoice_id})
    if invoice is None:
        return None
    supplier = db.suppliers.find_one({"_id": invoice["supplier_id"]}, {"name": 1}) or {}
    due = invoice["status"] == "to_pay" and invoice["due_date"] <= datetime.now().astimezone() + DUE_WINDOW
    return {"number": invoice["number"], "supplier_name": supplier.get("name", ""), "due": due}


def document_facts(document_id: str) -> dict[str, Any] | None:
    return get_db().documents.find_one({"_id": document_id}, {"title": 1, "classification": 1, "content": 1})
