from datetime import datetime, timedelta

from .resolve_urls import eligible
from .timeutil import utc


def review(editions, scans, now, domestic=False):
    queue = []
    latest = {}
    for edition in editions:
        meta = edition["meta"]
        if not meta["monitoring"]:
            continue
        sid = edition["series_id"]
        paper = edition["deadlines"].get("manuscript" if domestic else "paper")
        if paper:
            due = utc(datetime.fromisoformat(paper["value"]))
            latest[sid] = max(latest.get(sid, (edition["year"], due)), (edition["year"], due))
        if not eligible(edition, now.date()):
            continue
        ref = dict(series_id=sid, edition_id=edition["id"], year=edition["year"])
        for item in meta["validation_warnings"]:
            if item["level"] == "warn":
                conflict = item["code"] in {"YEAR_AMBIGUOUS", "CONFLICTING_PAGES", "AMBIGUOUS_TRACK"}
                queue.append(dict(ref, kind="conflicts" if conflict else "warnings", reason=item["message"]))
        for name in (("presentation", "manuscript", "registration") if domestic else ("abstract", "paper")):
            value = edition["deadlines"][name]
            if value and not meta["confirmed"] and timedelta() <= datetime.fromisoformat(value["value"]) - now <= timedelta(days=14):
                queue.append(dict(ref, kind="unconfirmed"))
                break
    for (sid, year), pages in scans.items():
        if sid in latest:
            previous, due = latest[sid]
            if year == previous + 1 and due + timedelta(days=364) - now < timedelta(days=60) and all(
                    page["last_status"] == "not_published" for page in pages.values()):
                queue.append(dict(kind="url_needed", series_id=sid, year=year,
                                  reason="URLパターンまたは年別URLを確認してください"))
        for url, page in pages.items():
            ref = dict(series_id=sid, year=year, url=url, key=page["key"])
            if page["consecutive_failures"] >= 3:
                queue.append(dict(ref, kind="fetch_failing"))
            if page["consecutive_transient"] >= 7:
                queue.append(dict(ref, kind="fetch_transient"))
            if page["prev_hash"] and page["changed_at"] == now.isoformat():
                queue.append(dict(ref, kind="page_changed"))
    return queue
