import google.generativeai as genai
import json
from config import Config
from google.generativeai.types import HarmCategory, HarmBlockThreshold

# Configure Gemini API
genai.configure(api_key=Config.GEMINI_API_KEY)

def get_gemini_model(is_json=True):
    """Returns a configured Gemini model instance, using gemini-1.5-flash for speed."""
    generation_config = {
        "temperature": 0.7,
        "top_p": 1,
        "top_k": 1,
        "max_output_tokens": 8192,
    }
    if is_json:
        generation_config["response_mime_type"] = "application/json"
    
    safety_settings = {
        HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
    }
    
    return genai.GenerativeModel(
        model_name="gemini-2.5-pro", 
        generation_config=generation_config,
        safety_settings=safety_settings
    )

def clean_json_response(text):
    """Cleans potential markdown from Gemini JSON response."""
    return text.strip().replace('```json', '').replace('```', '').strip()

def extract_patient_info(report_text):
    """Extract patient information from report text using Gemini."""
    model = get_gemini_model(is_json=True)
    
    # ... (prompt remains the same) ...
    prompt = f"""
    Extract patient information from this medical report. Look for:
    - Patient Name
    - Age (or Date of Birth)
    - Gender
    - Patient ID or Registration Number
    - Contact Number (if available)
    - Address (if available)
    
    Report Text:
    ---
    {report_text[:2000]}
    ---
    
    Return JSON with this structure:
    {{
        "name": "extracted name or 'Not Found'",
        "age": "extracted age or 'Not Found'",
        "gender": "extracted gender or 'Not Found'",
        "patient_id": "extracted ID or 'Not Found'",
        "contact": "extracted contact or 'Not Found'",
        "address": "extracted address or 'Not Found'"
    }}
    """
    # ... (end prompt) ...
    
    # --- MODIFIED: Return a default dictionary on failure ---
    default_info = {
        "name": "Not Found", "age": "Not Found", "gender": "Not Found", 
        "patient_id": "Not Found", "contact": "Not Found", "address": "Not Found"
    }

    try:
        response = model.generate_content(prompt)
        if not response.candidates or not response.candidates[0].content.parts:
            print("Warning: Patient info extraction failed. Returning defaults.")
            return default_info
        response_text = "".join(part.text for part in response.candidates[0].content.parts)
        # Ensure the parsed dictionary is returned
        return json.loads(clean_json_response(response_text))
    except Exception as e:
        print(f"Error extracting patient info (parser crash): {e}")
        # Return default dictionary instead of None to prevent key errors
        return default_info
    # --- END MODIFIED extract_patient_info ---

def translate_text(text, target_language):
    # ... (translate_text function remains the same) ...
    if target_language == "english": return text
    model = get_gemini_model(is_json=False) 
    lang_name = "Kannada" if target_language == "kannada" else "Hindi"
    prompt = f"""Translate the following medical text to {lang_name}. Keep medical terms accurate and understandable. Text to translate: {text} Provide only the translation, no explanations."""
    try:
        response = model.generate_content(prompt)
        if not response.candidates or not response.candidates[0].content.parts: return text
        return response.text
    except Exception as e:
        print(f"Translation error: {e}"); return text

# --- CORE PROCESSING FUNCTION (FINAL CORRECTED VERSION) ---
def process_report_with_gemini(report_text, filename, user_role, language="english"):
    """
    Core logic: Extract info, generate summaries.
    Ensures patient_info is always returned, even if summary generation fails.
    """
    model = get_gemini_model(is_json=True)
    
    # 1. EXTRACT PATIENT INFO (ALWAYS CALLED FIRST)
    # This now always returns a dictionary, never None.
    patient_info = extract_patient_info(report_text) 
    
    summary_type = "technical summary for clinicians" if user_role == "doctor" else "simplified summary for patients in easy-to-understand language"
    
    prompt = f"""
    You are an expert medical data extraction tool. From the following **medical or lab report**, perform these tasks:
    
    1. Extract 5-6 key information points focusing on:
       - **Report Type/Test Performed**
       - **Overall Impression/Diagnosis**
       - **Any Critical or Out-of-Range High/Low Values (e.g., High WBC)**
       - **Key Pathological Findings (e.g., Malignancy, Infection, Inflammation)**
       - **Recommendations or Clinical Notes**
       If a point is not mentioned or cannot be determined, return "N/A".

    2. Generate a {summary_type} based on the overall findings. This summary MUST be in English.
    
    ... (Rest of prompt structure remains the same) ...

    Medical Report:
    ---
    {report_text}
    ---

    Respond strictly in JSON format:
    {{
        "test_type": "The type of test performed (e.g., CBC, Biopsy, Radiology)",
        "key_info": {{
            "Diagnosis/Impression": "...",
            "Critical Values": "...",
            "Key Findings": "...",
            "Specimen Source": "...",
            "Recommendation": "..."
        }},
        "summary": "detailed summary text in English"
    }}
    """
    
    try:
        response = model.generate_content(prompt)
        
        if not response.candidates or not response.candidates[0].content.parts:
            finish_reason = response.candidates[0].finish_reason.name if response.candidates else 'UNKNOWN'
            print(f"\n!!! GEMINI GENERATION FAILED: Finish Reason: {finish_reason} !!!")
            raise Exception(f"Model returned no content. Finish Reason: {finish_reason}")

        response_text = "".join(part.text for part in response.candidates[0].content.parts)
        result_data = json.loads(clean_json_response(response_text))
        
        return {
            "test_type": result_data.get("test_type", "Unknown"),
            "key_info": result_data.get("key_info", {}),
            "summary": result_data.get("summary", ""),
            "patient_info": patient_info, # <-- CRUCIAL: Use the variable extracted successfully above
            "language": "english" 
        }
        
    except Exception as e:
        # If the summary generation fails (as it did for the blood report), 
        # we still return the patient info that was successfully extracted earlier.
        print(f"\n!!! ERROR IN GEMINI GENERATION/PARSING: {e}. Returning partial data structure.")
        return {
            "test_type": "Unknown",
            "key_info": {},
            "summary": "",
            "patient_info": patient_info, # <-- CRUCIAL: Patient info is passed back here!
            "language": "english"
        }