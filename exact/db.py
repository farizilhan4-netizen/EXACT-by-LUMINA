"""SQLite data stores, following D1-D4 of Diagram 0."""
import sqlite3

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
-- D1: User database
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('student','lecturer','admin')),
  active INTEGER NOT NULL DEFAULT 1, failed_logins INTEGER NOT NULL DEFAULT 0);
-- D2: Examination database
CREATE TABLE IF NOT EXISTS exams (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id),
  title TEXT NOT NULL, description TEXT NOT NULL, marks INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS test_cases (
  id INTEGER PRIMARY KEY, question_id INTEGER NOT NULL REFERENCES questions(id),
  input TEXT NOT NULL, expected TEXT NOT NULL, hidden INTEGER NOT NULL);
-- D3: Submission database
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  question_id INTEGER NOT NULL REFERENCES questions(id),
  language TEXT NOT NULL, code TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Queued',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
-- D4: Result database
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY,
  submission_id INTEGER NOT NULL REFERENCES submissions(id),
  test_case_id INTEGER REFERENCES test_cases(id),
  verdict TEXT NOT NULL, output TEXT, error TEXT, time_ms INTEGER);
"""

DEMO_USERS = [
    ("Aina Rahman", "student@demo.test", "Student@123", "student"),
    ("Dr. Sarah Amina", "lecturer@demo.test", "Lecturer@123", "lecturer"),
    ("System Admin", "admin@demo.test", "Admin@123", "admin"),
]

QUESTIONS = [
    ("Reverse a List",
     "Read one line of space separated integers. Print them in reverse order, "
     "separated by spaces.", 20,
     [("1 2 3", "3 2 1", 0), ("4 0 7", "7 0 4", 0),
      ("5", "5", 1), ("-1 2 -3 4", "4 -3 2 -1", 1)]),
    ("Sum of Numbers",
     "Read one line of space separated integers. Print their sum.", 30,
     [("1 2 3", "6", 0), ("10 -4", "6", 0), ("0", "0", 1),
      ("100 200 300 400", "1000", 1)]),
]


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


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM users").fetchone():
        for name, email, password, role in DEMO_USERS:
            db.execute(
                "INSERT INTO users (name,email,password_hash,role) VALUES (?,?,?,?)",
                (name, email, generate_password_hash(password), role))
        exam = db.execute("INSERT INTO exams (code,title) VALUES (?,?)",
                          ("EXM-101", "Data Structures Midterm")).lastrowid
        for title, description, marks, cases in QUESTIONS:
            qid = db.execute(
                "INSERT INTO questions (exam_id,title,description,marks) VALUES (?,?,?,?)",
                (exam, title, description, marks)).lastrowid
            db.executemany(
                "INSERT INTO test_cases (question_id,input,expected,hidden) VALUES (?,?,?,?)",
                [(qid, *case) for case in cases])
    db.commit()
