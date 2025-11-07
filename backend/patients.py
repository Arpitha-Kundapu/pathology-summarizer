# backend/patients.py
from flask import Blueprint, request, jsonify, make_response
from bson import ObjectId, json_util
from datetime import datetime
from models import patients_collection, reports_collection
from auth import token_required

patients_bp = Blueprint('patients', __name__)

# Route for creating patients
@patients_bp.route('/', methods=['POST', 'OPTIONS'], strict_slashes=False)
@token_required
def create_patient(current_user):
    """Creates a new patient profile linked to the logged-in doctor."""
    # OPTIONS handled by @token_required decorator modification

    # --- POST Logic ---
    if current_user['role'] != 'doctor':
        return jsonify({"error": "Only doctors can create patients"}), 403

    data = request.get_json()
    if not data: return jsonify({"error": "Missing JSON in request"}), 400
    name = data.get('name'); phone = data.get('phone')
    age = data.get('age'); gender = data.get('gender')

    if not name or not phone:
        return jsonify({"error": "Patient name and phone number are required"}), 400

    try:
        existing = patients_collection.find_one({"doctor_user_id": str(current_user['_id']), "phone": phone})
        if existing: return jsonify({"error": "A patient with this phone number already exists for you"}), 409
    except Exception as e:
        print(f"Error checking existing patient: {e}"); return jsonify({"error": "DB error"}), 500

    patient_doc = {"name": name, "phone": phone, "doctor_user_id": str(current_user['_id']),
                   "created_at": datetime.utcnow(), **({"age": age} if age else {}),
                   **({"gender": gender} if gender else {}),}

    try:
        result = patients_collection.insert_one(patient_doc)
        new_patient = patients_collection.find_one({"_id": result.inserted_id})
        print(f"Created Patient: {new_patient}")
        response = make_response(json_util.dumps(new_patient))
        response.mimetype = 'application/json'; return response, 201
    except Exception as e:
        print(f"Error creating patient: {e}"); return jsonify({"error": "Failed to create patient profile"}), 500


# Route for searching patients
@patients_bp.route('/search', methods=['POST', 'OPTIONS'], strict_slashes=False)
@token_required
def search_patients(current_user):
    """Searches for patients linked to the logged-in doctor by name or phone."""
    # OPTIONS handled by @token_required decorator modification

    # --- POST Logic ---
    if current_user['role'] != 'doctor':
        return jsonify({"error": "Only doctors can search patients"}), 403

    data = request.get_json()
    if not data: return jsonify({"error": "Missing JSON in request"}), 400
    search_term = data.get('search_term', '').strip()

    if not search_term: return make_response(json_util.dumps([]))

    query = {"doctor_user_id": str(current_user['_id']),
             "$or": [{"name": {'$regex': search_term, '$options': 'i'}},
                     {"phone": {'$regex': search_term, '$options': 'i'}}]}

    try:
        patients_cursor = patients_collection.find(query).sort("name", 1)
        patients_list = list(patients_cursor)

        for patient in patients_list:
            last_report = reports_collection.find_one(
                {"patient_id": str(patient['_id'])}, # Needs reports to store patient._id later
                sort=[("created_at", -1)], projection={"created_at": 1}
            )
            patient["last_report_date"] = last_report.get("created_at") if last_report else None

        response = make_response(json_util.dumps(patients_list))
        response.mimetype = 'application/json'; return response
    except Exception as e:
        print(f"Error searching patients: {e}"); return jsonify({"error": "Failed to search patients"}), 500


# --- NEW ROUTE to get single patient by ID ---
@patients_bp.route('/<patient_id>', methods=['GET', 'OPTIONS'], strict_slashes=False)
@token_required
def get_patient_by_id(current_user, patient_id):
    """Fetches a single patient profile by their MongoDB ObjectId."""

    # OPTIONS handled by @token_required decorator modification
    # No explicit OPTIONS check needed here if decorator handles it

    # --- GET Logic ---
    if current_user['role'] != 'doctor':
        return jsonify({"error": "Unauthorized"}), 403

    if not ObjectId.is_valid(patient_id):
        return jsonify({"error": "Invalid Patient ID format"}), 400

    try:
        # Find the patient by ID and ensure they belong to this doctor
        patient = patients_collection.find_one({
            "_id": ObjectId(patient_id),
            "doctor_user_id": str(current_user['_id']) # Security check!
        })

        if not patient:
            return jsonify({"error": "Patient not found or access denied"}), 404

        # Optionally add last report date
        last_report = reports_collection.find_one(
            {"patient_id": str(patient['_id'])},
            sort=[("created_at", -1)],
            projection={"created_at": 1}
        )
        patient["last_report_date"] = last_report.get("created_at") if last_report else None

        response = make_response(json_util.dumps(patient))
        response.mimetype = 'application/json'
        return response

    except Exception as e:
        print(f"Error fetching patient by ID ({patient_id}): {e}")
        return jsonify({"error": "Failed to fetch patient details"}), 500
# --- END NEW ROUTE ---