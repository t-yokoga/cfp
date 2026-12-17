"""Extract event-wide details independently of submission tracks and cycles."""
import re
from datetime import date

from dateutil.parser import parse as parse_date

MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
EDGE = rf"(?:{MONTH} +\d{{1,2}}|\d{{1,2}}(?: +{MONTH})?)"
SPAN = re.compile(
    rf"(?<!\w)(?:(\d{{4}}-\d\d-\d\d)\s*(?:[–—]| to | - )\s*(\d{{4}}-\d\d-\d\d)"
    rf"|({EDGE})(?:,? +(20\d\d))?\s*(?:[-–—]|\b(?:to|through)\b)\s*"
    rf"({EDGE})(?:,? +(20\d\d))?)(?!\w)", re.I
)
WEEKDAY = re.compile(r"\b(?:Mon(?:day)?|Tue(?:sday)?|Wed(?:nesday)?|Thu(?:rsday)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?)[,]? +", re.I)
EVENT = re.compile(r"^(?:(?:main )?conferences?(?: dates?| period)?|main event|symposium dates)\b", re.I)
HOST = re.compile(r"\b(?:will (?:be held|take place)|takes place)\b", re.I)
LOCATION = re.compile(r"^(?:(?:conference )?(venue|location|place)|(?:host(?:ing)? )?(city|country))\s*[:|]\s*(.+)", re.I)
BANNER = re.compile(r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b", re.I)
CITY_COUNTRIES = {"singapore": "Singapore", "hong kong sar china": "China", "hong kong sar": "China"}


def span_dates(match, year):
    iso_start, iso_end, left, left_year, right, right_year = match.groups()
    if iso_start:
        return date.fromisoformat(iso_start), date.fromisoformat(iso_end)
    month_left, month_right = re.search(MONTH, left, re.I), re.search(MONTH, right, re.I)
    if not (month_left or month_right):
        raise ValueError("No month")
    if not month_left:
        left += " " + month_right[0]
    if not month_right:
        right += " " + month_left[0]
    start = parse_date(f"{left} {left_year or right_year or year}").date()
    end = parse_date(f"{right} {right_year or left_year or year}").date()
    return start, end


def parse_event(lines, series, year, url):
    selected = {}

    def offer(key, value, priority, line):
        if key not in selected or priority > selected[key][0]:
            selected[key] = priority, dict(value, source="generic", source_url=url, evidence=line[:200],
                                           _event_priority=priority)

    def geography(value, priority, line, allow_single=False):
        parts = [part.strip() for part in value.strip(" ,.|·–—").split(" · ", 1)[0].split(",")]
        if any(not re.fullmatch(r"[^\W\d_][^\d:()|.]{0,49}", part) or
               re.search(r"\b(?:conference|dates|deadline|venue|response|period|at)\b", part, re.I) for part in parts):
            return
        if len(parts) >= 2:
            country = "China" if parts[-1].endswith(" SAR China") else parts[-1]
            offer("city", {"value":parts[0]}, priority, line)
            offer("country", {"value":country}, priority, line)
        elif parts[0].casefold() in CITY_COUNTRIES:
            offer("city", {"value":parts[0].split(" SAR", 1)[0]}, priority, line)
            offer("country", {"value":CITY_COUNTRIES[parts[0].casefold()]}, priority, line)
        elif allow_single:
            offer("city", {"value":parts[0]}, priority, line)

    venue = None
    for index, line in enumerate(lines):
        if label := LOCATION.fullmatch(line):
            field, value = (label[1] or label[2]).lower(), label[3].strip()
            if field in ("city", "country"):
                offer(field, {"value":value}, 5, line)
            else:
                offer("place", {"value":value}, 3, line)
                if field == "venue":
                    venue = value, line
                else:
                    geography(value, 2, line, allow_single=True)
            continue
        cells = line.split("|")
        if series.platform == "researchr" and len(cells) == 3 and BANNER.match(cells[0]):
            if not EVENT.fullmatch(cells[2].strip()):
                continue
            line_for_dates = cells[2] + ": " + cells[0]
        else:
            line_for_dates = line
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if EVENT.fullmatch(line.strip()) and SPAN.match(WEEKDAY.sub("", following)):
            line_for_dates = line + ": " + following
            line = line_for_dates
        clean = WEEKDAY.sub("", line_for_dates)
        clean = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", clean, flags=re.I)
        clean = re.sub(r"(?<=\d) of (?=[A-Za-z])", " ", clean, flags=re.I)
        explicit = bool(EVENT.match(clean)) and not re.search(
            r"submission|deadline|notification|registration|camera.ready", clean, re.I)
        announcement = HOST.search(clean) if re.search(
            rf"\b(?:conference|symposium|{re.escape(series.acronym)}|ETAPS)\b", clean, re.I) else None
        banner = bool(BANNER.match(line)) and "|" not in line and series.platform == "researchr"
        match = SPAN.search(clean)
        date_banner = bool(match and (match.start() == 0 or re.fullmatch(
            r"(?:[^\d|]+,\s*|[^\n]+ · )", clean[:match.start()])) and
            not re.search(r"due|deadline|submission|registration|rebuttal|response|notification|camera.ready|workshop",
                          clean[:match.start()], re.I) and
            (match[2] or match[4] or match[6]) and
            (match.start() > 0 or match.end() < len(clean) or "," in following))
        if match and (explicit or announcement or banner or date_banner):
            try:
                start, end = span_dates(match, year)
            except ValueError:
                continue
            if start.year != year or end < start or (end - start).days > 21:
                continue
            if explicit:
                priority = 6 if re.match(r"main (?:conference|event)", clean, re.I) else 5
            else:
                priority = 4 if announcement else 3 if banner else 1
            offer("conference_dates", dict(start=str(start), end=str(end)), priority, line)
            tail = clean[match.end():].strip(" ,.|·–—-")
            if " | " in tail:
                tail = tail.split(" | ", 1)[0]
            if tail.lower().startswith("in "):
                tail = tail[3:].split(", as ", 1)[0]
            if tail and (banner or clean[match.end():].lstrip().startswith(("|", ",", "in ", "-"))):
                geography(tail, 4 if banner else 2, line, allow_single=banner)
            if match.end() == len(clean) and match.start() == 0 and "," in following and "|" not in following and len(following) < 90:
                geography(following, 3, following)
            prefix = clean[:match.start()].strip(" ,.|·")
            if date_banner and not explicit and "," in prefix:
                geography(prefix.rsplit(" · ", 1)[-1], 3, line)
        elif explicit and (single := re.fullmatch(
                rf"{EVENT.pattern}\s*[:|]\s*(\d{{4}}-\d\d-\d\d)", clean.strip(), re.I)):
            try:
                day = date.fromisoformat(single[1])
            except ValueError:
                continue
            if day.year == year:
                offer("conference_dates", dict(start=str(day), end=str(day)), 5, line)
        if announcement:
            where = clean[announcement.end():]
            if where_match := re.search(r"^\s+in (.*?)(?=,? (?:on|from|during|and|as|at)\b|\.\s|\.$|$)", where):
                geography(where_match[1].strip(" ,"), 3, line, allow_single=bool(re.search(r"\bat\b", where)))
            if venue_match := re.search(r"\bat (?:the )?([A-Z][^,.:]{1,95})(?:,|[.:]|$)", where):
                value = re.split(r" (?:in|from|on|during) ", venue_match[1])[0].strip()
                if value:
                    offer("venue", {"value":value}, 1, line)
                if location := re.search(r"\b(?:in|of) ([^,]+), ([^,]+)",
                                         ",".join(where[venue_match.start():].split(",")[:2])):
                    city, country = location.groups()
                    if " in " in city:
                        city = city.rsplit(" in ", 1)[-1]
                    if not any(word in country for word in (" within ", " beside ")):
                        geography(f"{city}, {country.rstrip('.')}", 3, line)
            elif re.fullmatch(r"\s+at", where) and following:
                value, _, city = following.partition(",")
                if value and city.strip() == selected.get("city", (0, {}))[1].get("value"):
                    offer("venue", {"value":value.strip()}, 2, following)

    if venue:
        value, line = venue
        city = selected.get("city", (0, {}))[1].get("value")
        parts = [part.strip() for part in value.split(",")]
        if len(parts) == 2 and not city:
            geography(value, 1, line)
        elif not city or parts[0].casefold() != city.casefold():
            if city and len(parts) > 2 and parts[-2].casefold() == city.casefold():
                value = ", ".join(parts[:-2])
            offer("venue", {"value":value}, 5, line)
    return {field:item for field, (_, item) in selected.items()}
