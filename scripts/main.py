import argparse
import hashlib
import json
import os
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from pydantic import ValidationError
from tempfile import NamedTemporaryFile

import requests
from bs4 import BeautifulSoup

from . import config
from .catalogs import Catalogs, official_url
from .extract_section import extract
from .generate_ics import generate
from .http import Client, record, unpublished
from .merge import merge
from .llm.extract import Extractor, PROMPT_VERSION, SCHEMA_VERSION, verified
from .parsers.event import parse_event
from .parsers.generic import parse
from .resolve_urls import eligible, homepage, matches_year, probe_years, researchr_home, urls
from .review_queue import review
from .schemas import CacheState, Conferences, Overrides, RunStatus, Watchlist, canonical_json
from .series_metadata import VERSION as METADATA_VERSION, extract_metadata, with_metadata
from .validate import warning


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def extraction_key(series, year, content_hash, cycle, providers=()):
    return digest(canonical_json(dict(
        content_hash=content_hash, processor_version=f"generic@4+researchr@2+prompt@{PROMPT_VERSION}+schema@{SCHEMA_VERSION}",
        series_id=series.series_id, year=year, platform=series.platform,
        track_hint=series.track_hint, cycle_hints=series.cycle_hints, cycle=cycle,
        acronym=series.acronym, full_name=series.full_name,
        llm_enabled=bool(providers), providers=providers, input_limit=config.LLM_MAX_INPUT_CHARS)))


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def write_files(outputs):
    staged = {}
    try:
        for path, content in outputs.items():
            path.parent.mkdir(exist_ok=True, parents=True)
            with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                staged[path] = Path(tmp.name)
                tmp.write(content)
        for path, tmp in staged.items():
            tmp.replace(path)
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)


class Pipeline:
    def __init__(self, root, now, client, force, no_llm=False):
        self.llm = Extractor(enabled=not no_llm)
        self.root = root
        self.now = now
        self.stamp = now.isoformat()
        self.client = client
        self.catalogs = Catalogs(client)
        self.force = force
        self.files = {}
        self.errors = []
        self.scans = {}
        self.finals = {}
        self.state_path = root / "cache/state.json"
        self.public_path = root / "data/conferences.json"
        self.state = CacheState().model_dump()
        if self.state_path.exists():
            raw = self.state_path.read_bytes()
            CacheState.model_validate_json(raw)
            self.state = json.loads(raw)
        self.previous = {}
        if self.public_path.exists():
            raw = self.public_path.read_bytes()
            Conferences.model_validate_json(raw)
            self.previous = {e["id"]: e for e in json.loads(raw)["editions"]}
        self.editions = {}
        self.overrides = Overrides.model_validate_json((root / "data/overrides.json").read_bytes()).editions

    def fetch(self, series, year, url, *, discovered=False):
        key = hashlib.sha1(url.encode()).hexdigest()[:12]
        page = self.state["pages"].setdefault(url, dict(
            key=key, final_url=None, content_hash=None, prev_hash=None,
            changed_at=None, ever_succeeded=False, last_success_at=None))
        self.scans[series.series_id, year][url] = page
        try:
            response = self.client.get(url)
        except requests.RequestException as exc:
            record(page, self.stamp, "not_published" if unpublished(exc) else "transient")
            if page["last_status"] != "not_published":
                self.errors.append(dict(series_id=series.series_id, stage="fetch", url=url,
                                        message=str(exc)))
            return None
        soup = BeautifulSoup(response.content, "lxml", from_encoding=response.encoding
                             if response.encoding != "ISO-8859-1" else None)
        page["final_url"] = response.url
        others = {link for link, y in self.finals.items() if y != year}
        short = "{yy}" in (series.url_pattern or "") and str(year) not in series.urls_by_year
        if (response.url.startswith("https://conf.researchr.org/accessDenied/") or
                not matches_year(soup, response.url, year, short, others)):
            record(page, self.stamp, "not_published")
            return None
        if discovered:
            heading = " ".join(node.get_text(" ", strip=True) for node in soup.select("title,h1,h2"))
            same_year = re.search(rf"(?<!\d){year}(?!\d)", response.url + " " + heading)
            short_key = re.escape(series.acronym) + rf"[-_]?{year % 100:02}(?!\d)"
            if not official_url(response.url) or not (same_year or re.search(short_key, response.url, re.I)):
                record(page, self.stamp, "not_published")
                return None
        self.finals[response.url] = year
        if series.auto_metadata:
            metadata = extract_metadata(soup, series.acronym)
            known = self.state.setdefault("series_metadata", {}).setdefault(series.series_id, {})
            preferred = discovered or url == homepage(series, year)
            for key, value in metadata.items():
                if key not in known or preferred or known.get("version") != METADATA_VERSION:
                    known[key] = value
            if preferred or metadata:
                known["version"] = METADATA_VERSION
        text, short_text = extract(soup)
        record(page, self.stamp, "ok")
        content_hash = digest(text)
        if content_hash != page["content_hash"]:
            path = self.root / "cache/pages" / f"{key}.txt"
            if path.exists():
                self.files[path.with_suffix(".prev.txt")] = path.read_bytes()
            self.files[path] = text.encode()
            page.update(prev_hash=page["content_hash"], content_hash=content_hash, changed_at=self.stamp)
        return text, short_text, content_hash, response.url

    def extract_page(self, series, year, hint, text, final, content_hash):
        values, issues = parse(text, series, year, hint, final)
        missing_event = ("conference_dates" not in values or
                         not ("place" in values or {"city", "country"} <= values.keys()))
        event_hint = re.search(r"conference dates|venue|will be held|will take place", text, re.I)
        needs_help = ("deadlines.paper" not in values or (missing_event and event_hint) or
                      any(code in ("AMBIGUOUS_TRACK", "YEAR_AMBIGUOUS") for code, _ in issues))
        if not needs_help or not self.llm.providers:
            return (values, issues), True
        # The provider returns all cycles in one response.
        context = extraction_key(series, year, content_hash, None, self.llm.context)
        result = self.llm.extract(series, year, text, self.now, self.state["llm_cache"], context, final)
        if result is None:
            return (values, issues), False
        additions, rejected = verified(result, hint, text[:config.LLM_MAX_INPUT_CHARS], year, final, values)
        values.update(additions)
        unresolved = [issue for issue in issues if issue[1] not in additions]
        return (values, unresolved + rejected), True

    def collection_pages(self, series, year, cycles, candidates, fallback):
        known = list(candidates)
        if series.track_catalogs or str(year) in series.conffinder_by_year:
            for key in cycles:
                stored = self.state["auto_values"].get(key, {}).get("urls.home", {}).get("generic", {})
                previous = stored.get("value", {})
                discovered = previous.get("value") if previous.get("_catalog_discovered") else None
                if official_url(discovered) and discovered not in known:
                    known.append(discovered)
        found = False
        for url in known:
            discovered = url not in candidates
            if result := self.fetch(series, year, url, discovered=discovered):
                found = True
                yield url, result, discovered
        if found or not (series.track_catalogs or str(year) in series.conffinder_by_year):
            return
        values, links, failures, metadata = self.catalogs.lookup(series, year)
        if metadata:
            details = self.state.setdefault("series_metadata", {}).setdefault(series.series_id, {})
            for field, value in metadata.items():
                details.setdefault(field, value)
        self.errors.extend(dict(series_id=series.series_id, stage="catalog", url=url, message=message)
                           for url, message in failures)
        for url in links:
            if url in known:
                continue
            if result := self.fetch(series, year, url, discovered=True):
                yield url, result, True
                return
        fallback.update(values)

    def collect(self, series, year, cycles):
        self.scans[series.series_id, year] = {}
        candidates = urls(series, year)
        home = homepage(series, year)
        pages = {key: [] for key in cycles}
        warnings = {key: [] for key in cycles}
        cache = self.state["extractions"]
        deadlines_found = False
        home_verified = False
        fallback = {}
        switched_home = None
        official_origin = None
        for url, result, discovered in self.collection_pages(series, year, cycles, candidates, fallback):
            text, short, content_hash, final = result
            official_origin = official_origin or final
            if discovered:
                switched_home = final
            if url == home:
                home_verified = True
            researchr_landing = url == home and researchr_home(url) == url and (
                url not in series.urls_by_year.get(str(year), []))
            if (deadlines_found and str(year) not in series.urls_by_year) or researchr_landing:
                event = parse_event(text.splitlines(), series, year, final)
                for value in event.values():
                    value["_hash"] = content_hash
                for items in pages.values():
                    items.append(deepcopy(event))
                continue
            for key, (_, hint) in cycles.items():
                token = extraction_key(series, year, content_hash, hint, self.llm.context)
                index = f"{url}|{token}"
                if self.force or index not in cache:
                    parsed, success = self.extract_page(series, year, hint, text, final, content_hash)
                    if success:
                        cache[index] = dict(extraction_key=token, content_hash=content_hash,
                                            edition_id=key, result=parsed, processed_at=self.stamp)
                else:
                    parsed = cache[index]["result"]
                values, issues = deepcopy(parsed)
                warnings[key].extend(warning(code, field) for code, field in issues)
                if short:
                    warnings[key].append(warning("JS_RENDERED"))
                for value in values.values():
                    value["_hash"] = content_hash
                pages[key].append(values)
            deadlines_found = all("deadlines.paper" in items[-1] for items in pages.values())
        for key, items in pages.items():
            if fallback:
                items.append(deepcopy(fallback))
            if official_origin:
                source = next((page["deadlines.paper"] for page in items if "deadlines.paper" in page), None)
                origin = source["source_url"] if source else next(
                    (value["source_url"] for page in items for value in page.values()), official_origin)
                items[0]["urls.cfp"] = dict(value=origin, source="generic", source_url=origin)
                if switched_home:
                    items[0]["urls.home"] = dict(value=switched_home, source="generic", source_url=switched_home,
                                                 _catalog_discovered=True)
                elif home and (researchr_home(home) is None or home_verified):
                    items[0]["urls.home"] = dict(value=home, source="generic", source_url=home)
        return pages, warnings

    def process(self, series):
        sid = series.series_id
        today = self.now.date()
        targets = {}
        if series.active:
            probes = self.state["probes"].setdefault(sid, {})
            years = set(probe_years(self.now, probes))
            years.update(int(year) for year in series.conffinder_by_year if int(year) >= today.year)
            for year in sorted(years):
                for number, hint in enumerate(series.cycle_hints or [None], 1):
                    cycle = number if series.cycle_hints else None
                    key = f"{sid}-{year}" + (f"-c{cycle}" if cycle else "")
                    targets[key] = (year, cycle, hint)
        scheduled = set(targets)
        for key, old in self.previous.items():
            if old["series_id"] == sid and eligible(old, today, retain=True):
                targets.setdefault(key, (old["year"], old["cycle"], None))
        for key, edit in self.overrides.items():
            if edit.series_id == sid and edit.create:
                targets.setdefault(key, (edit.year, edit.cycle, None))
        for year in sorted({row[0] for row in targets.values()}):
            matching = {k:(c,h) for k,(y,c,h) in targets.items() if y == year}
            current = {k:v for k,v in matching.items() if k in scheduled and eligible(
                self.previous.get(k, {"year":year}), today)}
            pages, warnings = {}, {}
            if current:
                pages, warnings = self.collect(series, year, current)
            for key, (cycle, _) in matching.items():
                old = self.previous.get(key, {})
                edit = self.overrides.get(key)
                auto = self.state["auto_values"].setdefault(key, {})
                if not (pages.get(key) or old or (edit and edit.create)):
                    continue
                edition = merge(series, year, cycle, key, old, edit, auto, pages.get(key, []),
                                warnings.get(key, []), self.stamp, key in current)
                if not auto and not (edit and (edit.create or edit.fields)):
                    continue
                if eligible(edition, today, retain=True):
                    self.editions[key] = edition

        details = self.state.get("series_metadata", {}).get(sid, {})
        if (series.auto_metadata and series.full_name == series.acronym and
                (details.get("version") != METADATA_VERSION or not details.get("full_name"))):
            # Past editions can still be displayed although their deadlines are no longer collected.
            for year in sorted({row[0] for row in targets.values()}, reverse=True):
                if home := homepage(series, year):
                    if home in self.scans.setdefault((sid, year), {}):
                        continue
                    if self.fetch(series, year, home):
                        break
            details = self.state.get("series_metadata", {}).get(sid, {})
        effective = with_metadata(series, details)
        for key in targets.keys() & self.editions.keys():
            self.editions[key].update(full_name=effective.full_name,
                                      categories=effective.categories, tags=effective.tags)

    def run(self, only=None, dry_run=False):
        series = Watchlist.model_validate_json((self.root / "data/watchlist.json").read_bytes()).series
        for item in series:
            previous = {k:e for k,e in self.previous.items() if e["series_id"] == item.series_id}
            if only and item.series_id not in only:
                self.editions.update(previous)
                continue
            saved_state = deepcopy(self.state)
            saved_files = self.files.copy()
            saved_scans = self.scans.copy()
            saved_finals = self.finals.copy()
            try:
                self.process(item)
            except ValidationError:
                raise
            except Exception as exc:
                self.state = saved_state
                self.files = saved_files
                self.scans = saved_scans
                self.finals = saved_finals
                self.editions = {k:e for k,e in self.editions.items() if e["series_id"] != item.series_id}
                self.editions.update(previous)
                self.errors.append(dict(series_id=item.series_id, stage="process", message=str(exc)))
        editions = [self.editions[key] for key in sorted(self.editions)]
        self.state["extractions"] = {k:v for k,v in self.state["extractions"].items()
                                     if v["edition_id"] in self.editions}
        self.state["auto_values"] = {k:v for k,v in self.state["auto_values"].items() if k in self.editions}
        opted_in = {item.series_id for item in series if item.auto_metadata}
        if "series_metadata" in self.state:
            self.state["series_metadata"] = {key:value for key, value in self.state["series_metadata"].items()
                                             if key in opted_in}
        public = dict(schema_version=4, generated_at=self.stamp, editions=editions)
        run_id = os.getenv("GITHUB_RUN_ID")
        counts = dict(series=len(series), editions=len(editions),
                      warnings=sum(len(e["meta"]["validation_warnings"]) for e in editions),
                      changed_pages=sum(p["changed_at"] == self.stamp for p in self.state["pages"].values()))
        status = dict(last_run=self.stamp, counts=counts, errors=self.errors,
                      run_url=f"https://github.com/{config.REPOSITORY}/actions/runs/{run_id}" if run_id else None,
                      review_queue=review(editions, self.scans, self.now),
                      llm=self.llm.stats)
        for path, model, value in [(self.public_path, Conferences, public),
                                   (self.state_path, CacheState, self.state),
                                   (self.root / "data/status.json", RunStatus, status)]:
            self.files[path] = encode(value)
            model.model_validate_json(self.files[path])
        self.files[self.root / "data/calendar.ics"] = generate(editions)
        if not dry_run:
            write_files(self.files)
        return status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only")
    for flag in ("dry-run", "force", "no-llm"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    pipeline = Pipeline(config.ROOT, datetime.now(UTC), Client(), args.force, no_llm=args.no_llm)
    status = pipeline.run(args.only.split(",") if args.only else None, args.dry_run)
    print(json.dumps(status, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
