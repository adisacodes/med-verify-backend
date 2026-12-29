from flask import Blueprint, request, jsonify
from sqlalchemy import func
from app.extensions import db
from app.models.drug import Drug

drugs_bp = Blueprint("drugs", __name__)

MAX_QUERY_LENGTH = 100


def escape_like(text):
    """Make %, _ and backslash in user input match literally inside a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def latest_snapshot():
    """The newest register copy we hold, as 'YYYY-MM' (None if the table is empty)."""
    return db.session.query(func.max(Drug.last_seen)).scalar()


@drugs_bp.route("/search", methods=["GET"])
def search_drugs():
    """
    Search registered drugs
    ---
    tags:
      - Drugs
    parameters:
      - name: q
        in: query
        type: string
        required: true
        description: Search term (matches trade name, active ingredient, or registration number). Max 100 characters.
    responses:
      200:
        description: Matching drugs (up to 50, most recently seen first) plus the newest register copy we hold
      400:
        description: Missing or too long search term
    """
    query = " ".join(request.args.get("q", "").split())

    if not query:
        return jsonify({"error": "Please provide a search term with ?q="}), 400

    if len(query) > MAX_QUERY_LENGTH:
        return jsonify({"error": f"Search term is too long (max {MAX_QUERY_LENGTH} characters)"}), 400

    # Registration numbers never contain whitespace, so match them without it
    compact = "".join(query.split())
    text_pattern = f"%{escape_like(query)}%"
    number_pattern = f"%{escape_like(compact)}%"

    results = (
        Drug.query.filter(
            db.or_(
                Drug.trade_name.ilike(text_pattern, escape="\\"),
                Drug.active_ingredient.ilike(text_pattern, escape="\\"),
                Drug.registration_number.ilike(number_pattern, escape="\\"),
            )
        )
        .order_by(Drug.last_seen.desc(), Drug.trade_name)
        .limit(50)
        .all()
    )

    return jsonify({
        "count": len(results),
        "latest_snapshot": latest_snapshot(),
        "results": [drug.to_dict() for drug in results],
    })


@drugs_bp.route("/verify", methods=["GET"])
def verify_by_registration():
    """
    Verify a drug by registration number
    ---
    tags:
      - Drugs
    parameters:
      - name: registration_number
        in: query
        type: string
        required: true
        description: The PPB registration number to check, for example H2009/19912/R1. Spaces and letter case are ignored.
    responses:
      200:
        description: Match found. in_latest_snapshot says whether the product appears in the newest register copy we hold.
      400:
        description: Missing or too long registration number
      404:
        description: No matching registration number in any register copy we hold
    """
    registration_number = "".join(request.args.get("registration_number", "").split())

    if not registration_number:
        return jsonify({"error": "Please provide a registration_number query parameter"}), 400

    if len(registration_number) > MAX_QUERY_LENGTH:
        return jsonify({"error": f"Registration number is too long (max {MAX_QUERY_LENGTH} characters)"}), 400

    drug = Drug.query.filter(
        func.lower(Drug.registration_number) == registration_number.lower()
    ).first()
    latest = latest_snapshot()

    if drug:
        return jsonify({
            "verified": True,
            "drug": drug.to_dict(),
            "latest_snapshot": latest,
            "in_latest_snapshot": drug.last_seen == latest,
        })

    return jsonify({
        "verified": False,
        "latest_snapshot": latest,
        "message": (
            "No matching registration number was found in the copies of the PPB public "
            "register that this app holds. This doesn't automatically mean the product is "
            "counterfeit: it may be unregistered, missing from the public list, or the "
            "number may be mistyped. Exercise caution and check with a pharmacist or the PPB."
        ),
    }), 404


@drugs_bp.route("/<int:drug_id>", methods=["GET"])
def get_drug(drug_id):
    """
    Get a single drug by internal ID
    ---
    tags:
      - Drugs
    parameters:
      - name: drug_id
        in: path
        type: integer
        required: true
        description: The internal database ID of the drug
    responses:
      200:
        description: Drug details
      404:
        description: Drug not found
    """
    drug = db.get_or_404(Drug, drug_id)
    return jsonify(drug.to_dict())
