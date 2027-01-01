"""Process 2: Examination Management."""
from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   url_for)

from .db import now, one, query, run, scalar
from .users import login_required

bp = Blueprint("exams", __name__, url_prefix="/lecturer")
PER_PAGE = 5

EXAM_SQL = (
    "SELECT e.*, "
    "(SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) AS questions,"
    "(SELECT COUNT(*) FROM test_cases t JOIN questions q ON q.id=t.question_id "
    " WHERE q.exam_id=e.id) AS cases,"
    "(SELECT COALESCE(SUM(marks),0) FROM questions q WHERE q.exam_id=e.id) AS marks,"
    "(SELECT COUNT(DISTINCT s.user_id) FROM submissions s JOIN questions q "
    " ON q.id=s.question_id WHERE q.exam_id=e.id) AS submitted "
    "FROM exams e ")


@bp.route("/")
@login_required("lecturer")
def dashboard():
    stats = [
        ("Active Exams", scalar("SELECT COUNT(*) FROM exams WHERE status='Active'")),
        ("Total Submissions", scalar("SELECT COUNT(*) FROM submissions")),
        ("Pending Reviews", scalar(
            "SELECT COUNT(*) FROM submissions s JOIN questions q ON q.id=s.question_id "
            "JOIN exams e ON e.id=q.exam_id WHERE e.released=0")),
        ("Saved Test Cases", scalar("SELECT COUNT(*) FROM test_cases")),
    ]
    students = scalar(
        "SELECT COUNT(*) FROM users WHERE role='student' AND status='active'")
    return render_template(
        "lecturer_dashboard.html", stats=stats, students=students,
        exams=query(EXAM_SQL + "WHERE e.status='Active' ORDER BY e.id"))


@bp.route("/exams")
@login_required("lecturer")
def exam_list():
    status = request.args.get("status", "")
    rows = query(EXAM_SQL + "WHERE (?='' OR e.status=?) ORDER BY e.id", (status, status))
    return render_template("exam_list.html", exams=rows, status=status)


@bp.route("/exams/new", methods=["GET", "POST"])
@login_required("lecturer")
def create():
    if request.method == "POST":
        f = request.form
        course, title = f.get("course", "").strip(), f.get("title", "").strip()
        duration = f.get("duration", type=int)
        languages = [x for x in f.getlist("languages") if x in ("java", "cpp", "python")]
        rows = list(zip(*(f.getlist(k) for k in (
            "q_title", "q_desc", "q_marks", "q_in", "q_out", "q_hidden_in",
            "q_hidden_out"))))
        valid = (course and title and duration and 0 < duration <= 300 and languages
                 and rows and all(r[0].strip() and r[1].strip() and r[2].isdigit()
                                  and int(r[2]) > 0 and r[4].strip() and r[6].strip()
                                  for r in rows))
        if not valid:
            flash("Complete every required field before creating the exam.")
            return render_template("exam_new.html", form=f)
        number = scalar("SELECT COALESCE(MAX(id),0) FROM exams") + 101
        exam = run(
            "INSERT INTO exams (code,course,title,description,duration,languages,status,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (f"EXM-{number}", course, title, f.get("description", "")[:300], duration,
             ",".join(languages),
             "Draft" if f.get("draft") else "Active", now()))
        for qtitle, desc, marks, stdin, expected, hidden_in, hidden_out in rows:
            qid = run(
                "INSERT INTO questions (exam_id,title,description,marks) VALUES (?,?,?,?)",
                (exam, qtitle.strip(), desc.strip(), int(marks)))
            for label, i, o, hidden in (("Public", stdin, expected, 0),
                                        ("Hidden", hidden_in, hidden_out, 1)):
                run("INSERT INTO test_cases (question_id,title,input,expected,hidden)"
                    " VALUES (?,?,?,?,?)", (qid, label, i, o, hidden))
        flash("Saved successfully.")
        return redirect(url_for("exams.exam_list"))
    return render_template("exam_new.html", form={})


@bp.route("/exams/<int:exam_id>/status", methods=["POST"])
@login_required("lecturer")
def set_status(exam_id):
    status = request.form.get("status")
    if status not in ("Active", "Draft", "Archived"):
        abort(400)
    run("UPDATE exams SET status=? WHERE id=?", (status, exam_id))
    return redirect(url_for("exams.exam_list"))


@bp.route("/questions")
@login_required("lecturer")
def question_bank():
    search = request.args.get("q", "").strip()
    topic, status = request.args.get("topic", ""), request.args.get("status", "")
    where = ("WHERE (?='' OR title LIKE ? OR description LIKE ? OR topic LIKE ?) "
             "AND (?='' OR topic=?) AND (?='' OR status=?)")
    args = [search, *[f"%{search}%"] * 3, topic, topic, status, status]
    total = scalar(f"SELECT COUNT(*) FROM questions {where}", args)
    pages = max(1, -(-total // PER_PAGE))
    page = min(max(1, request.args.get("page", 1, type=int)), pages)
    rows = query(f"SELECT * FROM questions {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                 args + [PER_PAGE, (page - 1) * PER_PAGE])
    topics = [r[0] for r in query("SELECT DISTINCT topic FROM questions ORDER BY 1")]
    return render_template("question_bank.html", questions=rows, topics=topics, q=search,
                           topic=topic, status=status, page=page, pages=pages,
                           total=total, first=(page - 1) * PER_PAGE + 1 if total else 0)


@bp.route("/questions/<int:question_id>", methods=["GET", "POST"])
@login_required("lecturer")
def edit_question(question_id):
    q = one("SELECT * FROM questions WHERE id=?", (question_id,)) or abort(404)
    if request.method == "POST":
        f = request.form
        marks = f.get("marks", type=int)
        if not f.get("title", "").strip() or not marks or marks < 1:
            flash("A title and positive marks are required.")
            return redirect(request.url)
        run("UPDATE questions SET title=?,description=?,topic=?,marks=?,status=? "
            "WHERE id=?",
            (f["title"].strip(), f.get("description", ""), f.get("topic") or "General",
             marks, "Draft" if f.get("status") == "Draft" else "Active", question_id))
        flash("Saved successfully.")
        return redirect(url_for("exams.question_bank"))
    return render_template("question_form.html", question=q)


@bp.route("/questions/<int:question_id>/delete", methods=["POST"])
@login_required("lecturer")
def delete_question(question_id):
    if scalar("SELECT COUNT(*) FROM submissions WHERE question_id=?", (question_id,)):
        run("UPDATE questions SET status='Draft' WHERE id=?", (question_id,))
        flash("This question has submissions, so it was moved to Draft instead.")
    else:
        run("DELETE FROM test_cases WHERE question_id=?", (question_id,))
        run("DELETE FROM questions WHERE id=?", (question_id,))
        flash("Question deleted.")
    return redirect(url_for("exams.question_bank"))


@bp.route("/test-cases", methods=["GET", "POST"])
@login_required("lecturer")
def test_cases():
    if request.method == "POST":
        f = request.form
        qid, weight = f.get("question_id", type=int), f.get("weight", type=int)
        if (not one("SELECT 1 FROM questions WHERE id=?", (qid,)) or not weight
                or weight < 1 or not f.get("title", "").strip()
                or not f.get("expected", "").strip()):
            flash("Title, question, marks weightage and expected output are required.")
        else:
            run("INSERT INTO test_cases (question_id,title,input,expected,hidden,weight,"
                "difficulty,tags,scenario,outcome,reference,draft) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (qid, f["title"].strip(), f.get("input", "").replace("\r\n", "\n"),
                 f["expected"].replace("\r\n", "\n"), int(f.get("visibility") == "hidden"),
                 weight, f.get("difficulty", "Intermediate"), f.get("tags", ""),
                 f.get("scenario", "")[:500], f.get("outcome", ""),
                 f.get("reference", ""), int("draft" in f)))
            flash("Saved successfully.")
        return redirect(url_for("exams.test_cases", question=qid))
    selected = request.args.get("question", type=int)
    questions = query(
        "SELECT q.id, q.title, e.code FROM questions q JOIN exams e ON e.id=q.exam_id "
        "ORDER BY e.id, q.id")
    selected = selected or (questions[0]["id"] if questions else None)
    return render_template(
        "test_cases.html", questions=questions, selected=selected,
        cases=query("SELECT * FROM test_cases WHERE question_id=? ORDER BY id",
                    (selected,)))


@bp.route("/test-cases/<int:case_id>/delete", methods=["POST"])
@login_required("lecturer")
def delete_case(case_id):
    case = one("SELECT * FROM test_cases WHERE id=?", (case_id,)) or abort(404)
    run("DELETE FROM test_cases WHERE id=?", (case_id,))
    return redirect(url_for("exams.test_cases", question=case["question_id"]))
