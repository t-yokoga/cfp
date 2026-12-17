import re
from datetime import UTC, date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from dateutil.parser import parse
from dateutil.tz import datetime_exists, datetime_ambiguous

from .config import ENUMS

ZONES = {item["label"].upper(): item for item in ENUMS["tz_labels"]}
ALIASES = {"ANYWHERE ON EARTH": "AOE", "PST": "PT", "PDT": "PT",
           "EST": "ET", "EDT": "ET", "CEST": "CET"}


def zone(label):
    name = label.strip().upper()
    if match := re.fullmatch(r"(?:UTC|GMT)\s*([+-]\d{1,2})(?::([0-5]\d))?", name):
        hours, minutes = match.groups()
        offset = timedelta(hours=abs(int(hours)), minutes=int(minutes or 0))
        return timezone(-offset if hours.startswith("-") else offset)
    item = ZONES.get(ALIASES.get(name, name))
    if not item:
        raise ValueError(f"Unknown timezone: {label}")
    if "iana" in item:
        return ZoneInfo(item["iana"])
    return datetime.strptime(item["offset"], "%z").tzinfo


def deadline(day: date, clock: str | None, label: str | None):
    raw = clock.strip() if clock else "23:59:59"
    if raw in ("23:59", "24:00"):
        raw = "23:59:59"
    if re.fullmatch(r"\d{1,2}:\d{2}\s*[AP]M", raw, re.I):
        raw = datetime.strptime(raw.replace(" ", ""), "%I:%M%p").strftime("%H:%M")
        if raw == "23:59":
            raw += ":59"
    instant = datetime.combine(day, time.fromisoformat(raw), zone(label or "AoE"))
    if not datetime_exists(instant) or datetime_ambiguous(instant):
        # SPEC-QUESTION: DST 切替時の欠落・重複時刻は確定を保留する。
        raise ValueError("Unresolved local time")
    return dict(value=instant.isoformat(), precision="datetime", tz_label=label or "AoE",
                time_assumed=clock is None, tz_assumed=label is None)


def utc(value: date | datetime):
    if not isinstance(value, datetime):
        value = datetime.combine(value, time(23, 59, 59), zone("AoE"))
    if value.utcoffset() is None:
        raise ValueError("Missing timezone")
    return value.astimezone(UTC)


def parse_day(text: str, year: int, conference=None, *, previous=None, following=None):
    text = re.sub(r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*,?\s+", "", text.strip(), flags=re.I)
    if not re.fullmatch(r"\d{4}-\d\d-\d\d|(?:[A-Za-z]+ +\d{1,2}|\d{1,2} +[A-Za-z]+)(?:,? +\d{4})?", text):
        raise ValueError("Incomplete or unsupported date")
    if re.search(r"\b\d{4}\b", text):
        return parse(text).date()
    base = parse(text, default=datetime(2000, 1, 1)).date()
    candidates = []
    for candidate_year in (year - 1, year):
        try:
            day = base.replace(year=candidate_year)
        except ValueError:
            continue  # February 29
        if conference:
            if day < conference:
                candidates.append(day)
        elif (not previous or previous <= day) and (not following or day <= following):
            candidates.append(day)
    if candidates and (conference or (len(candidates) == 1 and (previous or following))):
        return candidates[-1]
    raise ValueError("YEAR_AMBIGUOUS")


def parse_range(text: str, year: int):
    left, right = re.split(r"(?<!\d{4})\s*[–—-]\s*(?!\d{2}-)", text.strip(), maxsplit=1)
    left, right = [re.sub(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+", "", part)
                   for part in (left, right)]
    if left.isdigit():
        left += " " + re.search(r"[A-Za-z]+", right)[0]
    if re.fullmatch(r"\d{1,2}(?:,? +\d{4})?", right):
        right = re.search(r"[A-Za-z]+", left)[0] + " " + right
    def endpoint(part):
        return parse_day(part if re.search(r"\d{4}", part) else f"{part} {year}", year)
    start, end = endpoint(left), endpoint(right)
    if end < start:
        raise ValueError("Reversed date range")
    return start, end
