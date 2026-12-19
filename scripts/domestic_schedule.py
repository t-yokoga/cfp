"""Read event rows from the IEICE programme and IPSJ calendar."""
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from .parsers.domestic import DATE, TIME, add_geography, calendar_date, period_end
from .timeutil import deadline

IPSJ_CALENDAR = "https://www.ipsj.or.jp/cgi-bin/ipsj_calendar.cgi"
# Official addresses for venue labels that omit their municipality.
VENUE_ADDRESSES = {
    "沖縄県立博物館・美術館": (
        "沖縄県那覇市", "https://www.pref.okinawa.jp/bunkakoryu/bunkageijutsu/1023582/1017734.html"),
    "高知工科大学 永国寺キャンパス": (
        "高知県高知市", "https://www.kochi-tech.ac.jp/about/contact/"),
    "札幌市教育文化会館": ("北海道札幌市", "https://www.kyobun.org/"),
}
IEICE_HEADERS = ("開催日", "開催地", "テーマ", "発表申込締切")


def ieice_url(url):
    pieces = urlsplit(url)
    group = parse_qs(pieces.query).get("tgid", [])
    return (pieces.scheme == "https" and pieces.netloc == "ken.ieice.org"
            and pieces.path == "/ken/program/index.php"
            and len(group) == 1 and re.fullmatch(r"IEICE-[A-Z0-9_-]+", group[0])
            and "tgs_regid" not in parse_qs(pieces.query))


@dataclass
class Meeting:
    key: str
    title: str
    year: int
    values: dict
    detail: str | None
    venue_url: str | None = None


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def page_link(link, source):
    url = urljoin(source, link)
    parsed = urlsplit(url)
    return url if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username else None


def date_value(text, anchor, source):
    line = normalize(text).lstrip("[ ")
    # Notes such as same-day registration and early-bird discounts aren't deadlines.
    if not (match := DATE.match(line)):
        return None
    try:
        day = calendar_date(match, anchor.year, anchor)
        clock = None
        if time := TIME.search(line[match.end():]):
            hour = int(time["hour"])
            if time["ampm"]:
                hour = hour % 12 + (12 if time["ampm"] == "午後" else 0)
            clock = f'{hour:02d}:{int(time["clock"] or time["minutes"] or 0):02d}'
        return dict(info(source, text), **deadline(day, clock, "JST"))
    except ValueError:
        return None


def info(url, text):
    return dict(source="generic", source_url=url, evidence=text[:200])


def schedule_period(text, year, url):
    line = normalize(text)
    if not (match := DATE.match(line)):
        return None
    try:
        start = calendar_date(match, year)
        end = period_end(line, match, start)
    except ValueError:
        return None
    if start.year != year or not start <= end:
        return None
    return start, dict(info(url, text), start=str(start), end=str(end))


def header_rows(soup, headers):
    for row in soup.find_all("tr"):
        names = [normalize(cell.get_text(" ", strip=True))
                 for cell in row.find_all(["td", "th"], recursive=False)]
        if all(name in names for name in headers):
            yield row, names


def meetings(soup, headers):
    for row, names in header_rows(soup, headers):
        columns = [names.index(name) for name in headers]
        table = row.find_parent("table")
        siblings = (candidate for candidate in table.find_all("tr") if candidate.find_parent("table") is table)
        for candidate in siblings:
            if candidate is row:
                break
        for candidate in siblings:
            fields = candidate.find_all("td", recursive=False)
            if len(fields) >= len(names):
                yield table, candidate, [fields[index] for index in columns]


def meeting(title, source, period, identity, detail, place, fields):
    start, dates = period
    key = hashlib.sha256(identity.encode()).hexdigest()[:16]
    values = {"conference_dates":dates}
    if place:
        values["place"] = dict(info(source, place), value=place)
    for name, text in fields.items():
        if value := date_value(text, start, source):
            values["deadlines." + name] = value
    return Meeting(key, title, start.year, values, detail)


def add_schedule_geography(event, source, text, venue):
    add_geography(event.values, normalize(text), info(source, text))
    if address := VENUE_ADDRESSES.get(normalize(venue)):
        add_geography(event.values, address[0], info(address[1], address[0]))


def parse_ieice(soup, url):
    results = []
    for _, row, (date_cell, place, title, submission) in meetings(
            soup, IEICE_HEADERS):
        date_text = date_cell.get_text(" ", strip=True)
        match = DATE.match(normalize(date_text))
        if not match or not match["year"] or not (period := schedule_period(date_text, int(match["year"]), url)):
            continue
        # The programme, registration and fee links use the same event token.
        hrefs = [a["href"] for a in row.select("a[href]")]
        candidates = [page_link(href, url) for href in hrefs]
        identity = next((ids[0] for link in candidates if link and urlsplit(link).hostname == "ken.ieice.org"
                         and (ids := parse_qs(urlsplit(link).query).get("tgs_regid"))), None)
        detail = next((link for link in candidates if link and urlsplit(link).hostname == "ken.ieice.org"
                       and urlsplit(link).path == "/ken/program/index.php"
                       and "tgs_regid" in parse_qs(urlsplit(link).query)), None)
        title_text = title.get_text(" ", strip=True)
        venue = place.get_text(" ", strip=True)
        # Prefer the venue link's label over the attendance-mode notes.
        venue_link = place.find("a", href=True)
        event = meeting(title_text, url, period, "ieice:" + (identity or date_text + title_text),
                        detail, venue, {"presentation":submission.get_text(" ", strip=True)})
        if re.search(r"北海道|都|府|県", venue):
            event.values["country"] = dict(info(url, venue), value="日本")
        if venue_link and venue_link.get_text(" ", strip=True):
            event.values["venue"] = dict(info(url, venue), value=venue_link.get_text(" ", strip=True))
            event.venue_url = page_link(venue_link["href"], url)
        add_schedule_geography(event, url, venue, event.values.get("venue", {}).get("value", ""))
        results.append(event)
    return results


def ipsj_matches(title, selector):
    title, selector = normalize(title).casefold(), normalize(selector).casefold()
    selector = selector.removeprefix("ipsj-")
    if re.fullmatch(r"[a-z][a-z0-9-]*", selector):
        codes = re.match(r"^[〔\[]([^〕\]]+)", title)
        if codes and selector in re.findall(r"([a-z][a-z-]*)(?=\d)", codes[1]):
            return True
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(selector)}(?:\d{{4}})?(?![a-z0-9])", title))
    return bool(selector and selector in title)


def parse_ipsj(soup, url, selector, submission_field=None):
    results = []
    for table, _, (date_cell, title, submission, participation, place) in meetings(
            soup, ("開催日", "名称", "論文等応募締切日", "参加締切日", "開催地")):
        label = title.get_text(" ", strip=True)
        if not ipsj_matches(label, selector):
            continue
        year_node = table.find_previous("strong", string=re.compile(r"^\s*20\d{2}年\s*$"))
        if not year_node:
            continue
        year = int(re.search(r"20\d{2}", year_node.get_text())[0])
        date_text = date_cell.get_text(" ", strip=True)
        if not (period := schedule_period(date_text, year, url)):
            continue
        link = title.find("a", href=True)
        detail = page_link(link["href"], url) if link else None
        # The calendar's shared application column covers research talks and paper calls.
        field = submission_field or ("presentation" if re.search("研究発表会|研究会", label) else "manuscript")
        location_text = place.get_text(" ", strip=True)
        region = re.match(r"^〔([^〕]+)〕\s*", location_text)
        location = location_text[region.end():] if region else location_text
        event = meeting(label, url, period, "ipsj:" + (detail or label + date_text), detail, location,
                        {field:submission.get_text(" ", strip=True),
                         "registration":participation.get_text(" ", strip=True)})
        if location and not re.match(r"^[★☆\s]*(?:オンライン|Web|オンライン開催)", location, re.I):
            venue = re.sub(r"(?:\s+(?:and|と|および)\s*|[・＋+、，])オンライン(?:開催)?$", "", location)
            event.values["venue"] = dict(info(url, location_text), value=venue)
            if link := place.find("a", href=True):
                event.venue_url = page_link(link["href"], url)
            if region and region[1] in {"北海道", "東北", "関東", "北陸", "東海", "中部", "関西", "中国", "四国", "九州", "沖縄"}:
                event.values["country"] = dict(info(url, location_text), value="日本")
            add_schedule_geography(event, url, location_text[region.end():] if region else location, venue)
            if region:
                add_geography(event.values, region[1], info(url, location_text))
        results.append(event)
    return results
