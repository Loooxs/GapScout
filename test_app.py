import csv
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


class CsvTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "schedule.csv"
        path.write_text(
            "person,day,start,end\nAlex,Mon,09:00,10:00\nSam,Mon,12:00,17:30\n",
            encoding="utf-8",
        )
        self.path = str(path)

    def run_app(self, *flags):
        return subprocess.run([sys.executable, "gapscout.py", self.path, *flags],
                              capture_output=True, text=True)

    def test_round_trip(self):
        result = self.run_app("--csv")
        self.assertEqual(result.returncode, 0, result.stderr)
        header, *rows = csv.reader(result.stdout.splitlines())
        self.assertEqual(header, ["day", "start", "end", "minutes"])
        self.assertEqual(rows[0], ["Mon", "10:00", "12:00", "120"])
        slots = [dict(zip(header, row)) | {"minutes": int(row[3])} for row in rows]
        self.assertEqual(slots, app.analyze(app.load(self.path)))

    def test_empty_result_keeps_header(self):
        result = self.run_app("--csv", "--minimum", "600")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "day,start,end,minutes\n")

    def test_days_filter(self):
        result = self.run_app("--csv", "--days", "Tue")
        self.assertEqual(result.stdout, "day,start,end,minutes\nTue,09:00,18:00,540\n")

    def test_rejects_json(self):
        for flags in (("--csv", "--json"), ("--json", "--csv")):
            with self.subTest(flags=flags):
                result = self.run_app(*flags)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("not allowed with argument", result.stderr)
