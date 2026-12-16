import os
import json
import tempfile
import threading
import bcrypt
from typing import Optional, Any, Dict, List
from bson import ObjectId
from pymongo import MongoClient
from pymongo.errors import PyMongoError, ConnectionFailure, ServerSelectionTimeoutError
from app.utils.logger import logger
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_DB_PATH = os.path.join(BASE_DIR, "uploads", "local_database.json")


class InsertOneResult:
    def __init__(self, inserted_id: ObjectId):
        self.inserted_id = inserted_id


class UpdateResult:
    def __init__(self, modified_count: int):
        self.modified_count = modified_count


class LocalFallbackCollection:
    """In-memory + file-persisted collection mirroring PyMongo collection interface."""
    def __init__(self, name: str, database: "LocalFallbackDatabase"):
        self.name = name
        self.database = database

    def _matches(self, doc: dict, filter_dict: Optional[dict]) -> bool:
        if not filter_dict:
            return True
        for k, v in filter_dict.items():
            doc_val = doc.get(k)
            if k == "_id":
                if str(doc_val) != str(v):
                    return False
            elif doc_val != v:
                return False
        return True

    def find_one(self, filter_dict: Optional[dict] = None, sort: Optional[list] = None) -> Optional[dict]:
        with self.database._lock:
            self.database._load()
            docs = list(self.database._data.get(self.name, []))
        if sort:
            for key, direction in sort:
                reverse = (direction == -1)
                docs = sorted(docs, key=lambda d: str(d.get(key, "")), reverse=reverse)
        for doc in docs:
            if self._matches(doc, filter_dict):
                res = dict(doc)
                if "_id" in res and not isinstance(res["_id"], ObjectId):
                    try:
                        res["_id"] = ObjectId(str(res["_id"]))
                    except Exception:
                        pass
                return res
        return None

    def find(self, filter_dict: Optional[dict] = None, sort: Optional[list] = None) -> List[dict]:
        with self.database._lock:
            self.database._load()
            docs = list(self.database._data.get(self.name, []))
        if sort:
            for key, direction in sort:
                reverse = (direction == -1)
                docs = sorted(docs, key=lambda d: str(d.get(key, "")), reverse=reverse)
        results = []
        for doc in docs:
            if self._matches(doc, filter_dict):
                res = dict(doc)
                if "_id" in res and not isinstance(res["_id"], ObjectId):
                    try:
                        res["_id"] = ObjectId(str(res["_id"]))
                    except Exception:
                        pass
                results.append(res)
        return results

    def insert_one(self, doc: dict) -> InsertOneResult:
        d = dict(doc)
        if "_id" not in d:
            d["_id"] = ObjectId()
        elif not isinstance(d["_id"], ObjectId):
            try:
                d["_id"] = ObjectId(str(d["_id"]))
            except Exception:
                pass
        oid = d["_id"]
        with self.database._lock:
            docs = self.database._data.setdefault(self.name, [])
            docs.append(d)
            self.database._save()
        return InsertOneResult(oid)

    def update_one(self, filter_dict: dict, update_dict: dict, upsert: bool = False) -> UpdateResult:
        modified = 0
        with self.database._lock:
            docs = self.database._data.get(self.name, [])
            for doc in docs:
                if self._matches(doc, filter_dict):
                    if "$set" in update_dict:
                        doc.update(update_dict["$set"])
                    else:
                        doc.update(update_dict)
                    modified += 1
                    break
            if modified > 0:
                self.database._save()
        return UpdateResult(modified)


class LocalFallbackDatabase:
    """
    Persistent zero-config JSON database providing zero-setup operation
    when MongoDB Atlas is offline, unconfigured, or SSL-restricted.
    """
    def __init__(self, filepath: str = LOCAL_DB_PATH):
        self.filepath = filepath
        self._lock = threading.Lock()
        self._data: Dict[str, list] = {"users": [], "sessions": []}
        self._load()
        self._seed_default_users()

    def _load(self):
        target_paths = [
            self.filepath,
            os.path.join(tempfile.gettempdir(), "genai_mock_interview_local_db.json"),
        ]
        for p in target_paths:
            if os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        raw = json.load(f)
                        for col in ["users", "sessions"]:
                            self._data[col] = raw.get(col, [])
                    break
                except Exception as e:
                    logger.warning(f"Could not load local database from {p}: {e}")

    def _save(self):
        def default_serializer(obj):
            if isinstance(obj, ObjectId):
                return str(obj)
            return str(obj)
        serialized = json.dumps(self._data, default=default_serializer, indent=2)
        target_paths = [
            self.filepath,
            os.path.join(tempfile.gettempdir(), "genai_mock_interview_local_db.json"),
        ]
        saved = False
        for p in target_paths:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(serialized)
                saved = True
                break
            except Exception as e:
                continue
        if not saved:
            logger.warning("Could not persist local database to disk.")

    def _seed_default_users(self):
        """Seed instant demo users so the candidate can log in immediately."""
        default_pwd = "password123".encode("utf-8")
        hashed = bcrypt.hashpw(default_pwd, bcrypt.gensalt()).decode("utf-8")
        default_emails = ["dummy@gmail.com", "test@gmail.com", "demo@gmail.com"]
        users = self._data.setdefault("users", [])
        existing = {u.get("email") for u in users}
        seeded = False
        for email in default_emails:
            if email not in existing:
                users.append({
                    "_id": str(ObjectId()),
                    "email": email,
                    "password": hashed,
                })
                seeded = True
        if seeded:
            self._save()

    def __getattr__(self, name: str) -> LocalFallbackCollection:
        return LocalFallbackCollection(name, self)

    def __getitem__(self, name: str) -> LocalFallbackCollection:
        return LocalFallbackCollection(name, self)


_active_db = None
_db_lock = threading.Lock()


def get_db():
    """
    Lazily initialize and return the active database.
    Attempts MongoDB connection first; if SSL handshake fails or MongoDB is unreachable,
    seamlessly engages LocalFallbackDatabase.
    """
    global _active_db
    if _active_db is not None:
        return _active_db

    with _db_lock:
        if _active_db is not None:
            return _active_db

        mongo_uri = os.getenv("MONGODB_URI")
        if mongo_uri:
            try:
                import certifi
                client = MongoClient(
                    mongo_uri,
                    serverSelectionTimeoutMS=2000,
                    connectTimeoutMS=2000,
                    tlsCAFile=certifi.where(),
                    maxPoolSize=20,
                )
                # Quick health check ping to verify TLS and IP whitelist
                client.admin.command("ping")
                _active_db = client.get_database("interview_ai")
                logger.info("Connected successfully to MongoDB Atlas")
                return _active_db
            except Exception as e:
                logger.warning(
                    f"MongoDB Atlas connection unviable ({e}). "
                    f"Engaging zero-configuration persistent local database fallback at '{LOCAL_DB_PATH}'."
                )

        _active_db = LocalFallbackDatabase(LOCAL_DB_PATH)
        return _active_db


class DatabaseProxy:
    """
    Proxy that defers database connection and automatically switches to LocalFallbackDatabase
    if MongoDB Atlas encounters runtime SSL or network exceptions.
    """
    def _execute_with_fallback(self, collection_name: str, method_name: str, *args, **kwargs):
        current_db = get_db()
        try:
            col = getattr(current_db, collection_name)
            func = getattr(col, method_name)
            return func(*args, **kwargs)
        except (PyMongoError, Exception) as e:
            logger.warning(
                f"MongoDB operation failed with error: {e}. Switching automatically to local persistent database."
            )
            global _active_db
            _active_db = LocalFallbackDatabase(LOCAL_DB_PATH)
            fallback_col = getattr(_active_db, collection_name)
            fallback_func = getattr(fallback_col, method_name)
            return fallback_func(*args, **kwargs)

    def __getattr__(self, name: str):
        proxy_self = self
        class CollectionWrapper:
            def __getattr__(self, method: str):
                def wrapper(*args, **kwargs):
                    return proxy_self._execute_with_fallback(name, method, *args, **kwargs)
                return wrapper
        return CollectionWrapper()

    def __getitem__(self, name: str):
        return getattr(self, name)


db = DatabaseProxy()
