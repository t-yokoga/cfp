from datetime import date, datetime, timedelta

from icalendar import Calendar, Event

from .config import REPOSITORY
from .timeutil import utc


def generate(editions):
    calendar = Calendar()
    calendar.add("prodid", "-//CFP//Conference deadlines//EN")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", "CS Conference Deadlines")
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
            title = f"[{edition['acronym']} {edition['year']}] "
            if name in ("abstract", "paper"):
                start = utc(datetime.fromisoformat(item["value"]))
                title += f"{name.title()} deadline ({item['tz_label']})"
            else:
                title += "Conference" if name == "conference_dates" else "Notification"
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
            if item.get("time_assumed"):
                details.append("時刻補完 23:59:59")
            if item.get("tz_assumed"):
                details.append("TZ補完 AoE")
            event.add("description", "\n".join(filter(None, details)))
            event.add("summary", title)
            event.add("dtstart", start)
            event.add("dtstamp", utc(datetime.fromisoformat(meta["last_changed"])))
            event.add("uid", f"{edition['id']}-{name}@{owner}.github.io")
            event.add("sequence", meta["field_versions"].get(name, 0))
            calendar.add_component(event)
    return calendar.to_ical()
