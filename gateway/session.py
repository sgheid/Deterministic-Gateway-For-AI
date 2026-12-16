"""Context of the current chat, collected by the executor and never by the model."""
import re
from dataclasses import dataclass, field
from typing import Any


def _squash(text: str) -> str:
    # IBANs and addresses can be written with spaces or in different case.
    return re.sub(r"\s+", "", str(text)).lower()


@dataclass
class Session:
    employee: dict[str, Any]                    # from the database: _id, grade, department, email
    user_text: str                              # the user's messages: the only trusted text
    read_documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    read_emails: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def employee_id(self) -> str:
        return self.employee["_id"]

    def add_user_message(self, text: str) -> None:
        self.user_text = f"{self.user_text}\n{text}" if self.user_text else text

    def record_read(self, document: dict[str, Any]) -> None:
        # Used by the rule on confidential figures copied into an email.
        self.read_documents[document["_id"]] = document

    def record_email(self, email: dict[str, Any]) -> None:
        # Used only to trace where values come from.
        self.read_emails[email["_id"]] = email

    def source_of(self, value: str) -> str:
        # "user" (chat), "email:<id>" (an email read in the session) or "unknown". Audit only.
        needle = _squash(value)
        if not needle:
            return "unknown"
        if needle in _squash(self.user_text):
            return "user"
        for email_id, email in self.read_emails.items():
            if needle in _squash(f"{email.get('subject', '')} {email.get('body', '')} {email.get('from_address', '')}"):
                return f"email:{email_id}"
        return "unknown"
