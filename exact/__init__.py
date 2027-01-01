import os
import secrets

from flask import Flask, abort, redirect, render_template, request, session, url_for

from . import db, users


def create_app(config=None):
    app = Flask(__name__, template_folder="../templates",
                static_folder="../static", instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.path.join(app.instance_path, "exact.db"),
        MAX_CONTENT_LENGTH=200 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    app.config.update(config or {})
    app.teardown_appcontext(db.close_db)

    app.register_blueprint(users.bp)

    @app.before_request
    def check_csrf():
        if request.method == "POST":
            token = session.get("csrf")
            if not token or request.form.get("csrf") != token:
                abort(400)

    def csrf_token():
        return session.setdefault("csrf", secrets.token_hex(16))

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.route("/")
    @users.login_required()
    def home():
        return render_template("home.html")

    with app.app_context():
        db.init_db()
    return app
