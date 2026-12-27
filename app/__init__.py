from flask import Flask, jsonify
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config, PLACEHOLDER_SECRET
from app.extensions import db, migrate, jwt, cors, swagger, limiter


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Refuse to start in production with missing or weak secret keys
    if app.config["APP_ENV"] == "production":
        for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
            value = app.config[key]
            if value == PLACEHOLDER_SECRET or len(value) < 32:
                raise RuntimeError(f"{key} must be a long random value in production")

    # Behind a host's proxy, read the visitor's real address from its headers.
    # Leave this off otherwise, or people could fake their address.
    if app.config["BEHIND_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    cors.init_app(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    swagger.init_app(app)  # enables Swagger UI at /apidocs
    limiter.init_app(app)

    from app.models import Drug, User, Report  # noqa: F401 - registers models with SQLAlchemy

    from app.routes.drugs import drugs_bp
    from app.routes.auth import auth_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(drugs_bp, url_prefix="/api/drugs")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(reports_bp, url_prefix="/api/reports")

    @app.errorhandler(429)
    def too_many_requests(e):
        # JSON, so the frontend can show the message instead of a confusing error
        return jsonify({"error": "Too many requests. Please wait a moment and try again."}), 429

    @app.route("/api/health")
    def health():
        return {"status": "ok"}

    return app