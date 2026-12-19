from datetime import date, datetime, timedelta

from icalendar import Calendar, Event

from .config import DOMESTIC_LABELS, REPOSITORY
from .timeutil import utc


def generate(editions, domestic=False):
    calendar = Calendar()
    calendar.add("prodid", "-//CFP//Conference deadlines//EN")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", "国内研究会・シンポジウム" if domestic else "CS Conference Deadlines")
    owner = REPOSITORY.split("/")[0]
    for edition in sorted(editions, key=lambda e: e["id"]):
        meta = edition["meta"]
        if not meta["monitoring"]:
            continue
        fields = dict(edition["deadlines"], conference_dates=edition["conference_dates"])
        for name, item in sorted(fields.items()):
            if not item:
                continue
            event = Event()
            round_name = f" 第{edition['cycle']}回" if domestic and edition["cycle"] else ""
            title = f"[{edition['acronym']} {edition['year']}{round_name}] "
            if name in DOMESTIC_LABELS:
                title += DOMESTIC_LABELS[name]
                start = (date.fromisoformat(item["value"][:10]) if item["time_assumed"]
                         else utc(datetime.fromisoformat(item["value"])))
            elif name in ("abstract", "paper"):
                start = utc(datetime.fromisoformat(item["value"]))
                title += f"{name.title()} deadline ({item['tz_label']})"
            else:
                title += ("会期" if domestic else "Conference") if name == "conference_dates" else "Notification"
                start = date.fromisoformat(item.get("start") or item["value"])
                end = date.fromisoformat(item["end"]) if "end" in item else start
                event.add("dtend", end + timedelta(days=1))
            if any(h["field"] == name and h["kind"] == "extension" for h in edition["deadline_history"]):
                title += " (extended)"
            if not meta["confirmed"]:
                title += " (unconfirmed)"
            details = [item.get("value") or f"{item['start']} – {item['end']}",
                       item.get("tz_label"), item.get("evidence"),
                       item.get("source_url") or edition["urls"]["cfp"]]
            if item.get("time_assumed") and not domestic:
                details.append("時刻補完 23:59:59")
            if item.get("tz_assumed"):
                details.append("TZ補完 AoE")
            event.add("description", "\n".join(filter(None, details)))
            event.add("summary", title)
            event.add("dtstart", start)
            event.add("dtstamp", utc(datetime.fromisoformat(meta["last_changed"])))
            event.add("uid", f"{'domestic-' if domestic else ''}{edition['id']}-{name}@{owner}.github.io")
            event.add("sequence", meta["field_versions"].get(name, 0))
            calendar.add_component(event)
    return calendar.to_ical()
