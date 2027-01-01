# EXACT by LUMINA
Web code editor for programming exams. Working prototype built with Flask and SQLite.

## Working modules (Diagram 0)
| Process | Module | Status |
|---|---|---|
| 1 | User Management: login, roles, lockout, add/suspend users | Working |
| 2 | Examination Management | Not built yet (one sample exam is preloaded) |
| 3 | Code Submission: editor, file upload, history | Working |
| 4 | Code Execution and Auto Marking: Python, Java, C++ | Working (local runner) |
| 5 | Result Management: reports, release of grades | Not built yet (score shows on submission) |

## Run it
Needs Python 3.10+. For C++ install g++ (MinGW on Windows); for Java install a JDK.

    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python run.py

Open http://127.0.0.1:5000

## Demo accounts
| Role | Email | Password |
|---|---|---|
| Student | student@demo.test | Student@123 |
| Lecturer | lecturer@demo.test | Lecturer@123 |
| Admin | admin@demo.test | Admin@123 |

## Test it

    python -m unittest discover -s tests -v

## Branches
- `main`: stable version for submission
- `develop`: integration branch
- `feature/user-management`, `feature/code-submission`, `feature/auto-marking`

## Security limitation
Submitted code runs directly on the host with time and output limits only. It can
read files (including the database) and use the network. Run this on your own
computer for demos, with trusted code only. Do not put it online until execution
moves into a Docker sandbox. Memory is capped for Java only.
