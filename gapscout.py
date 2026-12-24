"""Find shared study windows across a weekly timetable."""
import argparse
import re

DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
FIELDS = "person day start end"


def minutes(value):
    if value == "24:00":
        return 1440
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError(f"invalid time {value!r}")
    return int(value[:2]) * 60 + int(value[3:])


def clock(n):
    return f"{n // 60:02}:{n % 60:02}"


def analyze(rows, start="09:00", end="18:00", minimum=60):
    left, right = minutes(start), minutes(end)
    if left >= right or minimum < 1:
        raise ValueError("use a positive duration and increasing day bounds")
    busy = {day: [] for day in DAYS}
    for row in rows:
        day = row["day"]
        a, b = minutes(row["start"]), minutes(row["end"])
        if day not in busy or a >= b:
            raise ValueError(f"invalid meeting {row}")
        if a < right and b > left:
            busy[day].append((max(left, a), min(right, b)))
    slots = []
    for day, intervals in busy.items():
        cursor = left
        for a, b in sorted(intervals) + [(right, right)]:
            if a - cursor >= minimum:
                slots.append(dict(day=day, start=clock(cursor), end=clock(a),
                                  minutes=a - cursor))
            cursor = max(cursor, b)
    return slots


def suggest(rows, day, wanted, length, start="09:00", end="18:00"):
    """Closest start in each gap that fits the meeting, nearest first."""
    if day not in DAYS:
        raise ValueError(f"invalid day {day!r}, choose from {', '.join(DAYS)}")
    target, length = minutes(wanted), int(length)
    options = []
    for slot in analyze(rows, start, end, length):
        if slot["day"] == day:
            latest = minutes(slot["end"]) - length
            begin = min(max(target, minutes(slot["start"])), latest)
            options.append((abs(begin - target), begin))
    return [dict(day=day, start=clock(begin), end=clock(begin + length),
                 minutes=length, distance=distance)
            for distance, begin in sorted(options)]


def parse_days(value):
    selected = set()
    for token in value.split(","):
        day = token.strip()
        if day not in DAYS:
            raise argparse.ArgumentTypeError(f"invalid day {day!r}, choose from {', '.join(DAYS)}")
        selected.add(day)
    return selected


def options(parser):
    parser.add_argument("--start", default="09:00")
    parser.add_argument("--end", default="18:00")
    parser.add_argument("--minimum", type=int, default=60)


def render(slots):
    return "\n".join(
        f"{s['day']}  {s['start']} – {s['end']}  ({s['minutes']} min)"
        for s in slots
    ) or "No shared windows."


def render_suggestions(options):
    return "\n".join(
        f"{s['day']}  {s['start']} – {s['end']}  ({s['distance']} min away)"
        for s in options
    ) or "No start fits that day."


def load(path):
    import csv

    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != FIELDS.split():
            raise ValueError(f"expected header {','.join(FIELDS.split())}")
        rows = []
        for row in reader:
            if None in row or not all(v and v.strip() for v in row.values()):
                raise ValueError(f"missing or extra field near line {reader.line_num}")
            rows.append({k: v.strip() for k, v in row.items()})
        if not rows:
            raise ValueError("no data rows")
        return rows


def main():
    import csv
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--json", action="store_true")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--days", type=parse_days, help="show only selected days, e.g. Mon,Wed")
    view.add_argument("--suggest", nargs=3, metavar=("DAY", "HH:MM", "MINUTES"),
                      help="rank the closest starts for a meeting of this length")
    options(parser)
    args = vars(parser.parse_args())
    path = args.pop("file")
    as_json = args.pop("json")
    days = args.pop("days")
    wanted = args.pop("suggest")
    try:
        rows = load(path)
        if wanted:
            report = suggest(rows, *wanted, args["start"], args["end"])
        else:
            report = analyze(rows, **args)
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    if days is not None:
        report = [slot for slot in report if slot["day"] in days]
    print(json.dumps(report, indent=2) if as_json
          else render_suggestions(report) if wanted else render(report))


if __name__ == "__main__":
    main()
