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


class HoursTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hours = Path(directory.name) / "hours.json"
        self.schedule = Path(directory.name) / "schedule.csv"
        self.schedule.write_text(
            "person,day,start,end\nAlex,Sat,09:00,11:00\nAlex,Sun,10:00,11:00\n",
            encoding="utf-8")

    def run_app(self, hours, *args):
        self.hours.write_text(hours, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "gapscout.py", str(self.schedule), "--hours", str(self.hours), *args],
            capture_output=True, text=True, encoding="utf-8")

    def test_short_saturday_and_closed_sunday(self):
        slots = json.loads(self.run_app('{"Sat": ["10:00", "13:00"], "Sun": null}', "--json").stdout)
        by_day = {s["day"]: (s["start"], s["end"]) for s in slots}
        self.assertEqual(by_day["Sat"], ("11:00", "13:00"))
        self.assertNotIn("Sun", by_day)
        self.assertEqual(by_day["Mon"], ("09:00", "18:00"))

    def test_other_days_use_global_bounds(self):
        result = self.run_app('{"Sun": null}', "--json", "--start", "08:00", "--end", "12:00")
        self.assertEqual(json.loads(result.stdout)[0],
                         dict(day="Mon", start="08:00", end="12:00", minutes=240))

    def test_hours_can_be_longer_than_global_bounds(self):
        slots = json.loads(self.run_app('{"Mon": ["00:00", "24:00"]}', "--json").stdout)
        self.assertEqual((slots[0]["start"], slots[0]["end"]), ("00:00", "24:00"))

    def test_invalid_hours(self):
        for text in ('{"Foo": null}', '{"Sat": ["13:00", "10:00"]}', '{"Sat": ["10:00"]}',
                     '{"Sat": [10, 13]}', '{"Sat": "10:00"}', '{"Sat": ["9:00", "10:00"]}',
                     "[]", "{"):
            with self.subTest(text=text):
                result = self.run_app(text)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)
