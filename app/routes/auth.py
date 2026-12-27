import re
from flask import Blueprint, request, jsonify
from app.extensions import db, limiter
from app.models.user import User
from flask_jwt_extended import create_access_token

auth_bp = Blueprint("auth", __name__)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


@auth_bp.route("/register", methods=["POST"])
@limiter.limit("10 per hour")
def register():
    """
    Register a new user
    ---
    tags:
      - Auth
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
          required:
            - name
            - email
            - password
          properties:
            name:
              type: string
              example: Marian
            email:
              type: string
              example: marian@test.com
            password:
              type: string
              description: At least 8 characters
              example: pass1234
    responses:
      201:
        description: Account created, returns user and access token
      400:
        description: Missing or invalid fields
      409:
        description: Email already registered
      429:
        description: Too many sign-ups from this address
    """
    data = request.get_json(silent=True) or {}

    name = str(data.get("name") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")

    if not name or not email or not password:
        return jsonify({"error": "name, email, and password are required"}), 400

    if len(name) > 120:
        return jsonify({"error": "Name is too long"}), 400

    if not EMAIL_PATTERN.match(email) or len(email) > 120:
        return jsonify({"error": "Please enter a valid email address"}), 400

    if len(password) < MIN_PASSWORD_LENGTH:
        return jsonify({"error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters"}), 400

    if len(password) > MAX_PASSWORD_LENGTH:
        return jsonify({"error": "Password is too long"}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with this email already exists"}), 409

    user = User(name=name, email=email)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    access_token = create_access_token(identity=str(user.id))

    return jsonify({
        "user": user.to_dict(),
        "access_token": access_token,
    }), 201


@auth_bp.route("/login", methods=["POST"])
@limiter.limit("10 per minute")
def login():
    """
    Log in an existing user
    ---
    tags:
      - Auth
    parameters:
      - name: body
        in: body
        required: true
        schema:
          type: object
          required:
            - email
            - password
          properties:
            email:
              type: string
              example: marian@test.com
            password:
              type: string
              example: pass1234
    responses:
      200:
        description: Login successful, returns user and access token
      401:
        description: Invalid email or password
      429:
        description: Too many login attempts
    """
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")

    user = User.query.filter_by(email=email).first()

    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid email or password"}), 401

    access_token = create_access_token(identity=str(user.id))

    return jsonify({
        "user": user.to_dict(),
        "access_token": access_token,
    })