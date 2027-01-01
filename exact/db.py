"""SQLite data stores, following D1-D4 of Diagram 0."""
import json
import sqlite3
from datetime import datetime, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
-- D1: User database
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('student','lecturer','admin')),
  section TEXT NOT NULL DEFAULT 'A', status TEXT NOT NULL DEFAULT 'active',
  reason TEXT NOT NULL DEFAULT '', failed_logins INTEGER NOT NULL DEFAULT 0,
  last_active TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  action TEXT NOT NULL, tag TEXT NOT NULL, created_at TEXT NOT NULL);
-- D2: Examination database
CREATE TABLE IF NOT EXISTS exams (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL, course TEXT NOT NULL,
  title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  duration INTEGER NOT NULL, languages TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Active', released INTEGER NOT NULL DEFAULT 0,
  release_date TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id),
  title TEXT NOT NULL, description TEXT NOT NULL, marks INTEGER NOT NULL,
  topic TEXT NOT NULL DEFAULT 'General', status TEXT NOT NULL DEFAULT 'Active',
  input_format TEXT NOT NULL DEFAULT '', output_format TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS test_cases (
  id INTEGER PRIMARY KEY, question_id INTEGER NOT NULL REFERENCES questions(id),
  title TEXT NOT NULL, input TEXT NOT NULL, expected TEXT NOT NULL,
  hidden INTEGER NOT NULL, weight INTEGER NOT NULL DEFAULT 1,
  difficulty TEXT NOT NULL DEFAULT 'Intermediate', tags TEXT NOT NULL DEFAULT '',
  scenario TEXT NOT NULL DEFAULT '', outcome TEXT NOT NULL DEFAULT '',
  reference TEXT NOT NULL DEFAULT '', draft INTEGER NOT NULL DEFAULT 0);
-- D3: Submission database
CREATE TABLE IF NOT EXISTS attempts (
  user_id INTEGER NOT NULL, exam_id INTEGER NOT NULL, started_at REAL NOT NULL,
  PRIMARY KEY (user_id, exam_id));
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  question_id INTEGER NOT NULL REFERENCES questions(id),
  language TEXT NOT NULL, files TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'Queued', score REAL NOT NULL DEFAULT 0,
  passed INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL);
-- D4: Result database
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY,
  submission_id INTEGER NOT NULL REFERENCES submissions(id),
  test_case_id INTEGER, hidden INTEGER NOT NULL DEFAULT 0,
  input TEXT, expected TEXT, verdict TEXT NOT NULL, output TEXT, error TEXT,
  exit_code INTEGER, time_ms INTEGER);
"""

PASSWORDS = {"student": "Student@123", "lecturer": "Lecturer@123",
             "admin": "Admin@123"}

# uid, name, email, role, section, status, reason
USERS = [
    ("24001234", "Aina Rahman", "student@um.edu.my", "student", "A", "active", ""),
    ("2445", "Dr. Sarah Amina", "lecturer@um.edu.my", "lecturer", "A", "active", ""),
    ("24000001", "Admin (FCSIT)", "admin@um.edu.my", "admin", "A", "active", ""),
    ("UM210042", "Ahmad Faiz", "faiz.a@siswa.um.edu.my", "student", "A", "active", ""),
    ("UM210089", "Sarah Tan", "sarahtan@siswa.um.edu.my", "student", "B", "active", ""),
    ("UM200155", "Dr. Azman Ali", "azman.ali@um.edu.my", "lecturer", "A", "active", ""),
    ("UM190012", "Nurul Izzah", "izzah.n@siswa.um.edu.my", "admin", "B", "active", ""),
    ("UM210451", "Michael Wong", "mwong@siswa.um.edu.my", "student", "C", "under_review",
     "Plagiarism check pending"),
    ("UM200388", "Jason Lee", "jason.lee@siswa.um.edu.my", "student", "C", "graduated",
     "Completed studies"),
    ("UM210214", "Zulhasnan Halim", "zulhasnan.h@siswa.um.edu.my", "student", "A", "active", ""),
    ("UM200318", "Ravi Kumar", "ravi.kumar@um.edu.my", "lecturer", "A", "active", ""),
    ("UM210376", "Farah Amir", "farah.amir@siswa.um.edu.my", "student", "B", "active", ""),
]

# title, marks, topic, description, input format, output format, cases(input, expected, hidden)
REVERSE = ("Reverse a Linked List", 20, "Linked List",
           "Given a singly linked list, reverse it and print the values in the new order.",
           "A single line of space-separated integers in list order.",
           "Print the space-separated values of the reversed list.",
           [("1 2 3", "3 2 1", 0), ("4 0 7", "7 0 4", 0), ("5 5 1", "1 5 5", 0),
            ("9", "9", 1), ("-1 2 -3 4", "4 -3 2 -1", 1)])
BRACKETS = ("Valid Parentheses", 30, "Stack",
            "Decide whether every bracket in the string is closed in the correct order.",
            "One line containing only the characters ()[]{}.", "Print true or false.",
            [("()[]{}", "true", 0), ("(]", "false", 0), ("([{}])", "true", 1),
             ("(((", "false", 1)])
BST = ("BST Traversal", 50, "Tree",
       "Insert the integers into a binary search tree and print its in-order traversal.",
       "A single line of space-separated distinct integers.",
       "The values in in-order, separated by spaces.",
       [("5 3 8", "3 5 8", 0), ("2 1", "1 2", 0), ("10 4 15 2 6", "2 4 6 10 15", 1),
        ("1", "1", 1)])
TOTAL = ("Sum of Numbers", 100, "Basics", "Print the sum of the integers.",
         "A single line of space-separated integers.", "One integer.",
         [("1 2 3", "6", 0), ("10 -4", "6", 0), ("0", "0", 1)])
SORT = ("Sort the Numbers", 100, "Sort", "Print the integers in ascending order.",
        "A single line of space-separated integers.",
        "The sorted values, separated by spaces.",
        [("3 1 2", "1 2 3", 0), ("5 4", "4 5", 0), ("9 9 1", "1 9 9", 1),
         ("-2 -5 0", "-5 -2 0", 1), ("7", "7", 1)])

# code, course, title, minutes, languages, status, released, questions
EXAMS = [
    ("EXM-101", "CSC-210", "Data Structures Midterm", 90, "java,cpp,python", "Active", 0,
     [REVERSE, BRACKETS, BST]),
    ("EXM-102", "CSC-220", "OOP Lab Test 2", 60, "java", "Active", 0, [TOTAL]),
    ("EXM-103", "CSC-305", "Sorting Algorithms Quiz", 45, "python,java,cpp", "Archived", 1,
     [SORT]),
    ("EXM-104", "CSC-210", "Linked List Practical", 60, "java", "Draft", 0, []),
]


def now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=()):
    return get_db().execute(sql, args).fetchall()


def one(sql, args=()):
    return get_db().execute(sql, args).fetchone()


def scalar(sql, args=()):
    row = one(sql, args)
    return row[0] if row else None


def run(sql, args=()):
    db = get_db()
    cursor = db.execute(sql, args)
    db.commit()
    return cursor.lastrowid


def log(user_id, action, tag):
    run("INSERT INTO activity (user_id,action,tag,created_at) VALUES (?,?,?,?)",
        (user_id, action, tag, now()))


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    if db.execute("SELECT 1 FROM users").fetchone():
        return
    for uid, name, email, role, section, status, reason in USERS:
        db.execute(
            "INSERT INTO users (uid,name,email,password_hash,role,section,status,reason,"
            "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (uid, name, email, generate_password_hash(PASSWORDS[role]), role, section,
             status, reason, now()))
    for code, course, title, minutes, languages, status, released, questions in EXAMS:
        exam = db.execute(
            "INSERT INTO exams (code,course,title,duration,languages,status,released,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (code, course, title, minutes, languages, status, released, now())).lastrowid
        for qtitle, marks, topic, description, fin, fout, cases in questions:
            qid = db.execute(
                "INSERT INTO questions (exam_id,title,description,marks,topic,"
                "input_format,output_format) VALUES (?,?,?,?,?,?,?)",
                (exam, qtitle, description, marks, topic, fin, fout)).lastrowid
            for number, (stdin, expected, hidden) in enumerate(cases, 1):
                db.execute(
                    "INSERT INTO test_cases (question_id,title,input,expected,hidden)"
                    " VALUES (?,?,?,?,?)",
                    (qid, f"Case {number}", stdin, expected, hidden))
    _seed_released_submission(db)
    db.commit()


def _seed_released_submission(db):
    """One sample graded submission, so the result screens have something to show."""
    question = db.execute("SELECT id FROM questions WHERE title=?", (SORT[0],)).fetchone()[0]
    student = db.execute("SELECT id FROM users WHERE uid='24001234'").fetchone()[0]
    created = (datetime.now() - timedelta(days=4)).isoformat(sep=" ", timespec="seconds")
    code = "print(*sorted(map(int, input().split())))\n"
    sid = db.execute(
        "INSERT INTO submissions (user_id,question_id,language,files,state,score,passed,"
        "total,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (student, question, "python", json.dumps({"main.py": code}), "Graded", 80, 4, 5,
         created)).lastrowid
    cases = db.execute("SELECT * FROM test_cases WHERE question_id=? ORDER BY id",
                       (question,)).fetchall()
    for number, case in enumerate(cases):
        failed = number == len(cases) - 1
        db.execute(
            "INSERT INTO results (submission_id,test_case_id,hidden,input,expected,"
            "verdict,output,error,exit_code,time_ms) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (sid, case["id"], case["hidden"], case["input"], case["expected"],
             "Wrong Answer" if failed else "Passed",
             "" if failed else case["expected"], "", 0, 12 + number))
