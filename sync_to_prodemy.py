import os
import requests
from pymongo import MongoClient, UpdateOne
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

MONGO_URI = os.getenv("MONGODB_URI")
API_URL = "http://127.0.0.1:8001/api/events/"
TARGET_DB = "prodemy_db"
TARGET_COLLECTION = "hackathons"

def sync_data():
    print(f"Fetching data from {API_URL}...")
    try:
        response = requests.get(API_URL)
        response.raise_for_status()
        events = response.json()
    except Exception as e:
        print(f"Error fetching data from API: {e}")
        return

    print(f"Successfully fetched {len(events)} events.")
    
    if not MONGO_URI:
        print("Error: MONGODB_URI not found in .env file.")
        return

    try:
        client = MongoClient(MONGO_URI)
        db = client[TARGET_DB]
        collection = db[TARGET_COLLECTION]
        
        operations = []
        for event in events:
            # Prepare the document for prodemy_db
            # Mapping fields to match the requested HTML card structure
            doc = {
                "name": event.get("name"),
                "tagline": event.get("tagline"),
                "description": event.get("description"),
                "deadline": event.get("deadline"),
                "location": event.get("location"),
                "participants": event.get("participants"),
                "prize": event.get("prize"),
                "host": event.get("host"),
                "categories": event.get("categories"),
                "register_url": event.get("register_url"),
                "raw_url": event.get("url"),
                "type": "hackathon",
                "source": "AI Fetcher Sync"
            }
            
            # Use register_url or name as unique identifier for upsert
            filter_query = {"name": doc["name"]}
            if doc.get("register_url"):
                filter_query = {"register_url": doc["register_url"]}
            
            operations.append(
                UpdateOne(filter_query, {"$set": doc}, upsert=True)
            )

        if operations:
            result = collection.bulk_write(operations)
            print(f"Sync Complete!")
            print(f"- Matched: {result.matched_count}")
            print(f"- Upserted: {result.upserted_count}")
            print(f"- Modified: {result.modified_count}")
        else:
            print("No events to sync.")

    except Exception as e:
        print(f"Error syncing to MongoDB: {e}")
    finally:
        client.close()

if __name__ == "__main__":
    sync_data()
