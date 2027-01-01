# EXACT by LUMINA
Web code editor for programming exams. Working prototype (Flask + SQLite) following the Figma design.

## Modules (Diagram 0)
| Process | Module | What works |
|---|---|---|
| 1 | User Management | Role login, lockout, users, permissions view, restore |
| 2 | Examination Management | Create exam, question bank, test-case builder |
| 3 | Code Submission | Multi-file editor, upload, sample runs, exam timer |
| 4 | Execution and Auto Marking | Java, C++, Python with public and hidden tests |
| 5 | Result Management | Release, feedback, logs, analytics, CSV/JSON/print export |
| D1-D4 | Data stores | Table views |

Not built: AI test-case suggestion, Docker sandbox, UM SSO, password self-reset.

## Run it
Needs Python 3.10+. C++ needs g++ (MinGW on Windows); Java needs a JDK.

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt    # Mac: .venv/bin/python
    .venv\Scripts\python run.py

Open http://127.0.0.1:5000

## Demo accounts (pick the matching tab)
| Role | Email | Password |
|---|---|---|
| Student | student@um.edu.my | Student@123 |
| Lecturer | lecturer@um.edu.my | Lecturer@123 |
| System Admin | admin@um.edu.my | Admin@123 |

All names and records are made-up demo data.

## Test it

    python -m unittest discover -s tests -v

## Security limitation
Submitted code runs directly on your computer with time and output limits only.
It can read files and use the network. Demo locally with trusted code only, and do
not host it online until execution runs in a Docker sandbox.
