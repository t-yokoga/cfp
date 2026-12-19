"""Extract Japanese event dates and submission deadlines from official pages."""
import re
import unicodedata
from datetime import date

from ..timeutil import deadline

LABELS = {
    "presentation": r"(?:発表|講演|報告|研究発表)(?:の)?(?:申込[み]?|申し込[み]?|応募|登録)",
    "manuscript": r"(?:原稿|予稿|論文)(?:の)?(?:提出|締[切め]|投稿)",
    "registration": r"参加(?:の)?(?:登録|申込[み]?|申し込[み]?|受付)",
}
DATE = re.compile(
    r"(?<!\d)(?:(?P<year>20\d{2})\s*[年/.-]\s*)?"
    r"(?P<month>\d{1,2})\s*[月/.-]\s*(?P<day>\d{1,2})(?:日|(?!\d))"
)
RANGE = re.compile(r"^\s*(?:\([^)]{1,4}\))?\s*[~〜～–—-]\s*")
TIME = re.compile(r"(?<!\d)(?P<ampm>午前|午後)?\s*(?P<hour>\d{1,2})(?::(?P<clock>\d{2})|時(?:(?P<minutes>\d{1,2})分)?)")
PERIOD = re.compile(r"^(?:開催日(?:時|程)?|会期|日程|開催期間)(?:\s|[:|]|は|$)")


PREFECTURES = re.compile(
    r"北海道|東京都|(?:京都|大阪)府|(?:青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|神奈川|"
    r"新潟|富山|石川|福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|"
    r"山口|徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄)県"
)
ADDRESS_CITY = re.compile(r"[一-龯々ヶぁ-んァ-ン]{1,8}?(?:市(?!民|立)|区(?!民|立))")
MUNICIPALITY = re.compile(r"[一-龯々ヶぁ-んァ-ン]{1,8}?(?:市(?!民)|区(?!民)|町(?!内)|村)(?:$|(?=[\s,、)）]|立))")


def add_geography(values, location, info):
    prefecture = PREFECTURES.search(location)
    if prefecture:
        values.setdefault("prefecture", dict(info, value=prefecture[0]))
    address = location[prefecture.end():].lstrip(" ,、") if prefecture else location
    city = MUNICIPALITY.match(address) or (prefecture and ADDRESS_CITY.match(address))
    if city:
        values.setdefault("city", dict(info, value=city[0]))


def calendar_date(match, year, anchor=None):
    month, day = int(match["month"]), int(match["day"])
    actual_year = int(match["year"]) if match["year"] else year
    if not match["year"] and anchor and (month, day) > (anchor.month, anchor.day):
        if month - anchor.month >= 6:
            actual_year -= 1
    return date(actual_year, month, day)


def period_end(line, match, start):
    tail = line[match.end():]
    separator = RANGE.match(tail)
    if not separator:
        return start
    tail = tail[separator.end():]
    if second := DATE.match(tail):
        end = calendar_date(second, start.year)
        return end.replace(year=end.year + 1) if end < start and not second["year"] and end.month < start.month else end
    if day := re.match(r"(\d{1,2})日", tail):
        return start.replace(day=int(day[1]))
    raise ValueError("Unsupported date range")


def extract(text, year, cycle, url):
    values, warnings, pending = {}, [], []
    hint = unicodedata.normalize("NFKC", cycle) if cycle else None
    for evidence in text.splitlines():
        line = unicodedata.normalize("NFKC", re.sub(r"~~.*?~~", "", evidence)).strip()
        if hint and hint not in line:
            continue
        info = dict(source="generic", source_url=url, evidence=evidence[:200])
        if location := re.match(r"^(会場|開催地|開催都市|都道府県|開催国)(?:\s*[:|]\s*|\s+)(.+)", line):
            field = {"会場":"venue", "開催地":"place", "開催都市":"city", "都道府県":"prefecture", "開催国":"country"}[location[1]]
            if field in ("city", "prefecture"):
                values[field] = dict(info, value=location[2])
            else:
                values.setdefault(field, dict(info, value=location[2]))
            if field in ("place", "venue"):
                add_geography(values, location[2], info)
            continue
        matches = list(DATE.finditer(line))
        if not matches:
            continue
        if PERIOD.match(line):
            try:
                start = calendar_date(matches[0], year)
                end = period_end(line, matches[0], start)
                if end >= start:
                    values.setdefault("conference_dates", dict(info, start=str(start), end=str(end)))
            except ValueError:
                continue
            continue
        fields = [name for name, pattern in LABELS.items() if re.search(pattern, line)]
        for name in fields:
            key = "deadlines." + name
            if len(fields) > 1 or len(matches) > 1:
                warnings.append(["AMBIGUOUS_TRACK", key])
            else:
                pending.append((key, matches[0], line, info))

    period = values.get("conference_dates")
    anchor = date.fromisoformat(period["start"]) if period else None
    for key, match, line, info in pending:
        try:
            day = calendar_date(match, year, anchor)
            time = TIME.search(line[match.end():])
            clock = None
            if time:
                hour = int(time["hour"])
                if time["ampm"]:
                    hour = hour % 12 + (12 if time["ampm"] == "午後" else 0)
                clock = f'{hour:02d}:{int(time["clock"] or time["minutes"] or 0):02d}'
            value = dict(info, **deadline(day, clock, "JST"))
        except ValueError:
            warnings.append(["YEAR_AMBIGUOUS", key])
            continue
        if key in values and values[key]["value"] != value["value"]:
            warnings.append(["AMBIGUOUS_TRACK", key])
        else:
            values[key] = value
    for _, key in warnings:
        values.pop(key, None)
    return values, warnings
