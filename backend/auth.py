# backend/auth.py
from flask import Blueprint, request, jsonify, make_response # Added make_response
from functools import wraps
import bcrypt
import jwt
from datetime import datetime, timedelta, timezone # Use timezone-aware
from bson import ObjectId
from models import users_collection
from config import Config

auth_bp = Blueprint('auth', __name__)

# --- UPDATED token_required Decorator ---
def token_required(f):
    """Authentication middleware decorator."""
    @wraps(f)
    def decorated(*args, **kwargs):
        # --- Allow OPTIONS requests through ---
        if request.method == 'OPTIONS':
            # Return an empty 200 OK response. Flask-CORS adds headers.
            return make_response() # Directly return OK for preflight
        # --- End OPTIONS check ---

        # --- Existing Token Validation ---
        token = request.headers.get('Authorization')
        if not token:
            print("!!! Token missing")
            return jsonify({"error": "Token is missing"}), 401
        try:
            if token.startswith('Bearer '): token = token[7:]
            data = jwt.decode(token, Config.SECRET_KEY, algorithms=["HS256"])
            current_user = users_collection.find_one({"_id": ObjectId(data['user_id'])})
            if not current_user:
                print(f"!!! User not found for ID: {data['user_id']}")
                return jsonify({"error": "User not found"}), 401
        except jwt.ExpiredSignatureError:
            print("!!! Token expired")
            return jsonify({"error": "Token has expired"}), 401
        except jwt.InvalidTokenError as e:
            print(f"!!! Invalid token: {e}")
            return jsonify({"error": "Invalid token"}), 401
        except Exception as e:
            print(f"!!! Error during token validation: {e}")
            return jsonify({"error": "Token validation error"}), 500

        # Pass the found user object to the original route function
        return f(current_user, *args, **kwargs)
    return decorated
# --- END UPDATED token_required ---


# --- signup and login functions (minor improvements) ---
@auth_bp.route('/signup', methods=['POST'])
def signup():
    """User registration endpoint."""
    data = request.get_json()
    if not data: return jsonify({"error": "Missing JSON in request"}), 400
    name = data.get('name'); email = data.get('email')
    password = data.get('password'); role = data.get('role')
    if not all([name, email, password, role]):
        return jsonify({"error": "All fields (name, email, password, role) are required"}), 400
    if role not in ['doctor', 'patient']:
        return jsonify({"error": "Invalid role. Must be 'doctor' or 'patient'"}), 400
    if users_collection.find_one({"email": email.lower()}):
        return jsonify({"error": "User already exists with this email"}), 409
    try:
        hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    except Exception as e:
         print(f"!!! Error hashing password: {e}"); return jsonify({"error": "Password hashing failed"}), 500
    user_doc = {"name": name, "email": email.lower(), "password": hashed_password,
                "role": role, "created_at": datetime.now(timezone.utc)}
    try:
        result = users_collection.insert_one(user_doc)
        return jsonify({"message": "User registered successfully", "user_id": str(result.inserted_id)}), 201
    except Exception as e:
         print(f"!!! Error inserting user into DB: {e}"); return jsonify({"error": "Database error during registration"}), 500

@auth_bp.route('/login', methods=['POST'])
def login():
    """User login endpoint."""
    data = request.get_json()
    if not data: return jsonify({"error": "Missing JSON in request"}), 400
    email = data.get('email'); password = data.get('password')
    if not email or not password: return jsonify({"error": "Email and password are required"}), 400
    user = users_collection.find_one({"email": email.lower()})
    if not user or not bcrypt.checkpw(password.encode('utf-8'), user['password']):
        return jsonify({"error": "Invalid credentials"}), 401
    try:
        payload = {
            'user_id': str(user['_id']), 'role': user['role'], 'name': user['name'],
            'exp': datetime.now(timezone.utc) + timedelta(hours=24) # 24 hr expiry
        }
        token = jwt.encode(payload, Config.SECRET_KEY, algorithm="HS256")
        return jsonify({
            "token": token,
            "user": {"user_id": str(user['_id']), "role": user['role'], "name": user['name']}
        }), 200
    except Exception as e:
        print(f"!!! Error encoding JWT: {e}"); return jsonify({"error": "Failed to generate login token"}), 500