"""Views of the four data stores (D1-D4), as drawn in the prototype."""
import csv
import io

from flask import Blueprint, Response, g, render_template

from .db import query
from .exams import EXAM_SQL
from .results import FULL, grade
from .users import login_required

bp = Blueprint("data", __name__, url_prefix="/db")


@bp.route("/d1")
@login_required("admin")
def users_table():
    return render_template("d1.html", rows=query("SELECT * FROM users ORDER BY id"))


@bp.route("/d2")
@login_required("lecturer", "admin")
def exams_table():
    return render_template("d2.html", rows=query(EXAM_SQL + "ORDER BY e.id"))


@bp.route("/d2.csv")
@login_required("lecturer", "admin")
def exams_csv():
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    keys = ("code", "course", "title", "duration", "questions", "cases", "status")
    writer.writerow(keys)
    for row in query(EXAM_SQL + "ORDER BY e.id"):
        writer.writerow([row[k] for k in keys])
    return Response(buffer.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=examinations.csv"})


@bp.route("/d3")
@login_required()
def submissions_table():
    sql, args = FULL, ()
    if g.user["role"] == "student":
        sql, args = sql + "WHERE s.user_id=? ", (g.user["id"],)
    return render_template("d3.html", rows=query(sql + "ORDER BY s.id DESC", args))


@bp.route("/d4")
@login_required("lecturer", "admin")
def results_table():
    rows = []
    for s in query(FULL + "ORDER BY s.id DESC"):
        details = query("SELECT * FROM results WHERE submission_id=?", (s["id"],))
        error = next((r["error"] or r["verdict"] for r in details
                      if r["verdict"] != "Passed"), None)
        percent = round(100 * s["score"] / s["marks"]) if s["marks"] else 0
        status = "COMP ERR" if s["state"] == "Compilation Error" else grade(percent)
        if any(r["verdict"] == "Time Limit Exceeded" for r in details):
            status = "TIMEOUT"
        rows.append({"s": s, "percent": percent, "status": status,
                     "time": max((r["time_ms"] or 0 for r in details), default=0),
                     "error": error.strip().splitlines()[-1][:60] if error else None})
    return render_template("d4.html", rows=rows)
