"""Process 1: User Management."""
import sqlite3
from functools import wraps

from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import log, now, one, query, run, scalar

bp = Blueprint("users", __name__)
MAX_ATTEMPTS = 5
PER_PAGE = 10
ROLES = ("student", "lecturer", "admin")
STATUSES = ("active", "suspended", "under_review", "graduated")


@bp.before_app_request
def load_user():
    g.user = None
    if "user_id" in session:
        g.user = one("SELECT * FROM users WHERE id=? AND status='active'",
                     (session["user_id"],))
        if g.user and request.endpoint != "static":
            run("UPDATE users SET last_active=? WHERE id=?", (now(), g.user["id"]))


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
    role, email, error = "student", "", None
    if request.method == "POST":
        role = request.form.get("role", "student")
        email = request.form.get("email", "").strip().lower()
        user = one("SELECT * FROM users WHERE email=?", (email,))
        usable = (user and user["status"] == "active"
                  and user["failed_logins"] < MAX_ATTEMPTS)
        if (usable and user["role"] == role and check_password_hash(
                user["password_hash"], request.form.get("password", ""))):
            run("UPDATE users SET failed_logins=0 WHERE id=?", (user["id"],))
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            log(user["id"], f"{role.title()} Login", "Login Successful")
            return redirect(url_for("home"))
        if usable:
            run("UPDATE users SET failed_logins=failed_logins+1 WHERE id=?",
                (user["id"],))
            log(user["id"], "Failed login", "Failed")
        error = "Invalid email or password. Please try again."
    return render_template("login.html", role=role, email=email, error=error)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("users.login"))


@bp.route("/profile")
@login_required()
def profile():
    return render_template("profile.html")


def counts():
    return {
        "all": scalar("SELECT COUNT(*) FROM users"),
        "student": scalar("SELECT COUNT(*) FROM users WHERE role='student'"),
        "lecturer": scalar("SELECT COUNT(*) FROM users WHERE role='lecturer'"),
        "admin": scalar("SELECT COUNT(*) FROM users WHERE role='admin'"),
        "restricted": scalar("SELECT COUNT(*) FROM users WHERE status!='active'"),
        "active_students": scalar(
            "SELECT COUNT(*) FROM users WHERE role='student' AND status='active'"),
        "new": scalar("SELECT COUNT(*) FROM users WHERE created_at > "
                      "datetime('now','localtime','-7 days')"),
    }


@bp.route("/admin")
@login_required("admin")
def dashboard():
    activity = query(
        "SELECT a.*, u.name, u.uid FROM activity a JOIN users u ON u.id=a.user_id "
        "ORDER BY a.id DESC LIMIT 4")
    return render_template("admin_dashboard.html", c=counts(), activity=activity)


@bp.route("/admin/users")
@login_required("admin")
def manage():
    search = request.args.get("q", "").strip()
    view = request.args.get("view", "all")
    page = max(1, request.args.get("page", 1, type=int))
    where, args = ["1=1"], []
    if view in ROLES:
        where.append("role=?")
        args.append(view)
    elif view == "restricted":
        where.append("status!='active'")
    if search:
        where.append("(name LIKE ? OR email LIKE ? OR uid LIKE ?)")
        args += [f"%{search}%"] * 3
    clause = " AND ".join(where)
    total = scalar(f"SELECT COUNT(*) FROM users WHERE {clause}", args)
    pages = max(1, -(-total // PER_PAGE))
    page = min(page, pages)
    rows = query(f"SELECT * FROM users WHERE {clause} ORDER BY id LIMIT ? OFFSET ?",
                 args + [PER_PAGE, (page - 1) * PER_PAGE])
    return render_template("users.html", users=rows, c=counts(), q=search, view=view,
                           page=page, pages=pages, total=total,
                           first=(page - 1) * PER_PAGE + 1 if total else 0)


@bp.route("/admin/users/new", methods=["GET", "POST"])
@bp.route("/admin/users/<int:user_id>", methods=["GET", "POST"])
@login_required("admin")
def edit(user_id=None):
    user = None
    if user_id:
        user = one("SELECT * FROM users WHERE id=?", (user_id,)) or abort(404)
    if request.method == "POST":
        f = request.form
        name, uid = f.get("name", "").strip(), f.get("uid", "").strip()
        email = f.get("email", "").strip().lower()
        role, status = f.get("role"), f.get("status", "active")
        password = f.get("password", "")
        if user and user["id"] == g.user["id"]:
            role, status = "admin", "active"  # admins cannot lock themselves out
        if (not name or not uid or "@" not in email or role not in ROLES
                or status not in STATUSES
                or (password and len(password) < 8) or (not user and not password)):
            flash("Fill in every field. Passwords need at least 8 characters.")
            return redirect(request.url)
        try:
            if user:
                run("UPDATE users SET name=?,uid=?,email=?,role=?,status=?,reason=?,"
                    "failed_logins=0 WHERE id=?",
                    (name, uid, email, role, status, f.get("reason", ""), user_id))
                if password:
                    run("UPDATE users SET password_hash=? WHERE id=?",
                        (generate_password_hash(password), user_id))
                    log(user_id, "Password Reset", "Reset")
                if status != user["status"]:
                    log(user_id, f"Account {status.replace('_', ' ')}",
                        "Active" if status == "active" else "Suspended")
            else:
                new_id = run(
                    "INSERT INTO users (uid,name,email,password_hash,role,status,reason,"
                    "created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (uid, name, email, generate_password_hash(password), role, status,
                     f.get("reason", ""), now()))
                log(new_id, "Account Created", "Active")
        except sqlite3.IntegrityError:
            flash("That email or user ID is already in use.")
            return redirect(request.url)
        flash("Saved successfully.")
        return redirect(url_for("users.manage"))
    return render_template("user_form.html", u=user, roles=ROLES, statuses=STATUSES)


@bp.route("/admin/permissions")
@login_required("admin")
def permissions():
    restricted = query("SELECT * FROM users WHERE status!='active' ORDER BY id")
    return render_template("permissions.html", c=counts(), restricted=restricted)


@bp.route("/admin/users/<int:user_id>/restore", methods=["POST"])
@login_required("admin")
def restore(user_id):
    run("UPDATE users SET status='active', reason='', failed_logins=0 WHERE id=?",
        (user_id,))
    log(user_id, "Account Restored", "Active")
    return redirect(url_for("users.permissions"))


@bp.route("/admin/settings")
@login_required("admin")
def settings():
    from .judge import toolchain
    return render_template("settings.html", tools=toolchain())
