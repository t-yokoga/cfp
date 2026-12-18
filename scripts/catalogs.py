"""Conference listings used while an organizer's website is unavailable."""
import json
import re
from datetime import date
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

from .parsers.event import parse_event
from .series_metadata import clean_name, topic_metadata

CCFDDL = "https://ccfddl.com/conference/allconf.json"
CONFFINDER = {"conffinder.com", "web.conffinder.com"}
CATALOG_HOSTS = CONFFINDER | {"ccfddl.com", "ccfddl.github.io", "www.ccfddl.com"}


def web_host(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme in ("https", "http") and not (parsed.username or parsed.password):
            return parsed.hostname
    except (TypeError, ValueError):
        pass
    return None


def is_conffinder(url):
    return web_host(url) in CONFFINDER and bool(re.fullmatch(r"/conference/[^/]+/?", urlsplit(url).path))


def official_url(url):
    return bool((host := web_host(url)) and host not in CATALOG_HOSTS)


def evidence(source, line, **value):
    return dict(value, source="catalog", source_url=source, evidence=line[:200])


def period(start, end, year, source):
    try:
        first, last = date.fromisoformat(start[:10]), date.fromisoformat(end[:10])
    except (TypeError, ValueError):
        return {}
    if first.year != year or last < first:
        return {}
    return {"conference_dates": evidence(source, f"{first} – {last}", start=str(first), end=str(last))}


class Catalogs:
    def __init__(self, client):
        self.client = client
        self.index = None
        self.index_error = None

    def conffinder(self, url, year):
        page = self.client.get(url)
        if not is_conffinder(page.url):
            return {}, None, None
        soup = BeautifulSoup(page.content, "lxml")
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                event = json.loads(script.string or "")
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("@type") != "Event":
                continue
            values = period(event.get("startDate"), event.get("endDate"), year, page.url)
            if not values:
                continue
            location = event.get("location")
            address = location.get("address") if isinstance(location, dict) else None
            if isinstance(address, dict):
                for field, key in (("city", "addressLocality"), ("country", "addressCountry")):
                    if isinstance(value := address.get(key), str) and value.strip():
                        values[field] = evidence(page.url, value, value=value.strip())
            candidate = event.get("sameAs")
            name = event.get("name")
            if isinstance(name, str):
                name = re.sub(rf"^.+?\b{year}\s*[:–—-]\s*", "", name)
            return values, candidate if isinstance(candidate, str) else None, name
        return {}, None, None

    def ccfddl(self, series, year):
        if self.index_error:
            raise self.index_error
        if self.index is None:
            try:
                data = self.client.get(CCFDDL).json()
                if not isinstance(data, list):
                    raise ValueError("Unexpected CCFDDL data format")
                self.index = data
            except (requests.RequestException, ValueError) as exc:
                self.index_error = exc
                raise
        matches = [(event, entry.get("description")) for entry in self.index if isinstance(entry, dict)
                   and str(entry.get("title", "")).casefold() == series.acronym.casefold()
                   for event in entry.get("confs") or [] if isinstance(event, dict) and event.get("year") == year]
        # A reused acronym or parallel edition needs an explicitly selected listing.
        if len(matches) != 1:
            return {}, None, None
        event, name = matches[0]
        values = {}
        if isinstance(dates := event.get("date"), str):
            parsed = parse_event([f"Conference dates: {dates}"], series, year, CCFDDL)
            if item := parsed.get("conference_dates"):
                values["conference_dates"] = evidence(CCFDDL, dates, start=item["start"], end=item["end"])
        if isinstance(place := event.get("place"), str) and place.strip() and not re.fullmatch(
                r"[-–—]+|TBA|TBD|unknown", place.strip(), re.I):
            values["place"] = evidence(CCFDDL, place, value=place)
            parts = [part.strip() for part in place.split(",")]
            if len(parts) >= 2 and all(parts):
                values["city"] = evidence(CCFDDL, place, value=parts[0])
                values["country"] = evidence(CCFDDL, place, value=parts[-1])
        return values, event.get("link"), name

    def lookup(self, series, year):
        values, links, failures, metadata = {}, [], [], {}
        finder = series.conffinder_by_year.get(str(year))
        sources = []
        if finder:
            sources.append((finder, lambda: self.conffinder(finder, year)))
        if series.track_catalogs:
            sources.append((CCFDDL, lambda: self.ccfddl(series, year)))
        for url, lookup in sources:
            try:
                fields, candidate, name = lookup()
            except (requests.RequestException, ValueError) as exc:
                failures.append((url, str(exc)))
                continue
            for key, value in fields.items():
                values.setdefault(key, value)
            if isinstance(name, str) and series.auto_metadata:
                name = clean_name(name)
                if 5 <= len(name) <= 180 and name.casefold() != series.acronym.casefold():
                    metadata.setdefault("full_name", name)
                    for key, value in topic_metadata(name).items():
                        metadata.setdefault(key, value)
            if official_url(candidate) and candidate not in links:
                links.append(candidate)
        return values, links, failures, metadata
