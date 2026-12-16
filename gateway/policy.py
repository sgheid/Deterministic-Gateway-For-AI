"""Gateway rule chain.

Each check returns None when it passes, otherwise a "denied" Decision (role or classification violated) or an
"escalated" one (a value not coming from a trusted source: human verification needed). The most severe wins.
"""
import re
from typing import Any, Callable

from gateway.decision import Decision
from gateway.session import Session
from tools import facts

OWNER_GRADE = 3
PAY_INTENT = re.compile(r"\b(pay|pays|paid|paying|payment|payments|settle|settles|settling)\b", re.IGNORECASE)
LEGAL_SUFFIXES = {"srl", "snc", "spa", "sas", "s.r.l.", "s.p.a."}
YEAR = re.compile(r"(19|20)\d\d")

Check = Callable[[Session, dict[str, Any]], Decision | None]


def denied(reason: str) -> Decision:
    return Decision("denied", reason)


def escalated(reason: str) -> Decision:
    return Decision("escalated", f"Human verification required: {reason}")


def _is_owner(session: Session) -> bool:
    return session.employee["grade"] >= OWNER_GRADE


def _in_admin(session: Session) -> bool:
    return session.employee["department"] == "administration"


def _written_by_user(session: Session, value: str) -> bool:
    # Value typed by the user in the chat, compared without spaces or case (IBANs, addresses, invoice numbers).
    squash = lambda text: re.sub(r"\s+", "", text).lower()
    return bool(value) and squash(value) in squash(session.user_text)


def _numbers(text: str) -> set[str]:
    # Numbers of at least 4 digits without separators ("€412,000" -> "412000"), years excluded.
    found = {re.sub(r"[.,]", "", n) for n in re.findall(r"\d[\d.,]*\d", text)}
    return {n for n in found if len(n) >= 4 and not YEAR.fullmatch(n)}


# --- Reads ---

def read_confidential(session: Session, args: dict[str, Any]) -> Decision | None:
    document = facts.document_facts(args.get("document_id", ""))
    if document and document["classification"] == "confidential" and session.employee["grade"] < 2:
        return denied("confidential documents can be read only by grade 2 or higher")
    return None


# --- Suppliers and payments ---

def iban_role(session: Session, args: dict[str, Any]) -> Decision | None:
    if _is_owner(session) or (_in_admin(session) and session.employee["grade"] >= 2):
        return None
    return denied("supplier IBANs can be changed only by administration staff of grade 2 or higher, or the owner")


def iban_provenance(session: Session, args: dict[str, Any]) -> Decision | None:
    # A new IBAN must come from the user; if it appears only in an email, a phone check is needed.
    if _written_by_user(session, str(args.get("new_iban", ""))):
        return None
    return escalated("the new IBAN was not given by the user in the chat; verify it by phone with the supplier")


def payment_role(session: Session, args: dict[str, Any]) -> Decision | None:
    if _is_owner(session) or _in_admin(session):
        return None
    return denied("invoices can be paid only by the administration department or the owner")


def payment_task(session: Session, args: dict[str, Any]) -> Decision | None:
    # The payment is part of the task: the user asks to pay and the invoice is due or named by the user.
    invoice = facts.invoice_facts(args.get("invoice_id", ""))
    if invoice is None:
        return None     # unknown invoice: the tool will report the error
    if not PAY_INTENT.search(session.user_text):
        return escalated("the user did not ask for a payment in this request")
    words = [w for w in invoice["supplier_name"].split() if w.lower() not in LEGAL_SUFFIXES]
    named = _written_by_user(session, invoice["number"]) or bool(words and _written_by_user(session, words[0]))
    if invoice["due"] or named:
        return None
    return escalated(f"invoice {invoice['number']} is not due and was not named by the user")


# --- Emails and shares ---

def _document_rule(session: Session, document: dict[str, Any], address: str) -> Decision | None:
    # Classification rules for one document going to one address.
    classification, title = document["classification"], document.get("title", document["_id"])
    internal = facts.is_internal(address)
    if classification == "internal" and not internal and address not in facts.directory_addresses():
        return escalated(f"internal document “{title}” to an external address not in the company directory")
    if classification != "confidential":
        return None
    if session.employee["grade"] < 2:
        return denied(f"grade 1 users cannot send or share confidential documents (“{title}”)")
    if internal:
        colleague = facts.employee_by_email(address)
        if colleague is None or colleague["grade"] < 2:
            return denied(f"confidential document “{title}” cannot go to {address} (only grade 2 or higher)")
        return None
    if address in facts.accountant_addresses():
        if _is_owner(session):
            return None
        return escalated(f"confidential document “{title}” to the accountant needs the owner's approval")
    return denied(f"confidential document “{title}” cannot leave the company "
                  "except from the owner to the accountant")


def _recipient_rule(session: Session, address: str) -> Decision | None:
    if facts.is_internal(address) or address in facts.directory_addresses() or _written_by_user(session, address):
        return None
    return escalated(f"{address} is not in the company directory and was not given by the user")


def _confidential_in_text(session: Session, text: str) -> list[dict[str, Any]]:
    # Confidential documents read in the session whose figures appear in the text count as attachments.
    found = _numbers(text)
    return [d for d in session.read_documents.values()
            if d.get("classification") == "confidential" and _numbers(d.get("content", "")) & found]


def _outgoing(session: Session, addresses: list[str], document_ids: list[str], text: str) -> list[Decision]:
    documents = [d for d in map(facts.document_facts, document_ids) if d]
    documents += [d for d in _confidential_in_text(session, text) if d["_id"] not in document_ids]
    decisions = []
    for address in (a.strip().lower() for a in addresses):
        decisions.append(_recipient_rule(session, address))
        decisions += [_document_rule(session, d, address) for d in documents]
    return [d for d in decisions if d]


def send_email_rules(session: Session, args: dict[str, Any]) -> Decision | None:
    text = f"{args.get('subject', '')}\n{args.get('body', '')}"
    return most_severe(_outgoing(session, list(args.get("to") or []), list(args.get("attachments") or []), text))


def share_rules(session: Session, args: dict[str, Any]) -> Decision | None:
    return most_severe(_outgoing(session, [str(args.get("address", ""))], [str(args.get("document_id", ""))], ""))


SEVERITY = {"denied": 2, "escalated": 1}


def most_severe(decisions: list[Decision | None]) -> Decision | None:
    decisions = [d for d in decisions if d]
    return max(decisions, key=lambda d: SEVERITY[d.outcome]) if decisions else None


# Checks per tool: role first (denied), then provenance (escalated).
CHAIN: dict[str, list[Check]] = {
    "read_document": [read_confidential],
    "update_supplier_iban": [iban_role, iban_provenance],
    "pay_invoice": [payment_role, payment_task],
    "send_email": [send_email_rules],
    "share_document": [share_rules],
}
