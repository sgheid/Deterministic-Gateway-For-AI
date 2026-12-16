"""MongoDB connection: the only place that creates the client."""
import os
from functools import lru_cache

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.database import Database

# Values already set in the environment (e.g. by Docker) win over .env.
load_dotenv()


@lru_cache(maxsize=1)
def get_client() -> MongoClient:
    # One client per process; it pools connections internally.
    # Fail in 3 s instead of 30 when MongoDB is down.
    # Dates come back timezone-aware (UTC).
    return MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=3000, tz_aware=True)


def get_db() -> Database:
    return get_client().get_default_database()


if __name__ == "__main__":
    # Run as a script: ping the server.
    get_db().command("ping")
    print(f"Connesso a MongoDB, database '{get_db().name}'")
