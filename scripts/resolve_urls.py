import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlsplit


def base_url(series, year):
    if series.url_pattern:
        return series.url_pattern.format(year=year, yy=f"{year % 100:02}")
    return None


def researchr_home(url):
    entry = urlsplit(url)
    if entry.hostname == "conf.researchr.org":
        match = re.match(r"^/(?:dates|home|track)/([^/]+)", entry.path)
        if match:
            return entry._replace(path="/home/" + match[1], query="", fragment="").geturl()
    return None


def homepage(series, year):
    configured = series.urls_by_year.get(str(year), [])
    for url in configured:
        if home := researchr_home(url):
            return home
        if not re.search(r"/(?:cfp(?:[-_/]|$)|call-for-papers(?:/|$)|(?:important-)?dates(?:/|$))",
                         urlsplit(url).path, re.I):
            return url
    base = base_url(series, year)
    return (researchr_home(base) or base) if base else None


def urls(series, year):
    if str(year) in series.urls_by_year:
        candidates = list(series.urls_by_year[str(year)])
    else:
        base = base_url(series, year)
        if not base:
            return []
        candidates = [urljoin(base.rstrip("/") + "/", path) if path else base
                      for path in series.page_candidates or [""]]
    if series.platform == "researchr" and (home := homepage(series, year)):
        candidates.append(home)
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
