"""Process 3: Code Submission Management."""
import json
import time

from flask import (Blueprint, abort, flash, g, jsonify, redirect,
                   render_template, request, url_for)

from .db import now, one, query, run, scalar
from .judge import MAIN_FILES, check_files, mark, run_cases
from .users import login_required

bp = Blueprint("submissions", __name__)
GRACE = 15
STARTERS = {
    "java": {
        "com/exact/exam/Main.java":
            "package com.exact.exam;\n\nimport java.util.Scanner;\n\n"
            "public class Main {\n    public static void main(String[] args) {\n"
            "        Scanner input = new Scanner(System.in);\n"
            "        String line = input.nextLine();\n"
            "        // TODO: write your solution here.\n    }\n}\n"},
    "cpp": {"main.cpp": "#include <iostream>\nusing namespace std;\n\nint main() {\n"
                        "    // TODO: write your solution here.\n    return 0;\n}\n"},
    "python": {"main.py": "line = input()\n# TODO: write your solution here.\n"},
}


def sub_code(row):
    return f"SUB-{row['created_at'][:4]}-{row['id']:04d}"


bp.add_app_template_global(sub_code)


def get_question(question_id):
    return one(
        "SELECT q.*, e.title AS exam, e.code, e.duration, e.languages, e.released, "
        "e.status AS exam_status FROM questions q JOIN exams e ON e.id=q.exam_id "
        "WHERE q.id=?", (question_id,)) or abort(404)


def open_exam(exam_id):
    exam = one("SELECT * FROM exams WHERE id=?", (exam_id,)) or abort(404)
    if exam["status"] != "Active" or exam["released"]:
        abort(403)
    return exam


def seconds_left(exam_id, duration):
    started = scalar("SELECT started_at FROM attempts WHERE user_id=? AND exam_id=?",
                     (g.user["id"], exam_id))
    if started is None:
        return None
    return int(started + duration * 60 - time.time())


@bp.route("/student")
@login_required("student")
def dashboard():
    exams = query(
        "SELECT e.*, (SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id "
        "AND q.status='Active') AS questions FROM exams e "
        "WHERE e.status='Active' AND e.released=0 ORDER BY e.id")
    recent = query(
        "SELECT s.*, q.title, e.released FROM submissions s "
        "JOIN questions q ON q.id=s.question_id JOIN exams e ON e.id=q.exam_id "
        "WHERE s.user_id=? ORDER BY s.id DESC LIMIT 5", (g.user["id"],))
    return render_template("student_dashboard.html", exams=exams, recent=recent)


@bp.route("/exams/<int:exam_id>", methods=["GET", "POST"])
@login_required("student")
def instructions(exam_id):
    exam = open_exam(exam_id)
    questions = query("SELECT * FROM questions WHERE exam_id=? AND status='Active' "
                      "ORDER BY id", (exam_id,))
    if request.method == "POST" and questions:
        run("INSERT OR IGNORE INTO attempts VALUES (?,?,?)",
            (g.user["id"], exam_id, time.time()))
        return redirect(url_for("submissions.editor", question_id=questions[0]["id"]))
    return render_template("instructions.html", exam=exam, questions=questions)


@bp.route("/questions/<int:question_id>")
@login_required("student")
def editor(question_id):
    q = get_question(question_id)
    open_exam(q["exam_id"])
    left = seconds_left(q["exam_id"], q["duration"])
    if left is None:
        return redirect(url_for("submissions.instructions", exam_id=q["exam_id"]))
    allowed = q["languages"].split(",")
    last = one("SELECT * FROM submissions WHERE user_id=? AND question_id=? "
               "ORDER BY id DESC", (g.user["id"], question_id))
    language = request.args.get("language") or (last["language"] if last else allowed[0])
    if language not in allowed:
        abort(400)
    starters = {k: STARTERS[k] for k in allowed}
    if last:
        starters[last["language"]] = json.loads(last["files"])
    ids = [r["id"] for r in query(
        "SELECT id FROM questions WHERE exam_id=? AND status='Active' ORDER BY id",
        (q["exam_id"],))]
    samples = query("SELECT * FROM test_cases WHERE question_id=? AND hidden=0 "
                    "AND draft=0", (question_id,))
    return render_template("editor.html", q=q, allowed=allowed, language=language,
                           starters=starters, ids=ids, samples=samples,
                           left=max(0, left))


def read_work(question_id):
    """Validate a run or submit request from the editor."""
    q = get_question(question_id)
    open_exam(q["exam_id"])
    left = seconds_left(q["exam_id"], q["duration"])
    if left is None or left < -GRACE:
        return q, None, None, "Time is up for this exam."
    language = request.form.get("language")
    try:
        files = json.loads(request.form.get("files", ""))
        files = {k: v.replace("\r\n", "\n") for k, v in files.items()}
    except (ValueError, AttributeError):
        files = None
    if language not in q["languages"].split(",") or not check_files(files):
        return q, None, None, "Your code is empty. Write or upload a solution first."
    return q, language, files, None


@bp.route("/questions/<int:question_id>/run", methods=["POST"])
@login_required("student")
def run_samples(question_id):
    _, language, files, problem = read_work(question_id)
    if problem:
        return jsonify(error=problem)
    cases = query("SELECT * FROM test_cases WHERE question_id=? AND hidden=0 "
                  "AND draft=0 ORDER BY id", (question_id,))
    error, rows = run_cases(language, files, cases)
    return jsonify(error=error, rows=[
        {"input": r["case"]["input"], "expected": r["case"]["expected"],
         "output": r["output"] or r["error"], "verdict": r["verdict"]} for r in rows])


@bp.route("/questions/<int:question_id>/submit", methods=["POST"])
@login_required("student")
def submit(question_id):
    _, language, files, problem = read_work(question_id)
    if problem:
        flash(problem)
        return redirect(url_for("submissions.editor", question_id=question_id))
    submission_id = run(
        "INSERT INTO submissions (user_id,question_id,language,files,created_at) "
        "VALUES (?,?,?,?,?)",
        (g.user["id"], question_id, language, json.dumps(files), now()))
    mark(submission_id)
    return redirect(url_for("submissions.confirmed", submission_id=submission_id))


@bp.route("/submissions/<int:submission_id>/confirmed")
@login_required("student")
def confirmed(submission_id):
    from .results import load
    s = load(submission_id)
    return render_template("confirmed.html", s=s)
