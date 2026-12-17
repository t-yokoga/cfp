import json
from datetime import date, datetime

import pytest
from pydantic import ValidationError

from scripts.config import DATA
from scripts.schemas import Overrides, Watchlist, canonical_json, snapshot_hash
from scripts.timeutil import deadline, parse_day, parse_range, utc

DAY = date(2027, 1, 30)


def test_inputs():
    watch = Watchlist.model_validate_json((DATA / "watchlist.json").read_bytes())
    assert watch.series
    Overrides.model_validate_json((DATA / "overrides.json").read_bytes())


@pytest.mark.parametrize("pattern", ["https://example.org/", "file:///{year}", "{yy}"])
def test_invalid_patterns(pattern):
    data = json.loads((DATA / "watchlist.json").read_bytes())
    data["series"][0]["url_pattern"] = pattern
    with pytest.raises(ValidationError):
        Watchlist.model_validate_json(json.dumps(data))


def override(key, value):
    edit = dict(input=value, at="2026-01-01T00:00:00Z", by="tester")
    item = dict(series_id="test", year=2027, cycle=1, create=True, fields={key: edit})
    data = dict(schema_version=4, editions={"test-2027-c1": item})
    return Overrides.model_validate_json(json.dumps(data)).editions["test-2027-c1"].fields[key]


def test_inputs_by_field():
    assert override("place", "  東京 ").input == "東京"
    assert override("deadlines.paper", None).input is None
    assert override("deadlines.notification", {"date": str(DAY)}).input.date == DAY
    value = dict(date=str(DAY), time="24:00", tz_label=None)
    assert override("deadlines.paper", value).input.time == "24:00"
    for field, invalid in [
        ("deadlines.notification", value), ("deadlines.paper", dict(value, time="24:01")),
        ("urls.home", "javascript:alert(1)"), ("place", "a"*101), ("other", None),
        ("conference_dates", dict(start="2027-01-02", end="2027-01-01")),
    ]:
        with pytest.raises(ValidationError):
            override(field, invalid)


@pytest.mark.parametrize("text", ["January 30, 2027", "30 January 2027", "Jan 30",
                                  "2027-01-30", "Sat, Jan 30 2027"])
def test_dates(text):
    assert parse_day(text, 2027, date(2027, 6, 1)) == DAY


def test_year():
    assert parse_day("Dec 31", 2027, DAY).year == 2026
    assert parse_day("Jan 30", 2027, previous=date(2026, 12, 1)) == DAY
    with pytest.raises(ValueError, match="YEAR_AMBIGUOUS"):
        parse_day("Jan 30", 2027)
    assert parse_range("July 19–23, 2027", 2027) == (date(2027, 7, 19), date(2027, 7, 23))
    assert parse_range("Mon 7 - Fri 11 Jun 2027", 2027) == (date(2027, 6, 7), date(2027, 6, 11))


@pytest.mark.parametrize("clock,expected", [(None, "23:59:59"), ("23:59", "23:59:59"),
                                           ("24:00", "23:59:59"), ("17:00", "17:00:00")])
def test_clock(clock, expected):
    for label in [None, "AoE", "Anywhere on Earth", "UTC-12", "GMT-12"]:
        result = deadline(DAY, clock, label)
        assert result["value"] == f"{DAY}T{expected}-12:00"
        assert result["time_assumed"] == (clock is None)
        assert result["tz_assumed"] == (label is None)


def test_zone():
    assert deadline(DAY, "17:00", "PT")["value"].endswith("-08:00")
    assert deadline(date(2027, 7, 1), "17:00", "PST")["value"].endswith("-07:00")
    assert deadline(DAY, "17:00", "UTC+9")["value"].endswith("+09:00")
    assert utc(DAY) == datetime.fromisoformat("2027-01-31T11:59:59Z")


def test_confirmation():
    paper = deadline(DAY, "23:59", "AoE")
    edition = dict(deadlines=dict(paper=paper))
    original = snapshot_hash(edition)
    edition["place"] = "東京"
    paper.update(value="2027-01-31T11:59:59Z", tz_label="UTC", evidence="updated")
    assert snapshot_hash(edition) == original
    paper["time_assumed"] = True
    assert snapshot_hash(edition) != original
    assert canonical_json({"z": None, "a": "カ\u3099"}) == '{"a":"ガ","z":null}'


def test_shared_examples():
    import hashlib
    from pathlib import Path
    examples = Path(__file__).parent / "fixtures/canonical/examples.json"
    for case in json.loads(examples.read_text()):
        encoded = canonical_json(case["input"])
        assert encoded == case["canonical"]
        assert hashlib.sha256(encoded.encode()).hexdigest() == case["sha256"]
        if "deadlines" in case["input"]:
            assert snapshot_hash(case["input"]) == case["sha256"]
