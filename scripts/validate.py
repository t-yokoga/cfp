from datetime import date, datetime

from .config import DOMESTIC_FIELDS, ENUMS
from .timeutil import utc


def warning(code, field=None, message=None):
    return dict(code=code, field=field, level=ENUMS["warning_codes"][code],
                message=message or MESSAGES[code])


def validate(edition, previous, domestic=False):
    warnings = edition["meta"]["validation_warnings"]
    period = edition["conference_dates"]
    start = date.fromisoformat(period["start"]) if period else None
    if start and start.year != edition["year"]:
        warnings.append(warning("YEAR_MISMATCH", "conference_dates"))
    dates = []
    for name in DOMESTIC_FIELDS if domestic else ENUMS["deadline_fields"]:
        item = edition["deadlines"][name]
        if not item:
            continue
        key = "deadlines." + name
        day = date.fromisoformat(item["value"][:10])
        instant = utc(day if name == "notification" else datetime.fromisoformat(item["value"]))
        if name != "registration":
            dates.append(instant)
        if day.year < edition["year"] - 1 or (start and name != "registration" and (day > start if domestic else instant > utc(start))):
            warnings.append(warning("OUT_OF_RANGE", key))
        if item.get("time_assumed"):
            warnings.append(warning("TIME_ASSUMED", key))
        old = previous.get("deadlines", {}).get(name) or {}
        if item["source"] == "llm" and old.get("value") != item["value"]:
            warnings.append(warning("LLM_VALUE", key))
    if start:
        dates.append(utc(start))
    if dates != sorted(dates):
        warnings.append(warning("ORDER_VIOLATION"))
    if previous.get("meta", {}).get("confirmed") and previous["place"] != edition["place"]:
        warnings.append(warning("PLACE_CHANGED", "place"))


MESSAGES = {
    "TIME_ASSUMED": "時刻を補った",
    "TZ_ASSUMED": "TZ を補った",
    "ORDER_VIOLATION": "締切・通知・会期の順序がおかしい",
    "OUT_OF_RANGE": "締切が想定する期間の外にある",
    "YEAR_MISMATCH": "会期の年が開催年と違う",
    "YEAR_AMBIGUOUS": "年が書かれていない日付の年を決められなかった",
    "CONFLICTING_PAGES": "複数のページで同じ項目の値が食い違う",
    "AMBIGUOUS_TRACK": "トラックやサイクルを絞り込めなかった",
    "LLM_VALUE": "LLM が読み取った締切が新しく入った、または変わった",
    "LLM_EVIDENCE_REJECTED": "LLM の出力を根拠の検証で捨てた",
    "VALUE_DISAPPEARED": "以前あった値がページから消えた",
    "STALE_SOURCE": "採用している値を14日以上確認できていない",
    "REPROCESSED_CHANGE": "ページ本文は同じなのに、処理条件の変更で値が変わった",
    "SOURCE_SWITCH_CHANGE": "採用するソースが変わり、値も変わった",
    "OVERRIDE_DIFFERS": "上書きの値と自動取得の値が違う",
    "PLACE_CHANGED": "確認済みにした後で開催地が変わった",
    "JS_RENDERED": "JavaScript で描画されている可能性がある",
}
