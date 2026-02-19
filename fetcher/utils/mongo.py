import os
import datetime
import logging

logger = logging.getLogger(__name__)

try:
    import pymongo
    from pymongo import ReplaceOne
except ImportError:
    pymongo = None
    ReplaceOne = None


def get_mongo_client():
    """Return a pymongo.MongoClient if MONGODB_URI is set, else None."""
    if pymongo is None:
        return None
    uri = os.getenv("MONGODB_URI")
    if not uri:
        return None
    try:
        return pymongo.MongoClient(uri, serverSelectionTimeoutMS=2000)
    except Exception as e:
        logger.error(f"Failed to create MongoClient: {e}")
        return None

# Global client and collection for import usage
client = get_mongo_client()
db_name = os.getenv("MONGO_DB_NAME", "ai_fetcher")
coll_name = os.getenv("MONGO_COLLECTION", "events")

if client:
    db = client[db_name]
    events_collection = db[coll_name]
else:
    # Dummy object or None to prevent ImportError, but logic should handle None
    # However, views.py imports it directly. 
    # To avoid ImportError, we provide a dummy fallback that raises or logs when used,
    # OR better: we make sure consumers check if it's not None, 
    # OR we provide a mock object.
    # Given views.py does: count = events_collection.count_documents({})
    # We should provide a dummy wrapper.
    class DummyCollection:
        def count_documents(self, *args, **kwargs):
            return 0
        def bulk_write(self, *args, **kwargs):
            pass
        
    events_collection = DummyCollection()


def upsert_events(event_dicts):
    """
    Upsert a list of event dicts into MongoDB.
    """
    # Re-fetch client in case it was initialized as None but env vars changed (unlikely in prod, but possible)
    # Actually simpler to just use the global client if we trust auto-reload.
    # But for safety in this function, let's use the helper which is safe.
    local_client = get_mongo_client()
    
    if local_client is None:
        return False

    try:
        local_db = local_client[db_name]
        local_coll = local_db[coll_name]

        ops = []
        for ev in event_dicts:
            key = ev.get("register_url") or ev.get("id") or ev.get("url")
            if not key:
                key = (ev.get("name") or "") + "_" + str(ev.get("created_at") or "")
            doc = dict(ev)
            doc["synced_at"] = datetime.datetime.utcnow()
            ops.append(ReplaceOne({"_id": key}, {**doc, "_id": key}, upsert=True))

        if ops:
            local_coll.bulk_write(ops)
        
        local_client.close()
        return True
    except Exception as e:
        logger.error(f"Error in upsert_events: {e}")
        return False
