# backend/models.py
from pymongo import MongoClient, errors
from config import Config
import datetime # Import datetime

try:
    client = MongoClient(Config.MONGO_URI)
    # The ismaster command is cheap and does not require auth.
    client.admin.command('ping')
    print("✓ Successfully connected to MongoDB!")
except errors.ConnectionFailure as e:
    print(f"✗ Could not connect to MongoDB: {e}")
    raise

db = client.pathology_summarizer
users_collection = db.users
reports_collection = db.reports
patients_collection = db.patients # <-- NEW COLLECTION

# Create indexes
try:
    users_collection.create_index("email", unique=True)
    reports_collection.create_index("user_id")
    # Index for linking reports to patients (NEW)
    reports_collection.create_index("patient_id")
    reports_collection.create_index("created_at")
    # Text index for searching reports (No change)
    reports_collection.create_index([("patient_info.name", "text"), ("test_type", "text")])
    # Index for linking patients to doctors (NEW)
    patients_collection.create_index("doctor_user_id")
    # Index for searching patients (NEW)
    patients_collection.create_index([("name", "text"), ("phone", "text")])
    print("✓ Database indexes created/updated")
except Exception as e:
    # This might happen harmlessly if indexes already exist
    print(f"Database Index Note: {e}")