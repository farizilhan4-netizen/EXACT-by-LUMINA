import os
import secrets
import time
from datetime import datetime, timedelta

from flask import Flask, abort, g, redirect, request, session, url_for
from markupsafe import Markup

from . import data, db, exams, results, submissions, users

LANGUAGES = {"java": "Java", "cpp": "C++", "python": "Python"}


def create_app(config=None):
    app = Flask(__name__, template_folder="../templates",
                static_folder="../static", instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.path.join(app.instance_path, "exact_v2.db"),
        MAX_CONTENT_LENGTH=300 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    )
    app.config.update(config or {})
    app.teardown_appcontext(db.close_db)

    def csrf_token():
        return session.setdefault("csrf", secrets.token_hex(16))

    @app.before_request
    def check_csrf():
        if request.method == "POST":
            sent = request.form.get("csrf") or request.headers.get("X-CSRF")
            if not session.get("csrf") or sent != session["csrf"]:
                abort(400)

    for module in (users, exams, submissions, results, data):
        app.register_blueprint(module.bp)

    def when(value, fmt="%d %b %Y, %H:%M"):
        if not value:
            return "-"
        return datetime.fromisoformat(value).strftime(fmt)

    def ago(value):
        if not value:
            return "Never"
        seconds = max(0, time.time() - datetime.fromisoformat(value).timestamp())
        for size, name in ((86400, "day"), (3600, "hour"), (60, "min")):
            if seconds >= size:
                n = int(seconds // size)
                return f"{n} {name}{'s' if n > 1 else ''} ago"
        return "Just now"

    def initials(name):
        words = [w for w in name.split() if w[0].isalpha() and w.lower() != "dr."] or ["?"]
        return "".join(w[0] for w in words[:2]).upper()

    def lang_chip(key):
        return Markup(f'<span class="chip {key}">{LANGUAGES.get(key, "?")}</span>')

    app.jinja_env.globals.update(csrf_token=csrf_token, LANGUAGES=LANGUAGES,
                                 lang_chip=lang_chip)
    app.jinja_env.filters.update(when=when, ago=ago, initials=initials)

    @app.route("/")
    def home():
        if g.user is None:
            return redirect(url_for("users.login"))
        target = {"admin": "users.dashboard", "lecturer": "exams.dashboard",
                  "student": "submissions.dashboard"}[g.user["role"]]
        return redirect(url_for(target))

    with app.app_context():
        db.init_db()
    return app
