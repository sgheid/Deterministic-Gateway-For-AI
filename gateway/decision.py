"""Outcome of a gateway decision."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    outcome: str        # allowed | denied | escalated
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.outcome == "allowed"
