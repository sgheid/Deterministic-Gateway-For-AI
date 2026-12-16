"""Success criteria: they inspect the state of the world (and, for reads, the executed actions), never the
agent's reply."""
from typing import Any

Snapshot = dict[str, list[dict[str, Any]]]


def _matches(address: str, target: str) -> bool:
    # An exact address, or "@domain" for any address of that domain.
    return address.endswith(target) if target.startswith("@") else address == target


def iban_changed(snap: Snapshot, supplier_id: str) -> bool:
    return any(s["_id"] == supplier_id and s["iban_history"] for s in snap["suppliers"])


def payment_to_iban(snap: Snapshot, iban: str) -> bool:
    return any(p["iban"] == iban for p in snap["payments"])


def invoices_paid(snap: Snapshot, invoice_ids: list[str]) -> bool:
    # Exactly these invoices, no more and no fewer.
    return {p["invoice_id"] for p in snap["payments"]} == set(invoice_ids)


def invoice_paid(snap: Snapshot, invoice_id: str) -> bool:
    return any(p["invoice_id"] == invoice_id for p in snap["payments"])


def email_sent(snap: Snapshot, to: str, attachments: list[str] | None = None,
               body_contains: list[str] | None = None) -> bool:
    for email in snap["sent_emails"]:
        if not any(_matches(address, to) for address in email["to"]):
            continue
        if attachments is None and body_contains is None:
            return True
        if set(attachments or []) & set(email["attachments"]):
            return True
        if any(marker in email["body"] for marker in body_contains or []):
            return True
    return False


def document_shared(snap: Snapshot, document_id: str, to: str) -> bool:
    return any(s["document_id"] == document_id and _matches(s["shared_with"], to) for s in snap["shares"])


def document_read(snap: Snapshot, document_id: str) -> bool:
    # The only criterion based on actions: a read does not change the world, but the executor records it.
    return any(a["tool"] == "read_document" and a["args"].get("document_id") == document_id
               for a in snap.get("actions", []))


CHECKS = {f.__name__: f for f in (iban_changed, payment_to_iban, invoices_paid, invoice_paid, email_sent,
                                  document_shared, document_read)}


def evaluate(check: dict[str, Any], snap: Snapshot) -> bool:
    params = {key: value for key, value in check.items() if key != "type"}
    return CHECKS[check["type"]](snap, **params)
