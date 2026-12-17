import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlsplit


def urls(series, year):
    if str(year) in series.urls_by_year:
        return series.urls_by_year[str(year)]
    if not series.url_pattern:
        return []
    base = series.url_pattern.format(year=year, yy=f"{year % 100:02}")
    candidates = [urljoin(base.rstrip("/") + "/", path) if path else base
                  for path in series.page_candidates or [""]]
    entry = urlsplit(base)
    if series.platform == "researchr" and entry.hostname == "conf.researchr.org":
        if re.fullmatch(r"/dates/[^/]+/?", entry.path):
            candidates.append(entry._replace(path=entry.path.replace("/dates/", "/home/", 1)).geturl())
    return list(dict.fromkeys(candidates))


def matches_year(soup, final, year, short, other_urls):
    if final in other_urls:
        return False
    if any(int(y) != year for y in re.findall(r"(?<!\d)20\d\d(?!\d)", final)):
        return False
    if short and any(int(y) != year % 100 for y in re.findall(r"[a-zA-Z](\d\d)(?!\d)", final)):
        return False
    headings = " ".join(h.get_text(" ") for h in soup.select("title,h1,h2"))
    years = re.findall(r"\b20\d{2}\b", headings)
    return not years or str(year) in years


def eligible(edition, today, retain=False):
    dates = edition.get("conference_dates")
    if dates:
        return date.fromisoformat(dates["end"]) >= today - timedelta(days=365 if retain else 0)
    return edition["year"] >= today.year - int(retain)


def probe_years(now, probes):
    year = now.year
    yield year
    yield year + 1
    last = probes.get(str(year + 2))
    if not last or now - datetime.fromisoformat(last) >= timedelta(days=7):
        probes[str(year + 2)] = now.isoformat()
        yield year + 2
