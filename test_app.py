import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
import gapscout as app


class Tests(unittest.TestCase):
    def setUp(self):
        self.rows = app.load("example.csv")
        self.result = app.analyze(self.rows)

    def test_json(self):
        raw = subprocess.check_output([sys.executable, "gapscout.py", "example.csv", "--json"])
        self.assertEqual(json.loads(raw), self.result)

    def test_wrong_header(self):
        with self.assertRaises(ValueError):
            app.load("README.md")

    def test_merge(self):
        self.assertEqual(self.result[0], dict(day="Mon", start="11:00", end="12:30", minutes=90))

    def test_boundary(self):
        self.assertEqual(self.result[1]["minutes"], 60)

    def test_blocked(self):
        self.assertFalse(any(s["day"] == "Wed" for s in self.result))

    def test_clip(self):
        self.assertEqual(app.analyze(self.rows, "11:30", "12:30")[0]["minutes"], 60)

    def test_bad_clock(self):
        with self.assertRaises(ValueError):
            app.minutes("24:01")


class DaysTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "schedule.csv"
        path.write_text("person,day,start,end\nAlex,Mon,09:00,10:00\n", encoding="utf-8")
        self.command = [sys.executable, "gapscout.py", str(path), "--days"]

    def test_days_in_week_order(self):
        output = subprocess.check_output(self.command + ["Wed,Mon"], text=True)
        self.assertEqual([line.split()[0] for line in output.splitlines()], ["Mon", "Wed"])

    def test_repeated_free_day_json(self):
        output = subprocess.check_output(self.command + ["Wed,Wed", "--json"])
        self.assertEqual(json.loads(output), [
            dict(day="Wed", start="09:00", end="18:00", minutes=540)
        ])

    def test_invalid_days(self):
        for value in ("Mon,Foo", "Mon,,Wed", ",Mon", "Wed,", ""):
            with self.subTest(value=value):
                result = subprocess.run(self.command + [value], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("argument --days:", result.stderr)


class SuggestTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "schedule.csv"
        # Monday is free from 09:00 to 11:00 and from 12:00 to 14:00.
        self.path.write_text(
            "person,day,start,end\nAlex,Mon,11:00,12:00\nSam,Mon,14:00,18:00\n"
            "Alex,Tue,09:00,18:00\n", encoding="utf-8")

    def run_app(self, *args):
        return subprocess.run([sys.executable, "gapscout.py", str(self.path), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def starts(self, *args):
        report = json.loads(self.run_app("--json", "--suggest", *args).stdout)
        return [(s["start"], s["distance"]) for s in report]

    def test_clamps_and_breaks_ties_early(self):
        self.assertEqual(self.starts("Mon", "11:00", "60"), [("10:00", 60), ("12:00", 60)])

    def test_nearest_first(self):
        self.assertEqual(self.starts("Mon", "12:30", "60"), [("12:30", 0), ("10:00", 150)])

    def test_length_replaces_minimum(self):
        self.assertEqual(self.starts("Mon", "11:00", "120"), [("12:00", 60), ("09:00", 120)])
        self.assertEqual(self.starts("Mon", "11:00", "121"), [])
        self.assertEqual(self.starts("Mon", "10:45", "15"), [("10:45", 0), ("12:00", 75)])

    def test_no_fit(self):
        self.assertEqual(self.starts("Tue", "11:00", "30"), [])
        self.assertIn("No start fits that day.",
                      self.run_app("--suggest", "Tue", "11:00", "30").stdout)

    def test_invalid_requests(self):
        for request in (("Foo", "11:00", "60"), ("Mon", "25:00", "60"),
                        ("Mon", "11:00", "0"), ("Mon", "11:00", "soon")):
            with self.subTest(request=request):
                result = self.run_app("--suggest", *request)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.run_app("--days", "Mon", "--suggest", "Mon", "11:00", "60").returncode, 2)
