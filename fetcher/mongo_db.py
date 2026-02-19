from pymongo import MongoClient

# MongoDB connection URL
MONGO_URI = "mongodb://127.0.0.1:27017/"

# Database name
DB_NAME = "prodemy_db"   # change if you want

from pymongo import MongoClient
from django.conf import settings

# MongoDB connection
client = MongoClient(settings.MONGO_URI)

db = client[settings.MONGO_DB_NAME]

# ✅ THIS is what your views are trying to import
events_collection = db["events"]
