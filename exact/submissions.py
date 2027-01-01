"""Process 3: Code Submission Management."""
from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, url_for)

from .db import get_db
from .judge import mark
from .users import login_required

bp = Blueprint("submissions", __name__)

LANGUAGES = {"python": "Python", "java": "Java", "cpp": "C++"}
EXTENSIONS = {"py": "python", "java": "java", "cpp": "cpp"}
MAX_CODE = 50_000
STARTERS = {
    "python": "numbers = list(map(int, input().split()))\n# write your code here\n",
    "java": ("import java.util.*;\n\npublic class Main {\n"
             "    public static void main(String[] args) {\n"
             "        Scanner in = new Scanner(System.in);\n"
             "        // write your code here\n    }\n}\n"),
    "cpp": ("#include <iostream>\nusing namespace std;\n\nint main() {\n"
            "    // write your code here\n    return 0;\n}\n"),
}


def get_question(question_id):
    row = get_db().execute("SELECT * FROM questions WHERE id=?",
                           (question_id,)).fetchone()
    return row or abort(404)


@bp.route("/questions/<int:question_id>", methods=["GET", "POST"])
@login_required("student")
def editor(question_id):
    question = get_question(question_id)
    language = request.values.get("language", "python")
    if language not in LANGUAGES:
        abort(400)
    code = STARTERS[language]

    if request.method == "POST":
        code = request.form.get("code", "").replace("\r\n", "\n")
        upload = request.files.get("file")
        if upload and upload.filename:
            ext = upload.filename.rsplit(".", 1)[-1].lower()
            if ext not in EXTENSIONS:
                flash("Only .py, .java and .cpp files are accepted.")
                return redirect(request.url)
            language = EXTENSIONS[ext]
            code = upload.read().decode("utf-8", errors="replace")
        if not code.strip() or len(code) > MAX_CODE:
            flash("Code is empty or too long.")
        else:
            db = get_db()
            submission_id = db.execute(
                "INSERT INTO submissions (user_id,question_id,language,code) "
                "VALUES (?,?,?,?)",
                (g.user["id"], question_id, language, code)).lastrowid
            db.commit()
            mark(submission_id)
            return redirect(url_for("submissions.detail",
                                    submission_id=submission_id))

    samples = get_db().execute(
        "SELECT * FROM test_cases WHERE question_id=? AND hidden=0",
        (question_id,)).fetchall()
    return render_template("editor.html", question=question, samples=samples,
                           languages=LANGUAGES, language=language, code=code)


@bp.route("/submissions/<int:submission_id>")
@login_required("student", "lecturer")
def detail(submission_id):
    db = get_db()
    submission = db.execute(
        "SELECT s.*, q.title, q.marks, u.name AS student FROM submissions s "
        "JOIN questions q ON q.id=s.question_id JOIN users u ON u.id=s.user_id "
        "WHERE s.id=?", (submission_id,)).fetchone() or abort(404)
    if g.user["role"] == "student" and submission["user_id"] != g.user["id"]:
        abort(403)
    results = db.execute(
        "SELECT r.*, t.hidden, t.input, t.expected FROM results r "
        "LEFT JOIN test_cases t ON t.id=r.test_case_id "
        "WHERE r.submission_id=? ORDER BY r.id", (submission_id,)).fetchall()
    return render_template("submission.html", s=submission, results=results,
                           languages=LANGUAGES)


def list_submissions(user):
    sql = ("SELECT s.*, q.title, u.name AS student FROM submissions s "
           "JOIN questions q ON q.id=s.question_id JOIN users u ON u.id=s.user_id ")
    args = ()
    if user["role"] == "student":
        sql, args = sql + "WHERE s.user_id=? ", (user["id"],)
    return get_db().execute(sql + "ORDER BY s.id DESC", args).fetchall()
