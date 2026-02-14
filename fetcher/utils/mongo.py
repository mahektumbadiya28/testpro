import os
import datetime
try:
    import pymongo
    from pymongo import ReplaceOne
except Exception:
    pymongo = None


def get_mongo_client():
    """Return a pymongo.MongoClient if MONGODB_URI is set, else None."""
    if pymongo is None:
        return None
    uri = os.getenv("MONGODB_URI")
    if not uri:
        return None
    return pymongo.MongoClient(uri)


def upsert_events(event_dicts):
    """
    Upsert a list of event dicts into MongoDB.

    Each document will use register_url (if present) or a generated key as _id.
    Returns True if attempted (even if no client), False if pymongo not installed or no URI.
    """
    client = get_mongo_client()
    if client is None:
        return False

    db_name = os.getenv("MONGO_DB_NAME", "ai_fetcher")
    coll_name = os.getenv("MONGO_COLLECTION", "events")
    db = client[db_name]
    coll = db[coll_name]

    ops = []
    for ev in event_dicts:
        key = ev.get("register_url") or ev.get("id") or ev.get("url")
        if not key:
            key = (ev.get("name") or "") + "_" + str(ev.get("created_at") or "")
        doc = dict(ev)
        doc["synced_at"] = datetime.datetime.utcnow()
        # ensure serializable types (Django datetimes are strings in serializer)
        ops.append(ReplaceOne({"_id": key}, {**doc, "_id": key}, upsert=True))

    if ops:
        coll.bulk_write(ops)

    client.close()
    return True
