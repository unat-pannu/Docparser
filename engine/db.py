"""MongoDB connection, indexes and first-run user seeding."""
import datetime as dt
import os

from pymongo import ASCENDING, MongoClient
from werkzeug.security import generate_password_hash

_client = None


def utcnow() -> dt.datetime:
    """Naive UTC time (what pymongo returns on read), whole seconds."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)


def get_db():
    global _client
    uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
    if _client is None:
        if uri.startswith("mongomock"):  # in-memory fake, for tests only
            import mongomock
            _client = mongomock.MongoClient()
        else:
            _client = MongoClient(uri, serverSelectionTimeoutMS=3000)
    return _client[os.environ.get("MONGO_DB", "docparser")]


def db_ok(db) -> bool:
    try:
        db.client.admin.command("ping")
        return True
    except Exception:
        return False


def ensure_setup(db):
    db.users.create_index("username", unique=True)
    db.rows.create_index([("table_id", ASCENDING), ("status", ASCENDING)])
    db.rows.create_index("file_id")
    db.files.create_index([("created_at", -1)])
    if db.users.count_documents({}) == 0:
        for name, pw, role in (
            (os.environ.get("ADMIN_USER", "admin"), os.environ.get("ADMIN_PASSWORD", "admin123"), "admin"),
            ("viewer", os.environ.get("VIEWER_PASSWORD", "viewer123"), "viewer"),
        ):
            add_user(db, name, pw, role)
        print("Seeded default users 'admin' and 'viewer'. Change these passwords before real use.")


def add_user(db, username, password, role):
    if role not in ("admin", "viewer"):
        raise ValueError("role must be 'admin' (full access) or 'viewer' (read-only)")
    db.users.update_one({"username": username},
                        {"$set": {"password": generate_password_hash(password), "role": role}}, upsert=True)
