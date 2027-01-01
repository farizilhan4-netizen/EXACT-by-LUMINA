import os
import re
import shutil
import tempfile
import unittest

from exact import create_app

SOLUTIONS = {
    "python": "print(*input().split()[::-1])",
    "cpp": ("#include <iostream>\n#include <vector>\nusing namespace std;\n"
            "int main(){vector<int>v;int x;while(cin>>x)v.push_back(x);"
            "for(int i=v.size()-1;i>=0;i--)cout<<v[i]<<' ';}"),
    "java": ("import java.util.*;\npublic class Main{public static void main(String[] a){"
             "List<String> v=Arrays.asList(new Scanner(System.in).nextLine().split(\" \"));"
             "Collections.reverse(v);System.out.println(String.join(\" \",v));}}"),
}


class AppTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test",
                               "DATABASE": os.path.join(self.folder.name, "t.db")})
        self.client = self.app.test_client()

    def tearDown(self):
        self.folder.cleanup()

    def post(self, url, data, client=None):
        client = client or self.client
        with client.session_transaction() as s:
            s["csrf"] = "t"
        return client.post(url, data={**data, "csrf": "t"}, follow_redirects=True)

    def login(self, role, password=None):
        return self.post("/login", {"email": f"{role}@demo.test",
                                    "password": password or f"{role.title()}@123"})

    def submit(self, language, code):
        return self.post("/questions/1", {"language": language, "code": code}).get_data(as_text=True)

    def test_login_required_and_roles(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.login("student")
        self.assertEqual(self.client.get("/admin/users").status_code, 403)

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            self.login("student", "wrong")
        self.assertIn("Invalid email", self.login("student").get_data(as_text=True))

    def test_admin_creates_user(self):
        self.login("admin")
        page = self.post("/admin/users", {"name": "New", "email": "new@demo.test",
                                          "password": "Password1", "role": "student"})
        self.assertIn("new@demo.test", page.get_data(as_text=True))

    def test_post_without_csrf_rejected(self):
        self.assertEqual(self.client.post("/login", data={}).status_code, 400)

    def check_language(self, language):
        self.login("student")
        self.assertIn("4/4 tests passed: 20 / 20", self.submit(language, SOLUTIONS[language]))

    def test_python(self):
        self.check_language("python")

    @unittest.skipUnless(shutil.which("g++"), "g++ not installed")
    def test_cpp(self):
        self.check_language("cpp")

    @unittest.skipUnless(shutil.which("javac"), "JDK not installed")
    def test_java(self):
        self.check_language("java")

    def test_failures(self):
        self.login("student")
        self.assertIn("Wrong Answer", self.submit("python", "print(1)"))
        self.assertIn("Runtime Error", self.submit("python", "1/0"))
        self.assertIn("Time Limit Exceeded", self.submit("python", "while True: pass"))
        self.assertIn("Runtime Error", self.submit("python", "while True: print('x'*1000)"))

    def test_hidden_tests_are_not_shown(self):
        self.login("student")
        page = self.submit("python", "raise Exception(input())")
        self.assertNotIn("-1 2 -3 4", page)

    def test_other_students_cannot_view(self):
        self.login("student")
        self.submit("python", SOLUTIONS["python"])
        self.login("admin")
        self.post("/admin/users", {"name": "B", "email": "b@demo.test",
                                   "password": "Password1", "role": "student"})
        self.post("/login", {"email": "b@demo.test", "password": "Password1"})
        self.assertEqual(self.client.get("/submissions/1").status_code, 403)


if __name__ == "__main__":
    unittest.main()
