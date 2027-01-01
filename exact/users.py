"""Process 1: User Management."""
import sqlite3
from functools import wraps

from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db

bp = Blueprint("users", __name__)
MAX_ATTEMPTS = 5


@bp.before_app_request
def load_user():
    g.user = None
    if "user_id" in session:
        g.user = get_db().execute(
            "SELECT * FROM users WHERE id=? AND active=1",
            (session["user_id"],)).fetchone()


def login_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("users.login"))
            if roles and g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        db = get_db()
        email = request.form.get("email", "").strip().lower()
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        usable = user and user["active"] and user["failed_logins"] < MAX_ATTEMPTS
        if usable and check_password_hash(user["password_hash"],
                                          request.form.get("password", "")):
            db.execute("UPDATE users SET failed_logins=0 WHERE id=?", (user["id"],))
            db.commit()
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("home"))
        if usable:
            db.execute("UPDATE users SET failed_logins=failed_logins+1 WHERE id=?",
                       (user["id"],))
            db.commit()
        flash("Invalid email or password, or the account is locked.")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("users.login"))


@bp.route("/admin/users", methods=["GET", "POST"])
@login_required("admin")
def manage():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role")
        if (not name or "@" not in email or len(password) < 8
                or role not in ("student", "lecturer", "admin")):
            flash("Enter a name, a valid email and a password of 8+ characters.")
        else:
            try:
                db.execute(
                    "INSERT INTO users (name,email,password_hash,role) VALUES (?,?,?,?)",
                    (name, email, generate_password_hash(password), role))
                db.commit()
                flash("Account created.")
            except sqlite3.IntegrityError:
                flash("That email already has an account.")
        return redirect(url_for("users.manage"))
    return render_template(
        "users.html", users=db.execute("SELECT * FROM users ORDER BY id").fetchall())


@bp.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@login_required("admin")
def toggle(user_id):
    if user_id == g.user["id"]:
        flash("You cannot suspend your own account.")
    else:
        db = get_db()
        db.execute("UPDATE users SET active=1-active, failed_logins=0 WHERE id=?",
                   (user_id,))
        db.commit()
    return redirect(url_for("users.manage"))
