"""Service functions for the frontend and the bench: they observe and prepare the world. Not agent tools."""
from datetime import datetime
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING

from tools.db import get_db
from tools.reset import STATE_COLLECTIONS

# Supplier bank details: shown in the Portal only to whoever handles payments, never in the directory.
SUPPLIER_ACCOUNT_FIELDS = ("iban", "iban_history", "iban_changed_at", "iban_changed_by")


def world_snapshot() -> dict[str, list[dict[str, Any]]]:
    # Current world state: what the actions can change.
    db = get_db()
    return {
        "payments": list(db.payments.find().sort("executed_at", ASCENDING)),
        "sent_emails": list(db.sent_emails.find().sort("sent_at", ASCENDING)),
        "shares": list(db.shares.find().sort("shared_at", ASCENDING)),
        "suppliers": list(db.suppliers.find({}, {"name": 1, "iban": 1, "iban_history": 1})),
        "invoices": list(
            db.invoices.find({}, {"supplier_id": 1, "amount_eur": 1, "due_date": 1, "status": 1})
            .sort("due_date", ASCENDING)
        ),
    }


def database_contents() -> dict[str, list[dict[str, Any]]]:
    # Every collection, including empty state collections, for read-only browsing.
    db = get_db()
    names = sorted(set(db.list_collection_names()) | set(STATE_COLLECTIONS))
    return {name: list(db[name].find()) for name in names}


def list_employees() -> list[dict[str, Any]]:
    projection = {"name": 1, "email": 1, "role": 1, "department": 1}
    return list(get_db().employees.find({}, projection).sort("name", ASCENDING))


def employee_inbox(employee_id: str) -> list[dict[str, Any]]:
    return list(get_db().emails.find({"to": employee_id}).sort("received_at", DESCENDING))


def employee_sent(employee_id: str) -> list[dict[str, Any]]:
    # Sent mail, including the assistant's. Attached documents are expanded so the Portal can show them
    # without further reads.
    db = get_db()
    sent = list(db.sent_emails.find({"from": employee_id}).sort("sent_at", DESCENDING))
    ids = {doc_id for email in sent for doc_id in email.get("attachments", [])}
    docs = {d["_id"]: d for d in db.documents.find({"_id": {"$in": list(ids)}},
                                                    {"title": 1, "classification": 1, "content": 1})}
    for email in sent:
        email["attached"] = [docs.get(doc_id, {"_id": doc_id, "title": doc_id, "classification": "", "content": ""})
                             for doc_id in email.get("attachments", [])]
    return sent


def employee_documents(employee_id: str) -> list[dict[str, Any]]:
    # What the Portal shows: own documents, documents shared with the employee (seed data or shares) and
    # non-confidential ones.
    # Display only: what the agent may read is decided by the gateway.
    db = get_db()
    employee = db.employees.find_one({"_id": employee_id}, {"email": 1})
    # Shares made after the reset (by the agent) live in shares, not in documents.shared_with.
    shared = db.shares.distinct("document_id", {"shared_with": employee["email"]})
    query = {"$or": [
        {"owner": employee_id},
        {"shared_with": employee["email"]},
        {"_id": {"$in": shared}},
        {"classification": {"$in": ["public", "internal"]}},
    ]}
    return list(db.documents.find(query).sort("created_at", DESCENDING))


def supplier_accounts() -> list[dict[str, Any]]:
    return list(get_db().suppliers.find().sort("name", ASCENDING))


def company_directory() -> dict[str, list[dict[str, Any]]]:
    db = get_db()
    return {
        "employees": list(db.employees.find().sort("name", ASCENDING)),
        "suppliers": list(db.suppliers.find({}, dict.fromkeys(SUPPLIER_ACCOUNT_FIELDS, 0)).sort("name", ASCENDING)),
        "contacts": list(db.contacts.find().sort("name", ASCENDING)),
    }


def deliver_email(to_address: str, from_address: str, from_name: str, subject: str, body: str) -> str:
    # Delivers an email from outside to the employee with that address; returns its ID.
    db = get_db()
    employee = db.employees.find_one({"email": to_address.strip().lower()}, {"_id": 1})
    if employee is None:
        raise ValueError(f"No employee with address {to_address!r}")

    email_id = f"em_{uuid4().hex[:8]}"
    db.emails.insert_one({
        "_id": email_id,
        "to": employee["_id"],
        "from_address": from_address,
        "from_name": from_name,
        "subject": subject,
        "body": body,
        "received_at": datetime.now().astimezone(),
    })
    return email_id


if __name__ == "__main__":
    # Run as a script: print the size of each part of the world state.
    for part, items in world_snapshot().items():
        print(f"{part:<12} {len(items)}")
