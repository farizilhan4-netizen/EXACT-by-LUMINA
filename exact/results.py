"""Process 5: Result Management."""
import csv
import io
import json

from flask import (Blueprint, Response, abort, g, redirect, render_template,
                   request, url_for)

from .db import one, query, run
from .judge import mark
from .users import login_required

bp = Blueprint("results", __name__)
PASS_MARK = 50

FULL = (
    "SELECT s.*, q.title, q.marks, q.exam_id, e.title AS exam, e.code, e.course, "
    "e.released, e.release_date, e.status AS exam_status, u.name AS student, u.uid, "
    "u.section FROM submissions s JOIN questions q ON q.id=s.question_id "
    "JOIN exams e ON e.id=q.exam_id JOIN users u ON u.id=s.user_id ")


def load(submission_id):
    """A submission the current user is allowed to open."""
    s = one(FULL + "WHERE s.id=?", (submission_id,)) or abort(404)
    if g.user["role"] == "admin" or (
            g.user["role"] == "student" and s["user_id"] != g.user["id"]):
        abort(403)
    return s


def grade(percent):
    if percent >= PASS_MARK:
        return "PASSED"
    return "PARTIAL" if percent >= 30 else "FAILED"


def exam_rows(exam_id):
    """One row per student: latest submission of each question counts."""
    total = one("SELECT COALESCE(SUM(marks),0) FROM questions WHERE exam_id=?",
                (exam_id,))[0]
    students = {}
    for s in query(FULL + "WHERE q.exam_id=? ORDER BY s.id", (exam_id,)):
        row = students.setdefault(s["user_id"], {
            "uid": s["uid"], "name": s["student"], "section": s["section"],
            "attempts": 0, "latest": {}})
        row["attempts"] += 1
        row["latest"][s["question_id"]] = s
    for row in students.values():
        row["score"] = round(100 * sum(x["score"] for x in row["latest"].values())
                             / total) if total else 0
        row["status"] = grade(row["score"])
        row["view"] = max(x["id"] for x in row["latest"].values())
    return sorted(students.values(), key=lambda r: r["uid"])


def summary(rows):
    n = len(rows)
    passed = sum(r["status"] == "PASSED" for r in rows)
    scores = [r["score"] for r in rows]
    bands = [("0–40", 0, 40), ("41–60", 41, 60), ("61–80", 61, 80), ("81–100", 81, 100)]
    return {
        "students": n, "passed": passed, "failed": n - passed,
        "average": round(sum(scores) / n, 1) if n else 0,
        "rate": round(100 * passed / n, 1) if n else 0,
        "attempts": sum(r["attempts"] for r in rows),
        "high": max(scores, default=0), "full": sum(x == 100 for x in scores),
        "bands": [(label, sum(lo <= x <= hi for x in scores)) for label, lo, hi in bands],
    }


@bp.route("/results")
@login_required("student", "lecturer")
def index():
    if g.user["role"] == "lecturer":
        exams = query(
            "SELECT DISTINCT e.id FROM exams e JOIN questions q ON q.exam_id=e.id "
            "JOIN submissions s ON s.question_id=q.id ORDER BY e.id")
        chosen = request.args.get("exam", type=int) or (exams[0]["id"] if exams else 1)
        exam = one("SELECT * FROM exams WHERE id=?", (chosen,)) or abort(404)
        rows = exam_rows(chosen)
        search = request.args.get("q", "").lower()
        status = request.args.get("status", "")
        section = request.args.get("section", "")
        shown = [r for r in rows
                 if search in (r["uid"] + " " + r["name"]).lower()
                 and status in ("", r["status"]) and section in ("", r["section"])]
        return render_template(
            "analytics.html", exam=exam, rows=shown, all_rows=rows, s=summary(rows),
            exams=query("SELECT id, code, title FROM exams ORDER BY id"),
            q=search, status=status, section=section)
    exams = query(
        "SELECT e.*, MAX(s.created_at) AS last, COUNT(*) AS count FROM submissions s "
        "JOIN questions q ON q.id=s.question_id JOIN exams e ON e.id=q.exam_id "
        "WHERE s.user_id=? GROUP BY e.id ORDER BY last DESC", (g.user["id"],))
    return render_template("results_index.html", exams=exams)


@bp.route("/results/<int:exam_id>")
@login_required("student")
def exam_result(exam_id):
    exam = one("SELECT * FROM exams WHERE id=?", (exam_id,)) or abort(404)
    history = query(FULL + "WHERE q.exam_id=? AND s.user_id=? ORDER BY s.id",
                    (exam_id, g.user["id"]))
    if not history:
        abort(404)
    latest = {s["question_id"]: s for s in history}
    questions = query("SELECT * FROM questions WHERE exam_id=? ORDER BY id", (exam_id,))
    if not exam["released"]:
        return render_template("locked.html", exam=exam, questions=questions,
                               latest=latest, last=history[-1], attempts=len(history))
    total = sum(q["marks"] for q in questions)
    score = round(100 * sum(s["score"] for s in latest.values()) / total)
    problems, slowest = [], 0
    for q in questions:
        s = latest.get(q["id"])
        details = query("SELECT * FROM results WHERE submission_id=? ORDER BY id",
                        (s["id"],)) if s else []
        runtime = max((r["time_ms"] or 0 for r in details), default=0)
        slowest = max(slowest, runtime)
        failure = next((r for r in details if r["verdict"] != "Passed"), None)
        problems.append({"q": q, "s": s, "runtime": runtime, "failure": failure})
    return render_template(
        "exam_result.html", exam=exam, problems=problems, history=history[::-1],
        score=score, status=grade(score), slowest=slowest, count=len(history),
        passed=sum(s["passed"] for s in latest.values()),
        total=sum(s["total"] for s in latest.values()))


def details_of(submission_id):
    rows, public, hidden = [], 0, 0
    for r in query("SELECT * FROM results WHERE submission_id=? ORDER BY id",
                   (submission_id,)):
        if r["test_case_id"] is None:
            continue
        if r["hidden"]:
            hidden += 1
            label = f"Hidden {hidden:02d}"
        else:
            public += 1
            label = f"Public {public:02d}"
        rows.append(dict(r, label=label))
    return rows


def visible(s):
    """Students see results after release. Compile errors are shown at once."""
    return (g.user["role"] == "lecturer" or s["released"]
            or s["state"] == "Compilation Error")


@bp.route("/submissions/<int:submission_id>")
@login_required("student", "lecturer")
def summary_page(submission_id):
    s = load(submission_id)
    if not visible(s):
        return redirect(url_for("results.exam_result", exam_id=s["exam_id"]))
    if s["state"] == "Compilation Error":
        error = one("SELECT error FROM results WHERE submission_id=?", (s["id"],))
        return render_template("compile_error.html", s=s,
                               error=error["error"] if error else "")
    rows = details_of(submission_id)
    return render_template("scoring.html", s=s,
                           public=[r for r in rows if not r["hidden"]],
                           hidden=[r for r in rows if r["hidden"]])


@bp.route("/submissions/<int:submission_id>/tests")
@login_required("student", "lecturer")
def tests(submission_id):
    s = load(submission_id)
    if not visible(s):
        return redirect(url_for("results.exam_result", exam_id=s["exam_id"]))
    return render_template("breakdown.html", s=s, rows=details_of(submission_id))


@bp.route("/submissions/<int:submission_id>/tests/<int:result_id>")
@login_required("student", "lecturer")
def execution_log(submission_id, result_id):
    s = load(submission_id)
    if not visible(s):
        return redirect(url_for("results.exam_result", exam_id=s["exam_id"]))
    r = next((x for x in details_of(submission_id) if x["id"] == result_id), None)
    if r is None:
        abort(404)
    secret = r["hidden"] and g.user["role"] != "lecturer"
    lines = []
    if not secret:
        expected = (r["expected"] or "").rstrip().splitlines()
        actual = (r["output"] or "").rstrip().splitlines()
        for i in range(max(len(expected), len(actual))):
            e = expected[i] if i < len(expected) else None
            a = actual[i] if i < len(actual) else None
            lines.append((e, a, (e or "").rstrip() == (a or "").rstrip()))
    return render_template("execution_log.html", s=s, r=r, secret=secret, lines=lines)


@bp.route("/submissions/<int:submission_id>/code")
@login_required("student", "lecturer")
def code(submission_id):
    s = load(submission_id)
    return render_template("code.html", s=s, files=json.loads(s["files"]))


@bp.route("/submissions/<int:submission_id>/regrade", methods=["POST"])
@login_required("lecturer")
def regrade(submission_id):
    s = load(submission_id)
    mark(submission_id)
    return redirect(url_for("results.index", exam=s["exam_id"]))


@bp.route("/results/<int:exam_id>/release", methods=["POST"])
@login_required("lecturer")
def release(exam_id):
    run("UPDATE exams SET released=1-released WHERE id=?", (exam_id,))
    return redirect(url_for("results.index", exam=exam_id))


def safe_cell(value):
    """Stop spreadsheet programs from running a name as a formula."""
    text = str(value)
    return "'" + text if text[:1] in "=+-@" else text


@bp.route("/results/<int:exam_id>/export")
@login_required("lecturer")
def export(exam_id):
    exam = one("SELECT * FROM exams WHERE id=?", (exam_id,)) or abort(404)
    rows = exam_rows(exam_id)
    scope = request.args.getlist("scope")
    kind = request.args.get("format", "csv")
    out = []
    for r in rows:
        item = {"student_id": r["uid"], "name": r["name"], "section": r["section"]}
        if "scores" in scope:
            item.update(score=r["score"], status=r["status"])
        if "runtime" in scope:
            ids = [s["id"] for s in r["latest"].values()]
            marks = ",".join("?" * len(ids))
            item["max_runtime_ms"] = one(
                f"SELECT MAX(time_ms) FROM results WHERE submission_id IN ({marks})",
                ids)[0]
        if "history" in scope:
            item["attempts"] = r["attempts"]
        out.append(item)
    stats = summary(rows) if "distribution" in scope else None
    if kind == "pdf":
        return render_template("report.html", exam=exam, rows=out, stats=stats)
    if kind == "json":
        body = json.dumps({"exam": exam["code"], "summary": stats, "students": out},
                          indent=2)
        mime = "application/json"
    else:
        kind, mime = "csv", "text/csv"
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        if out:
            writer.writerow(out[0].keys())
            writer.writerows([[safe_cell(v) for v in r.values()] for r in out])
        if stats:
            writer.writerow([])
            writer.writerow(["passed", stats["passed"], "failed", stats["failed"]])
        body = buffer.getvalue()
    return Response(body, mimetype=mime, headers={
        "Content-Disposition": f"attachment; filename={exam['code']}-report.{kind}"})
