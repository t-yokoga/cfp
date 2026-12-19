from datetime import datetime, timedelta

from .config import DOMESTIC_FIELDS, ENUMS
from .parsers.generic import choose, comparable
from .schemas import snapshot_hash
from .timeutil import deadline
from .validate import validate, warning

LOCATION_FIELDS = ("place", "venue", "city", "prefecture", "country")
PRIORITY = ["researchr", "generic", "llm", "catalog"]


def manual(key, value):
    if value is None:
        return None
    info = dict(source="override", evidence=None, source_url=None)
    if key == "conference_dates":
        return dict(info, start=str(value.start), end=str(value.end))
    if key == "deadlines.notification":
        return dict(info, value=str(value.date), precision="date")
    if key.startswith("deadlines."):
        return dict(info, **deadline(value.date, value.time, value.tz_label or
                                    ("JST" if key.removeprefix("deadlines.") in DOMESTIC_FIELDS else None)))
    return dict(info, value=value)


def update_auto(auto, pages, now, warnings):
    fields = set(auto).union(*(page.keys() for page in pages))
    for key in sorted(fields):
        items = [page[key] for page in pages if key in page]
        if not items:
            if pages and key.startswith("deadlines.") and not any(w["field"] == key for w in warnings):
                warnings.append(warning("VALUE_DISAPPEARED", key))
            continue
        if key in ("conference_dates", *LOCATION_FIELDS):
            priority = max(item.get("_event_priority", 0) for item in items)
            items = [item for item in items if item.get("_event_priority", 0) == priority]
        winner = choose(items)
        if not winner:
            details = " / ".join(f"{comparable(i)} ({i['source_url']})" for i in items)
            warnings.append(warning("CONFLICTING_PAGES", key, details))
            continue
        sources = auto.setdefault(key, {})
        for item in items:
            if item is winner or (item["source"] != winner["source"] and comparable(item) == comparable(winner)):
                sources[item["source"]] = dict(value=item, observed_at=now,
                                                content_hash=item.get("_hash"))


def history(entries, name, old, new, previous_hash, now, warnings):
    if not new or (old and comparable(old) == comparable(new)):
        return
    source = new["source"]
    prior = old and old["value"]
    if not old:
        prior = new.get("_old")
        if not prior or datetime.fromisoformat(prior) >= comparable(new):
            return
    elif source != "override":
        if old["source"] == "override":
            return
        if old["source"] != source:
            warnings.append(warning("SOURCE_SWITCH_CHANGE", "deadlines." + name))
            return
        if previous_hash == new.get("_hash"):
            warnings.append(warning("REPROCESSED_CHANGE", "deadlines." + name))
            return
    before = datetime.fromisoformat(prior)
    if any(e["field"] == name and datetime.fromisoformat(e["old"]) == before
           and datetime.fromisoformat(e["new"]) == comparable(new) for e in entries):
        return
    entries.append(dict(field=name, old=prior, new=new["value"], detected_at=now,
                        source=source, evidence=new["evidence"],
                        kind="extension" if before < comparable(new) else "earlier"))


def merge(series, year, cycle, key, previous, override, auto, pages, warnings, now, monitoring, domestic=False):
    deadline_fields = (*ENUMS["deadline_fields"], *DOMESTIC_FIELDS) if domestic else ENUMS["deadline_fields"]
    old_meta = previous.get("meta", {})
    versions = old_meta.get("field_versions", {}).copy()
    entries = list(previous.get("deadline_history", []))
    prior_hashes = {field: next((sources[s]["content_hash"] for s in PRIORITY if sources.get(s)), None)
                    for field, sources in auto.items()}
    update_auto(auto, pages, now, warnings)
    if not pages and monitoring:
        warnings.extend(w for w in old_meta.get("validation_warnings", [])
                        if w["code"] in {"CONFLICTING_PAGES", "YEAR_AMBIGUOUS",
                                         "AMBIGUOUS_TRACK", "JS_RENDERED", "VALUE_DISAPPEARED"})
    edits = override.fields if override else {}
    values = {}
    sources = set()
    changed = False
    for field in sorted(set(auto) | set(edits) | {"conference_dates", "urls.home", "urls.cfp", *LOCATION_FIELDS}
                        | {"deadlines." + name for name in deadline_fields}):
        options = auto.get(field, {})
        selected = next((options[s] for s in PRIORITY if options.get(s)), None)
        item = selected and selected["value"]
        if selected and monitoring and datetime.fromisoformat(now) - datetime.fromisoformat(selected["observed_at"]) >= timedelta(days=14):
            warnings.append(warning("STALE_SOURCE", field))
        if field in edits:
            replacement = manual(field, edits[field].input)
            if item and comparable(item) != comparable(replacement):
                warnings.append(warning("OVERRIDE_DIFFERS", field))
            item = replacement
        if item:
            sources.add(item["source"])
        name = field.split(".")[-1]
        old = previous.get("deadlines", {}).get(name) if field.startswith("deadlines.") else previous.get(field)
        if field.startswith("urls."):
            old = previous.get("urls", {}).get(name)
        if field in (*LOCATION_FIELDS, "urls.home", "urls.cfp"):
            old = {"value": old} if old else None
        if comparable(old) != comparable(item):
            versions[name] = versions.get(name, 0) + 1
            changed = True
        if name in ("paper", "abstract", *DOMESTIC_FIELDS):
            history(entries, name, old, item, prior_hashes.get(field), now, warnings)
        values[field] = {k:v for k,v in item.items() if not k.startswith("_")} if item else None

    deadlines = {k:values["deadlines." + k] for k in deadline_fields}
    urls = {k:(values["urls." + k] or {}).get("value") for k in ("home", "cfp")}
    meta = dict(status="announced" if any(deadlines.values()) else "tba",
                monitoring=series.active, confirmed=False, sources=sorted(sources),
                last_checked=now if pages else old_meta.get("last_checked"),
                last_changed=now if changed else old_meta.get("last_changed", now),
                field_versions=versions, validation_warnings=warnings)
    result = dict(id=key, series_id=series.series_id, year=year, cycle=cycle,
                  categories=series.categories, tags=series.tags, rankings=series.rankings.model_dump(),
                  acronym=series.acronym, full_name=series.full_name, deadlines=deadlines,
                  conference_dates=values["conference_dates"], deadline_history=entries,
                  urls=urls, meta=meta, place_source=(values["place"] or {}).get("source"),
                  **{field:(values[field] or {}).get("value") for field in LOCATION_FIELDS
                     if domestic or field != "prefecture"})
    if override and override.confirmed:
        meta["confirmed"] = snapshot_hash(result) == override.confirmed.snapshot_hash
    validate(result, previous, domestic=domestic)
    return result
