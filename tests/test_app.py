import json
import os
import re
import shutil
import tempfile
import unittest

from exact import create_app
from exact.db import PASSWORDS

SOLUTIONS = {
    "python": {"main.py": "print(*input().split()[::-1])"},
    "cpp": {"main.cpp": "#include <iostream>\n#include <vector>\nusing namespace std;\n"
            "int main(){vector<int>v;int x;while(cin>>x)v.push_back(x);"
            "for(int i=v.size()-1;i>=0;i--)cout<<v[i]<<' ';}"},
    "java": {"com/exact/exam/Main.java":
             "package com.exact.exam;\nimport java.util.*;\npublic class Main{"
             "public static void main(String[] a){List<String> v=Arrays.asList("
             "new Scanner(System.in).nextLine().split(\" \"));Helper.flip(v);"
             "System.out.println(String.join(\" \",v));}}",
             "com/exact/exam/Helper.java":
             "package com.exact.exam;\nimport java.util.*;\nclass Helper{"
             "static void flip(List<String> v){Collections.reverse(v);}}"},
}


class AppTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test",
                               "DATABASE": os.path.join(self.folder.name, "t.db")})
        self.client = self.app.test_client()

    def tearDown(self):
        self.folder.cleanup()

    def post(self, url, data=None):
        with self.client.session_transaction() as s:
            s["csrf"] = "t"
        return self.client.post(url, data={**(data or {}), "csrf": "t"},
                                follow_redirects=True)

    def text(self, url):
        return self.client.get(url).get_data(as_text=True)

    def login(self, role, password=None):
        return self.post("/login", {"role": role, "email": f"{role}@um.edu.my",
                                    "password": password or PASSWORDS[role]})

    def submit(self, language, files, question=1):
        self.post("/exams/1")  # begin the exam
        return self.post(f"/questions/{question}/submit",
                         {"language": language, "files": json.dumps(files)})

    def test_every_page_loads(self):
        pages = {
            "student": ["/student", "/exams/1", "/results", "/results/3", "/profile",
                        "/submissions/1", "/submissions/1/tests",
                        "/submissions/1/tests/1", "/submissions/1/code", "/db/d3"],
            "lecturer": ["/lecturer/", "/lecturer/exams", "/lecturer/exams/new",
                         "/lecturer/questions", "/lecturer/questions/1",
                         "/lecturer/test-cases", "/results", "/results?exam=3",
                         "/results/3/export?format=csv&scope=scores",
                         "/results/3/export?format=json&scope=runtime",
                         "/results/3/export?format=pdf&scope=scores&scope=distribution",
                         "/db/d2", "/db/d2.csv", "/db/d3", "/db/d4"],
            "admin": ["/admin", "/admin/users", "/admin/users/new", "/admin/users/1",
                      "/admin/permissions", "/admin/settings", "/profile",
                      "/db/d1", "/db/d2", "/db/d3", "/db/d4"],
        }
        self.assertEqual(self.client.get("/login").status_code, 200)
        for role, urls in pages.items():
            self.login(role)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200, f"{role} {url}")

    def test_roles(self):
        self.login("student")
        for url in ("/admin", "/lecturer/", "/db/d1", "/db/d4"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_wrong_role_tab_and_lockout(self):
        page = self.post("/login", {"role": "admin", "email": "student@um.edu.my",
                                    "password": "Student@123"})
        self.assertIn("Invalid email", page.get_data(as_text=True))
        for _ in range(5):
            self.login("student", "wrong")
        self.assertIn("Invalid email", self.login("student").get_data(as_text=True))

    def test_post_without_csrf_rejected(self):
        self.assertEqual(self.client.post("/login", data={}).status_code, 400)

    def check_language(self, language):
        self.login("student")
        page = self.submit(language, SOLUTIONS[language]).get_data(as_text=True)
        self.assertIn("Submission Confirmed", page)
        self.login("lecturer")
        self.assertIn("5 of 5 tests passed", self.text("/submissions/2"))

    def test_python(self):
        self.check_language("python")

    @unittest.skipUnless(shutil.which("g++"), "g++ not installed")
    def test_cpp(self):
        self.check_language("cpp")

    @unittest.skipUnless(shutil.which("javac"), "JDK not installed")
    def test_java(self):
        self.check_language("java")

    def test_results_locked_until_release(self):
        self.login("student")
        self.submit("python", SOLUTIONS["python"])
        self.assertIn("Not Yet Released", self.text("/results/1"))
        self.assertEqual(self.client.get("/submissions/2/tests").status_code, 302)
        self.login("lecturer")
        self.post("/results/1/release")
        self.login("student")
        self.assertIn("Test-case breakdown", self.text("/submissions/2/tests"))

    def test_hidden_cases_stay_hidden(self):
        self.login("student")
        self.submit("python", {"main.py": "raise Exception(input())"})
        self.login("lecturer")
        self.post("/results/1/release")
        self.login("student")
        pages = self.text("/submissions/2/tests") + self.text("/results/1")
        ids = re.findall(r"/submissions/2/tests/(\d+)",
                         self.text("/submissions/2/tests"))
        pages += "".join(self.text(f"/submissions/2/tests/{i}") for i in ids)
        self.assertNotIn("-1 2 -3 4", pages)

    def test_unsafe_file_name_rejected(self):
        self.login("student")
        page = self.submit("python", {"../escape.py": "print(1)"})
        self.assertIn("Write or upload", page.get_data(as_text=True))

    def test_time_limit_on_exam(self):
        self.login("student")
        self.post("/exams/1")
        with self.app.app_context():
            from exact.db import run
            run("UPDATE attempts SET started_at=0")
        page = self.post("/questions/1/submit",
                         {"language": "python", "files": '{"main.py":"print(1)"}'})
        self.assertIn("Time is up", page.get_data(as_text=True))

    def test_lecturer_creates_exam(self):
        self.login("lecturer")
        page = self.post("/lecturer/exams/new", {
            "course": "CSC-999", "title": "New Quiz", "duration": "30",
            "languages": "python", "q_title": "Echo", "q_desc": "Echo the input",
            "q_marks": "10", "q_in": "a", "q_out": "a", "q_hidden_in": "b",
            "q_hidden_out": "b"})
        self.assertIn("New Quiz", page.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
