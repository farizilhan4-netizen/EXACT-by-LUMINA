"""Process 4: Code Execution and Automated Marking.

PROTOTYPE ONLY: code runs as a local process with time and output limits.
This is NOT a security sandbox. The planned Docker sandbox replaces run_process.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from .db import get_db

TIME_LIMIT = 5
COMPILE_LIMIT = 30
OUTPUT_LIMIT = 64 * 1024


def run_process(command, cwd, stdin_text, timeout):
    """Return (exit_code or None on timeout, stdout, stderr, milliseconds)."""
    # Keep secrets in the server's environment away from submitted code.
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "JAVA_HOME")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, \
            tempfile.TemporaryFile() as inp:
        inp.write(stdin_text.encode())
        inp.seek(0)
        start = time.monotonic()
        process = subprocess.Popen(command, cwd=cwd, env=env, stdin=inp,
                                   stdout=out, stderr=err,
                                   start_new_session=True)
        code = None
        while time.monotonic() - start < timeout:
            code = process.poll()
            too_big = max(os.fstat(out.fileno()).st_size,
                          os.fstat(err.fileno()).st_size) > OUTPUT_LIMIT
            if code is not None or too_big:
                if too_big:
                    code = -1
                break
            time.sleep(0.01)
        elapsed = int((time.monotonic() - start) * 1000)
        if os.name == "posix":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        else:
            process.kill()
        process.wait()
        texts = []
        for stream in (out, err):
            stream.seek(0)
            texts.append(stream.read(OUTPUT_LIMIT).decode(errors="replace"))
    return code, texts[0], texts[1], elapsed


def prepare(language, code, folder):
    """Write the source, compile if needed. Return (run_command, error)."""
    names = {"python": "main.py", "java": "Main.java", "cpp": "main.cpp"}
    source = os.path.join(folder, names[language])
    with open(source, "w", encoding="utf-8") as handle:
        handle.write(code)
    if language == "python":
        return [sys.executable, "-I", source], None
    if language == "java":
        compiler, runner = shutil.which("javac"), shutil.which("java")
        if not compiler or not runner:
            return None, "Java (JDK) is not installed on the server."
        build = [compiler, "-encoding", "utf-8", "Main.java"]
        run = [runner, "-Xmx256m", "-cp", folder, "Main"]
    else:
        compiler = shutil.which("g++")
        if not compiler:
            return None, "g++ is not installed on the server."
        binary = os.path.join(folder, "main.exe")
        build = [compiler, "-std=c++17", "main.cpp", "-o", binary]
        run = [binary]
    status, _, errors, _ = run_process(build, folder, "", COMPILE_LIMIT)
    if status != 0:
        return None, errors or "Compilation timed out."
    return run, None


def normalise(text):
    return [line.rstrip() for line in text.strip().splitlines()]


def mark(submission_id):
    db = get_db()
    s = db.execute(
        "SELECT s.*, q.marks FROM submissions s JOIN questions q "
        "ON q.id=s.question_id WHERE s.id=?", (submission_id,)).fetchone()
    cases = db.execute("SELECT * FROM test_cases WHERE question_id=? ORDER BY id",
                       (s["question_id"],)).fetchall()
    rows, passed = [], 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        command, error = prepare(s["language"], s["code"], folder)
        if error:
            rows.append((submission_id, None, "Compilation Error", None, error, 0))
            status = f"Compilation Error: 0 / {s['marks']}"
        else:
            for case in cases:
                code, out, err, ms = run_process(command, folder, case["input"],
                                                 TIME_LIMIT)
                if code is None:
                    verdict = "Time Limit Exceeded"
                elif code != 0:
                    verdict = "Runtime Error"
                elif normalise(out) == normalise(case["expected"]):
                    verdict = "Passed"
                    passed += 1
                else:
                    verdict = "Wrong Answer"
                rows.append((submission_id, case["id"], verdict, out, err, ms))
            score = round(s["marks"] * passed / len(cases)) if cases else 0
            status = f"{passed}/{len(cases)} tests passed: {score} / {s['marks']}"
    db.executemany(
        "INSERT INTO results (submission_id,test_case_id,verdict,output,error,time_ms)"
        " VALUES (?,?,?,?,?,?)", rows)
    db.execute("UPDATE submissions SET status=? WHERE id=?", (status, submission_id))
    db.commit()
