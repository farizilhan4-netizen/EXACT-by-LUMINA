"""Process 4: Code Execution and Automated Marking.

PROTOTYPE ONLY: code runs as a local process with time and output limits.
This is NOT a security sandbox. The planned Docker sandbox replaces run_process.
"""
import json
import os
import re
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
MAIN_FILES = {"java": "Main.java", "cpp": "main.cpp", "python": "main.py"}
SAFE_PATH = re.compile(r"^(?:[A-Za-z_]\w*/){0,8}[A-Za-z_]\w*\.(java|cpp|h|hpp|py)$")


def check_files(files):
    """Reject anything that could write outside the temporary folder."""
    return (isinstance(files, dict) and 0 < len(files) <= 20
            and all(isinstance(k, str) and SAFE_PATH.match(k) and isinstance(v, str)
                    for k, v in files.items())
            and 0 < len("".join(files.values()).strip())
            and sum(map(len, files.values())) <= 100_000)


def toolchain():
    def version(command):
        path = shutil.which(command)
        if not path:
            return None
        done = subprocess.run([path, "--version"], capture_output=True, text=True)
        return (done.stdout or done.stderr).splitlines()[0]
    return {"java": version("javac"), "cpp": version("g++"),
            "python": "Python " + sys.version.split()[0]}


def run_process(command, cwd, stdin_text, timeout):
    """Return (exit_code or None on timeout, stdout, stderr, milliseconds)."""
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "JAVA_HOME")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, \
            tempfile.TemporaryFile() as inp:
        inp.write(stdin_text.encode())
        inp.seek(0)
        start = time.monotonic()
        process = subprocess.Popen(command, cwd=cwd, env=env, stdin=inp,
                                   stdout=out, stderr=err, start_new_session=True)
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


def prepare(language, files, folder):
    """Write the sources and compile. Return (run_command, error)."""
    for name, code in files.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(code)
    if language == "python":
        entry = "main.py" if "main.py" in files else next(iter(files))
        # -I keeps the user's environment out; the path line allows local imports.
        loader = ("import runpy,sys;sys.path.insert(0,sys.argv[1]);"
                  "runpy.run_path(sys.argv[2],run_name='__main__')")
        return [sys.executable, "-I", "-c", loader, folder,
                os.path.join(folder, *entry.split("/"))], None
    if language == "java":
        compiler, runner = shutil.which("javac"), shutil.which("java")
        if not compiler or not runner:
            return None, "Java (JDK) is not installed on the server."
        sources = [n for n in files if n.endswith(".java")]
        mains = [n for n in sources if re.search(r"static\s+void\s+main", files[n])]
        if not mains:
            return None, "error: no main method found"
        main = next((n for n in mains if n.endswith("Main.java")), mains[0])
        package = re.search(r"^\s*package\s+([\w.]+)\s*;", files[main], re.M)
        name = main.rsplit("/", 1)[-1][:-5]
        if package:
            name = f"{package.group(1)}.{name}"
        build = [compiler, "-encoding", "utf-8", "-d", "out", *sources]
        command = [runner, "-Xmx256m", "-cp", os.path.join(folder, "out"), name]
    else:
        compiler = shutil.which("g++")
        if not compiler:
            return None, "g++ is not installed on the server."
        binary = os.path.join(folder, "main.exe")
        build = [compiler, "-std=c++17", *[n for n in files if n.endswith(".cpp")],
                 "-o", binary]
        command = [binary]
    status, _, errors, _ = run_process(build, folder, "", COMPILE_LIMIT)
    if status != 0:
        return None, errors or "Compilation timed out."
    return command, None


def normalise(text):
    return [line.rstrip() for line in text.strip().splitlines()]


def run_cases(language, files, cases):
    """Return (compile_error, rows) for the given test cases."""
    rows = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        command, error = prepare(language, files, folder)
        if error:
            return error, rows
        for case in cases:
            code, out, err, ms = run_process(command, folder, case["input"], TIME_LIMIT)
            if code is None:
                verdict = "Time Limit Exceeded"
            elif code != 0:
                verdict = "Runtime Error"
            elif normalise(out) == normalise(case["expected"]):
                verdict = "Passed"
            else:
                verdict = "Wrong Answer"
            rows.append({"case": case, "verdict": verdict, "output": out, "error": err,
                         "exit_code": code, "time_ms": ms})
    return None, rows


def mark(submission_id):
    db = get_db()
    s = db.execute(
        "SELECT s.*, q.marks FROM submissions s JOIN questions q "
        "ON q.id=s.question_id WHERE s.id=?", (submission_id,)).fetchone()
    cases = db.execute(
        "SELECT * FROM test_cases WHERE question_id=? AND draft=0 ORDER BY id",
        (s["question_id"],)).fetchall()
    error, rows = run_cases(s["language"], json.loads(s["files"]), cases)
    db.execute("DELETE FROM results WHERE submission_id=?", (submission_id,))
    passed, earned, score = 0, 0, 0
    if error:
        state = "Compilation Error"
        db.execute("INSERT INTO results (submission_id,verdict,error,time_ms) "
                   "VALUES (?,?,?,0)", (submission_id, state, error))
    else:
        state = "Graded"
        for row in rows:
            case = row["case"]
            if row["verdict"] == "Passed":
                passed += 1
                earned += case["weight"]
            db.execute(
                "INSERT INTO results (submission_id,test_case_id,hidden,input,expected,"
                "verdict,output,error,exit_code,time_ms) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (submission_id, case["id"], case["hidden"], case["input"],
                 case["expected"], row["verdict"], row["output"], row["error"],
                 row["exit_code"], row["time_ms"]))
        weights = sum(c["weight"] for c in cases)
        score = round(s["marks"] * earned / weights) if weights else 0
    db.execute("UPDATE submissions SET state=?,score=?,passed=?,total=? WHERE id=?",
               (state, score, passed, len(cases), submission_id))
    db.commit()
