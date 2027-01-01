import os
import secrets

from flask import Flask, abort, g, render_template, request, session

from . import db, submissions, users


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
    app.register_blueprint(submissions.bp)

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
        questions, history = [], []
        if g.user["role"] != "admin":
            questions = db.get_db().execute(
                "SELECT q.*, e.code, e.title AS exam FROM questions q "
                "JOIN exams e ON e.id=q.exam_id ORDER BY q.id").fetchall()
            history = submissions.list_submissions(g.user)
        return render_template("home.html", questions=questions, history=history)

    with app.app_context():
        db.init_db()
    return app
