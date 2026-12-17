import re
from datetime import date, datetime

from ..timeutil import parse_day, parse_range, deadline, utc
from . import researchr

MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
DATE = re.compile(rf"\b(?:20\d\d-\d\d-\d\d|(?:{MONTH} +\d{{1,2}}|\d{{1,2}} +{MONTH})(?:,? +20\d\d)?)\b", re.I)
RANGE = re.compile(rf"(?:{MONTH} +\d{{1,2}} *[-–—] *\d{{1,2}}|\d{{1,2}} *[-–—] *(?:[a-z]{{3}} )?\d{{1,2}} +{MONTH})(?:,? +20\d\d)?", re.I)
CLOCK = re.compile(r"\b\d{1,2}:\d\d(?::\d\d)?(?: *[ap]m)?\b", re.I)
TZ = re.compile(r"\b(?:Anywhere on Earth|AoE|(?:UTC|GMT) *[+-]\d{1,2}(?::\d\d)?|UTC|P[SD]?T|E[SD]?T|CES?T|JST)\b", re.I)
LABELS = {
    "abstract": r"abstract (registration|submission|deadline)",
    "notification": r"notification|acceptance",
    "paper": r"(full )?paper submission|submission deadline|paper deadline",
    "conference_dates": r"conference|main event|symposium dates",
}


def rows(lines, track, cycle):
    column = None
    joint = track and any(line.count("|") >= 2 and track.casefold() in line.casefold()
                          and not DATE.search(line) for line in lines)
    for_target = track and any(track.casefold() in line.casefold() and DATE.search(line)
                               and re.search("submission|notification", line, re.I) for line in lines)
    for line in lines:
        cells = [s.strip() for s in line.split("|")]
        if cycle and cycle.casefold() not in line.casefold():
            continue
        if track and len(cells) > 2:
            matches = [i for i, cell in enumerate(cells) if track.casefold() in cell.casefold()]
            if matches and not DATE.search(line):
                column = matches[0]
                continue
            if column is not None:
                if column < len(cells):
                    label = cells[0]
                    if label.casefold() == "submission":
                        label = "Paper submission"
                    yield label + ": " + cells[column], line
                continue
            if not matches:
                continue
        if track and (joint or for_target) and not re.search(LABELS["conference_dates"], line, re.I):
            if joint or track.casefold() not in line.casefold():
                continue
        yield line, line


def first(pattern, text):
    match = pattern.search(text)
    return match[0] if match else None


def parse(text, series, year, cycle, url):
    lines = text.splitlines()
    specialized = series.platform == "researchr" and any(line.count("|") == 2 for line in lines)
    source = "researchr" if specialized else "generic"
    reader = researchr.rows if specialized else rows
    default_zone = next((first(TZ, line) for line in lines if not DATE.search(line)
                         and re.search("deadline|dates|time zone", line, re.I) and TZ.search(line)), None)
    values, warnings, pending = {}, [], []
    for line, evidence in reader(lines, series.track_hint, cycle):
        if re.search("rebuttal|camera.ready|artifact|workshop|poster", line, re.I):
            continue
        info = dict(source=source, evidence=evidence[:200], source_url=url)
        if match := re.match(r"(?:place|venue|location)\s*[:|]\s*(.+)", line, re.I):
            values["place"] = dict(info, value=match[1])
            continue
        field = next((k for k, pattern in LABELS.items() if re.search(pattern, line, re.I)), None)
        if not field:
            continue
        clean = re.sub(r"~~.*?~~", "", line)
        if field == "conference_dates":
            span = first(RANGE, clean)
            if span:
                try:
                    start, end = parse_range(span, year)
                    values[field] = dict(info, start=str(start), end=str(end))
                except ValueError:
                    warnings.append(["YEAR_AMBIGUOUS", field])
            continue
        dates = DATE.findall(clean)
        if len(dates) > 1:
            warnings.append(["AMBIGUOUS_TRACK", "deadlines." + field])
        elif dates:
            pending.append((field, dates[0], clean, line, info))

    conference = date.fromisoformat(values["conference_dates"]["start"]) if "conference_dates" in values else None
    anchors = {}
    for index, (_, raw, *_) in enumerate(pending):
        if re.search(r"20\d\d", raw):
            try:
                anchors[index] = parse_day(raw, year)
            except ValueError:
                pass
    for i, (field, raw, clean, line, info) in enumerate(pending):
        key = "deadlines." + field
        before = next((anchors[j] for j in reversed(anchors) if j < i), None)
        after = next((anchors[j] for j in anchors if j > i), None)
        try:
            day = parse_day(raw, year, conference, previous=before, following=after)
            if field == "notification":
                value = dict(info, value=str(day), precision="date")
            else:
                clock = first(CLOCK, clean)
                zone = first(TZ, clean) or default_zone
                value = dict(info, **deadline(day, clock, zone))
                value["_extended"] = bool(re.search("~~|extended|new deadline", line, re.I))
                old = re.search(r"~~(.*?)~~", line)
                if old and (old_day := first(DATE, old[1])):
                    try:
                        previous = parse_day(old_day, year, conference, following=day)
                        value["_old"] = deadline(previous, first(CLOCK, old[1]) or clock,
                                                 first(TZ, old[1]) or zone)["value"]
                    except ValueError:
                        pass
        except ValueError:
            warnings.append(["YEAR_AMBIGUOUS", key])
            continue
        if key in values and comparable(values[key]) != comparable(value):
            warnings.append(["AMBIGUOUS_TRACK", key])
        else:
            values[key] = value
    for _, key in warnings:
        values.pop(key, None)
    if specialized:
        # Only consider prose outside researchr tables for the fallback.
        prose = "\n".join(line for line in lines if "|" not in line)
        if prose:
            extra, issues = parse(prose, series, year, cycle, url)
            for key, value in extra.items():
                if not any(field == key for _, field in warnings):
                    values.setdefault(key, value)
            warnings.extend(issue for issue in issues if issue[1] not in values)
    return values, warnings


def comparable(item):
    if not item:
        return None
    if item.get("precision") == "datetime":
        return utc(datetime.fromisoformat(item["value"]))
    if "start" in item:
        return item["start"], item["end"]
    return item["value"]


def choose(items):
    def detail(item):
        return sum(item.get(k, False) for k in ("time_assumed", "tz_assumed"))
    best = min(items, key=detail)
    if all(comparable(item) == comparable(best) for item in items):
        return best
    if best.get("precision") == "datetime":
        if all(item["value"][:10] == best["value"][:10] and
               (detail(item) > detail(best) or comparable(item) == comparable(best)) for item in items):
            return best
        latest = max(items, key=comparable)
        if latest.get("_extended"):
            return latest
    return None
