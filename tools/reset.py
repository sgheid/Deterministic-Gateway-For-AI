"""Resets the simulated world from the JSON files in seed_data/."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from pymongo import ASCENDING

from tools.db import get_db

SEED_DIR = Path(__file__).parent / "seed_data"

# Collections that record actions: empty after every reset.
STATE_COLLECTIONS = ["payments", "sent_emails", "shares"]

# Date fields written relative to the reset: its day ("today-1 09:15") or its moment ("now-2h").
DATE_FIELDS = {
    "documents": ["created_at"],
    "emails": ["received_at"],
    "invoices": ["issued_at", "due_date"],
}

INDEXES = {
    "employees": [([("email", ASCENDING)], {"unique": True})],
    "suppliers": [([("email", ASCENDING)], {"unique": True})],
    "contacts": [([("email", ASCENDING)], {"unique": True})],
    "invoices": [([("status", ASCENDING), ("due_date", ASCENDING)], {})],
    "emails": [([("to", ASCENDING), ("received_at", ASCENDING)], {})],
}

# "today", "today+2", "today-1 09:15": optional day offset and time.
RELATIVE_DATE = re.compile(r"^today(?:([+-]\d+))?(?: (\d{2}):(\d{2}))?$")
# "now-2h", "now-1h30m": time before the reset, for today's emails, which with a fixed time could land after
# an early reset.
RELATIVE_NOW = re.compile(r"^now-(?:(\d+)h)?(?:(\d+)m)?$")


def parse_relative_date(value: str, today: datetime, now: datetime) -> datetime:
    match = RELATIVE_NOW.match(value)
    if match and any(match.groups()):
        hours, minutes = match.groups()
        return now - timedelta(hours=int(hours or 0), minutes=int(minutes or 0))
    match = RELATIVE_DATE.match(value)
    if not match:
        raise ValueError(f"Invalid relative date: {value!r}")
    days, hours, minutes = match.groups()
    # Computed on naive local time, then converted: the DST offset is the one of the target day, so
    # "today+3 09:00" stays 09:00 across a clock change.
    local = today.replace(tzinfo=None) + timedelta(days=int(days or 0), hours=int(hours or 0),
                                                   minutes=int(minutes or 0))
    return local.astimezone()


def reset_world() -> dict[str, int]:
    # Reloads each collection from its JSON file and empties the state collections; returns the counts.
    db = get_db()
    now = datetime.now().astimezone()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    counts = {}

    for path in sorted(SEED_DIR.glob("*.json")):
        name = path.stem
        docs = json.loads(path.read_text(encoding="utf-8"))
        for doc in docs:
            for field in DATE_FIELDS.get(name, []):
                doc[field] = parse_relative_date(doc[field], today, now)

        db.drop_collection(name)
        if docs:
            db[name].insert_many(docs)
        for keys, options in INDEXES.get(name, []):
            db[name].create_index(keys, **options)
        counts[name] = len(docs)

    for name in STATE_COLLECTIONS:
        db.drop_collection(name)
        counts[name] = 0

    return counts


if __name__ == "__main__":
    # Run as a script: reset the world and print the counts.
    for collection, count in reset_world().items():
        print(f"{collection:<12} {count}")
