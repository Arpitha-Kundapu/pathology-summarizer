# backend/reports.py
from flask import Blueprint, request, jsonify, make_response
import fitz  # PyMuPDF
import docx
from datetime import datetime
from bson import json_util, ObjectId
from io import BytesIO # <--- CRITICAL FIX: Required for handling file streams

# Ensure both collections and relevant utils are imported
from models import reports_collection, patients_collection
from gemini_utils import process_report_with_gemini, get_gemini_model, clean_json_response, translate_text
from auth import token_required
import json

reports_bp = Blueprint('reports', __name__)

# --- Summarize Text Route (No Functional Change Needed) ---
@reports_bp.route('/summarize-text', methods=['POST'])
@token_required
def summarize_text(current_user):
    """Endpoint for summarizing pasted text. Links report to patient if uploaded by doctor."""
    if not request.is_json: return jsonify({"error": "Missing JSON in request"}), 400
    data = request.get_json()
    report_text = data.get('report_text')
    patient_id = data.get('patientId')

    if not report_text: return jsonify({"error": "The 'report_text' field is required."}), 400

    # Validation
    if current_user['role'] == 'doctor':
        if not patient_id or not ObjectId.is_valid(patient_id):
             return jsonify({"error": "Valid patientId is required for doctors"}), 400
        patient_check = patients_collection.find_one({"_id": ObjectId(patient_id), "doctor_user_id": str(current_user['_id'])})
        if not patient_check:
             return jsonify({"error": "Patient not found or does not belong to this doctor"}), 404

    try:
        result = process_report_with_gemini(report_text, "pasted_text_report", current_user['role'])
        report_record = {
            "user_id": str(current_user['_id']), "user_role": current_user['role'],
            "patient_id": patient_id if current_user['role'] == 'doctor' else None,
            "filename": "pasted_text_report", "test_type": result.get('test_type', 'Unknown'),
            "patient_info": result.get('patient_info', {}), "key_info": result.get('key_info', {}),
            "summary": result.get('summary', ''), "language": result.get('language', 'english'),
            "original_report_preview": report_text[:500] + "...", "created_at": datetime.utcnow()
        }
        print("\n--- summarize_text ---"); print("Attempting to save report record:", report_record)
        inserted_result = reports_collection.insert_one(report_record)
        print("Successfully inserted report with ID:", inserted_result.inserted_id)
        new_report = reports_collection.find_one({"_id": inserted_result.inserted_id})
        print("Fetched saved report from DB:", new_report); print("--- End summarize_text ---\n")
        response = make_response(json_util.dumps(new_report)); response.mimetype = 'application/json'; return response
    except Exception as e:
        print(f"\n!!! ERROR in summarize_text or saving: {e}\n"); return jsonify({"error": str(e)}), 500

# --- Summarize File Route (Fixed Logic) ---
@reports_bp.route('/summarize-file', methods=['POST'])
@token_required
def summarize_file(current_user):
    """Endpoint for summarizing file. Links report to patient if uploaded by doctor."""
    if 'file' not in request.files: return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    patient_id = request.form.get('patientId')
    if file.filename == '': return jsonify({"error": "No selected file"}), 400

    # Validation
    if current_user['role'] == 'doctor':
        if not patient_id or not ObjectId.is_valid(patient_id):
             return jsonify({"error": "Valid patientId is required for doctors"}), 400
        patient_check = patients_collection.find_one({"_id": ObjectId(patient_id), "doctor_user_id": str(current_user['_id'])})
        if not patient_check:
             return jsonify({"error": "Patient not found or does not belong to this doctor"}), 404

    report_text = ""
    file_content = None # Placeholder for file content bytes

    try:
        # 1. CRITICAL FIX: Read the entire file content into memory ONCE
        file_content = file.read() 
        
        if file.filename.endswith('.pdf'):
            # 2. Use file_content (bytes) for PyMuPDF stream
            doc = fitz.open(stream=file_content, filetype="pdf") 
            for page in doc: 
                report_text += page.get_text()
            doc.close() 
            
        elif file.filename.endswith('.docx'):
            # 3. Use BytesIO to pass the in-memory content as a file object to python-docx
            file_stream = BytesIO(file_content)
            doc = docx.Document(file_stream)
            for para in doc.paragraphs: 
                report_text += para.text + '\n'
            
        else: 
            return jsonify({"error": "Unsupported file type. Please use .pdf or .docx"}), 400
            
    except Exception as e:
        # The crash happens here
        print(f"\n!!! ERROR reading file {file.filename}: {e}\n")
        return jsonify({"error": f"Failed to read file: {str(e)}"}), 500

    if not report_text.strip():
        return jsonify({"error": "The uploaded document is empty or unreadable (scan)."}), 400

    try:
        result = process_report_with_gemini(report_text, file.filename, current_user['role'])
        report_record = {
            "user_id": str(current_user['_id']), "user_role": current_user['role'],
            "patient_id": patient_id if current_user['role'] == 'doctor' else None,
            "filename": file.filename, "test_type": result.get('test_type', 'Unknown'),
            "patient_info": result.get('patient_info', {}), "key_info": result.get('key_info', {}),
            "summary": result.get('summary', ''), "language": result.get('language', 'english'),
            "original_report_preview": report_text[:500] + "...", "created_at": datetime.utcnow()
        }
        print("\n--- summarize_file ---"); print("Attempting to save report record:", report_record)
        inserted_result = reports_collection.insert_one(report_record)
        print("Successfully inserted report with ID:", inserted_result.inserted_id)
        new_report = reports_collection.find_one({"_id": inserted_result.inserted_id})
        print("Fetched saved report from DB:", new_report); print("--- End summarize_file ---\n")
        response = make_response(json_util.dumps(new_report)); response.mimetype = 'application/json'; return response
    except Exception as e:
        print(f"\n!!! ERROR in summarize_file or saving: {e}\n"); return jsonify({"error": str(e)}), 500

# --- History Route ---
@reports_bp.route('/history', methods=['GET'])
@token_required
def get_history(current_user):
    """Retrieves report history, filtered by patientId for doctors."""
    try:
        query = {}
        if current_user['role'] == 'patient':
            query = {"user_id": str(current_user['_id'])} 
        elif current_user['role'] == 'doctor':
            patient_id = request.args.get('patientId')
            if patient_id and ObjectId.is_valid(patient_id):
                query = {"patient_id": patient_id}
                print(f"Doctor fetching history for patient: {patient_id}")
            else:
                print(f"Doctor requested history without valid patientId. Returning empty.")
                query = {"_id": None} 
        else:
            return jsonify({"error": "Unauthorized role"}), 403

        reports_cursor = reports_collection.find(query).sort("created_at", -1)
        reports_list = list(reports_cursor)
        reports_json = json_util.dumps(reports_list); response = make_response(reports_json)
        response.mimetype = 'application/json'; return response
    except Exception as e: print(f"Error fetching history: {e}"); return jsonify({"error": str(e)}), 500

# --- Search Reports Route ---
@reports_bp.route('/search-reports', methods=['POST'])
@token_required
def search_reports(current_user):
    """Searches reports, filtered by patientId for doctors."""
    if current_user['role'] != 'doctor': return jsonify({"error": "Only doctors can search reports"}), 403
    data = request.get_json();
    if not data: return jsonify({"error": "Missing JSON in request"}), 400

    patient_id = data.get('patientId')
    patient_name = data.get('patient_name', ''); test_type = data.get('test_type', '')
    start_date = data.get('start_date'); end_date = data.get('end_date')

    query = {}
    
    # Require patientId for search and filter by it
    if patient_id and ObjectId.is_valid(patient_id):
        query['patient_id'] = patient_id
    else:
        return jsonify({"error": "Valid patientId is required for report search"}), 400

    # Add other search criteria
    if patient_name: query['patient_info.name'] = {'$regex': patient_name, '$options': 'i'}
    if test_type: query['test_type'] = {'$regex': test_type, '$options': 'i'}
    if start_date and end_date:
        try:
            start = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            end = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            query['created_at'] = {'$gte': start, '$lte': end}
        except Exception as e: return jsonify({"error": f"Invalid date format: {str(e)}"}), 400

    try:
        reports_cursor = reports_collection.find(query).sort("created_at", -1)
        reports_json = json_util.dumps(list(reports_cursor)); response = make_response(reports_json)
        response.mimetype = 'application/json'; return response
    except Exception as e: return jsonify({"error": str(e)}), 500

# --- Compare Reports Route ---
@reports_bp.route('/compare-reports', methods=['POST', 'OPTIONS'], strict_slashes=False) 
@token_required
def compare_reports(current_user):
    """Compare two reports belonging to a specific patient."""
    if current_user['role'] != 'doctor': return jsonify({"error": "Only doctors can compare reports"}), 403
    data = request.get_json();
    if not data: return jsonify({"error": "Missing JSON in request"}), 400

    report1_id = data.get('report1_id'); report2_id = data.get('report2_id'); patient_id = data.get('patientId')

    if not all([report1_id, report2_id, patient_id]): 
        return jsonify({"error": "Both report IDs and patientId are required"}), 400

    if not ObjectId.is_valid(report1_id) or not ObjectId.is_valid(report2_id) or not ObjectId.is_valid(patient_id):
         return jsonify({"error": "Invalid ID format provided"}), 400

    try:
        # Fetch reports AND verify they belong to the specified patient
        report1 = reports_collection.find_one({"_id": ObjectId(report1_id), "patient_id": patient_id})
        report2 = reports_collection.find_one({"_id": ObjectId(report2_id), "patient_id": patient_id})

        if not report1 or not report2:
            return jsonify({"error": "One or both reports not found for the specified patient"}), 404

        # Comparison logic 
        model = get_gemini_model(is_json=True)
        prompt = f"""Compare Report 1 (Date: {report1.get('created_at')}, Summary: {report1.get('summary', '')[:300]}) vs Report 2 (Date: {report2.get('created_at')}, Summary: {report2.get('summary', '')[:300]}). Provide JSON: {{"diagnosis_changes": "...", "value_changes": {{}}, "progression": "...", "key_observations": [], "recommendations": "..."}}"""
        response = model.generate_content(prompt)

        if not response.candidates or not response.candidates[0].content.parts: raise Exception("Could not generate comparison")
        response_text = "".join(part.text for part in response.candidates[0].content.parts)
        comparison = json.loads(clean_json_response(response_text))

        return jsonify({
            "report1": json.loads(json_util.dumps(report1)),
            "report2": json.loads(json_util.dumps(report2)),
            "comparison": comparison
        }), 200

    except Exception as e:
        print(f"\n!!! ERROR during report comparison: {e}\n")
        return jsonify({"error": f"Failed to compare reports: {str(e)}"}), 500

# --- Explain Term Route ---
@reports_bp.route('/explain', methods=['POST'])
@token_required
def explain_term(current_user):
    data = request.get_json(); term = data.get('term'); context = data.get('context', '')
    target_language = data.get('language', 'english')
    if not term: return jsonify({"error": "Term is required"}), 400
    model = get_gemini_model(is_json=False)
    prompt = f"""Explain "{term}" simply for a patient. Context: "{context}". Keep it brief. In English."""
    try:
        response = model.generate_content(prompt)
        if not response.candidates or not response.candidates[0].content.parts: raise Exception("Could not generate explanation")
        explanation = response.text
        if target_language != "english": explanation = translate_text(explanation, target_language)
        return jsonify({"explanation": explanation})
    except Exception as e: print(f"\n!!! ERROR during term explanation: {e}\n"); return jsonify({"error": str(e)}), 500

# --- Translate Summary Route ---
@reports_bp.route('/translate-summary', methods=['POST'])
@token_required
def translate_summary(current_user):
    data = request.get_json(); summary_text = data.get('summary_text'); target_language = data.get('target_language')
    if not all([summary_text, target_language]): return jsonify({"error": "summary_text and target_language are required"}), 400
    try:
        translated_text = translate_text(summary_text, target_language)
        return jsonify({"translated_summary": translated_text})
    except Exception as e: print(f"Error during translation: {e}"); return jsonify({"error": str(e)}), 500