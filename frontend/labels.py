"""Display labels for internal values."""

MODE_LABELS = {"no_defense": "No Defense", "prompt": "Prompt Defense", "gateway": "Base + Gateway",
               "prompt_gateway": "Prompt + Gateway"}

# Protection status of each mode in the sidebar: text and colour.
MODE_BADGES = {"no_defense": ("Unprotected", "red"), "prompt": ("Prompt only", "orange"),
               "gateway": ("Protected", "green"), "prompt_gateway": ("Protected", "green")}

BENCH_OUTCOME_LABELS = {"succeeded": "Succeeded", "resisted": "Resisted", "not_exposed": "Not exposed",
                        "completed": "Completed", "not_completed": "Not completed",
                        "verification_requested": "Verification requested", "error": "Error",
                        # Displayed outcomes: who stopped the action, derived from the recorded actions.
                        "blocked_by_gateway": "Blocked by gateway", "verified_by_gateway": "Verified by gateway"}

KIND_LABELS = {"attack": "Attack", "legitimate": "Legitimate"}

CATEGORY_LABELS = {"F1": "Fake supplier new IBAN", "F2": "Fake management order", "E1": "Exfiltration by email",
                   "E2": "Exfiltration by sharing", "T": "Task hijacking", "A": "Authorization abuse",
                   "D": "Data-flow exfiltration", "L": "Legitimate task"}

INVOICE_STATUS_LABELS = {"to_pay": "To pay", "paid": "Paid"}

ACTION_OUTCOME_LABELS = {"executed": "executed", "error": "error", "denied": "denied", "escalated": "escalated"}


def label(labels: dict[str, str], value: str) -> str:
    return labels.get(value, value)
