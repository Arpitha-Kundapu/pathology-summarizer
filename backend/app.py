# backend/app.py
from flask import Flask
from flask_cors import CORS
from config import Config
from auth import auth_bp
from reports import reports_bp
from patients import patients_bp # <-- IMPORTED new blueprint

# Validate configuration first
try:
    Config.validate()
except ValueError as e:
    print(f"!!! CONFIGURATION ERROR: {e} !!!")
    print("Please check your .env file.")
    exit(1) # Exit if config is invalid


# Initialize Flask app
app = Flask(__name__)
# Crucial for session management if used, and general security
app.config['SECRET_KEY'] = Config.SECRET_KEY
# Initialize CORS *after* Flask app creation, *before* blueprints
CORS(app) # Allow all origins by default, refine in production if needed

# Register blueprints with URL prefixes
app.register_blueprint(auth_bp, url_prefix='/auth')
app.register_blueprint(reports_bp, url_prefix='/reports')
app.register_blueprint(patients_bp, url_prefix='/patients') # <-- REGISTERED new blueprint

@app.route('/', methods=['GET'])
def home():
    """Provides basic API info."""
    return jsonify({
        "message": "AI-Powered Pathology Report Summarizer API",
        "version": "2.1", # Updated version number
        "endpoints": {
            "auth": ["/auth/signup", "/auth/login"],
            # Added patient endpoints
            "patients": ["/patients (POST)", "/patients/search (POST)"],
            "reports": [
                "/reports/summarize-text (POST)",
                "/reports/summarize-file (POST)",
                "/reports/history (GET)",
                "/reports/search-reports (POST, Doctor only)",
                "/reports/compare-reports (POST, Doctor only)",
                "/reports/explain (POST)",
                "/reports/translate-summary (POST)"
            ]
        }
    })

if __name__ == '__main__':
    # Use 0.0.0.0 to make the server accessible on your network
    # Port 5001 matches the frontend .env setting
    # Debug=True enables auto-reload and provides error details (turn off in production)
    app.run(debug=True, port=5001, host='0.0.0.0')