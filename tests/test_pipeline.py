import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import responses
from bs4 import BeautifulSoup
from icalendar import Calendar

from scripts.config import DATA
from scripts.extract_section import extract
from scripts.generate_ics import generate
from scripts.http import Client, record
from scripts.main import Pipeline, extraction_key
from scripts.parsers.generic import parse, choose
from scripts.resolve_urls import matches_year, homepage, urls, probe_years, eligible
from scripts.schemas import Series

NOW = datetime(2026, 12, 17, tzinfo=UTC)
URL = "https://example.org/2027/"
FIXTURES = Path(__file__).parent / "fixtures/html"


def fixture(name):
    return (FIXTURES / f"synthetic_{name}.html").read_text()


def series(**kwargs):
    data = json.loads((DATA / "watchlist.json").read_bytes())["series"][0]
    data.update(series_id="sample", url_pattern=None, urls_by_year={"2027":[URL]},
                platform="generic", track_hint=None)
    data.update(kwargs)
    return Series.model_validate_json(json.dumps(data))


def parsed(name, item, cycle=None):
    text, short = extract(BeautifulSoup(fixture(name), "lxml"))
    return parse(text, item, 2027, cycle, URL)


def test_tables():
    item = series(platform="researchr", track_hint="Research")
    values, _ = parsed("researchr", item, "first cycle")
    assert values["deadlines.paper"]["value"] == "2027-04-16T23:59:59-12:00"
    assert not values["deadlines.paper"]["tz_assumed"]
    assert parsed("researchr", item)[1][0][0] == "AMBIGUOUS_TRACK"
    joint, _ = parsed("joint", series(track_hint="Target"))
    assert joint["deadlines.paper"]["value"].startswith("2027-01-07")
    assert extraction_key(item, 2027, "x", None) != extraction_key(series(), 2027, "x", None)


def test_urls():
    item = series(url_pattern="https://abc{yy}.example.org/{year}/")
    assert urls(item, 2026) == ["https://abc26.example.org/2026/"]
    assert urls(item, 2027) == [URL]
    cfp = "https://example.org/2027/cfp/"
    item = series(url_pattern="https://example.org/{year}/", urls_by_year={"2027":[cfp]})
    assert homepage(item, 2027) == URL
    assert urls(item, 2027) == [cfp]
    soup = BeautifulSoup("<title>Example 2026</title>", "lxml")
    assert not matches_year(soup, URL, 2027, False, set())
    assert not matches_year(soup, URL, 2026, False, set())
    assert not matches_year(soup, "https://abc27.example.org", 2026, True, set())
    assert not matches_year(soup, URL, 2027, False, {URL})
    probes = {}
    assert list(probe_years(NOW, probes)) == [2026, 2027, 2028]
    assert len(list(probe_years(NOW, probes))) == 2
    assert len(list(probe_years(NOW + timedelta(days=7), probes))) == 3
    old = {"conference_dates":{"end":"2026-12-16"}}
    assert not eligible(old, NOW.date())
    assert eligible(old, NOW.date(), True)
    assert not eligible(old, NOW.date() + timedelta(days=365), True)


def test_failures():
    page = dict(ever_succeeded=False)
    for status in ("not_published", "transient", "transient"):
        record(page, NOW.isoformat(), status)
    assert page["consecutive_transient"] == 2
    record(page, NOW.isoformat(), "ok")
    record(page, NOW.isoformat(), "not_published")
    assert page["last_status"] == "failed"
    assert page["consecutive_transient"] == 0


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.http.time.sleep", lambda _: None)
    data = tmp_path / "data"
    data.mkdir()
    (data / "watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[series().model_dump(mode="json")])))
    (data / "overrides.json").write_bytes((DATA / "overrides.json").read_bytes())
    return tmp_path


def run(root, n, body=None, status=200, dry=False):
    with responses.RequestsMock() as mock:
        mock.get("https://example.org/robots.txt", status=404)
        mock.get(URL, body=body or fixture("dates"), status=status, content_type="text/html")
        pipeline = Pipeline(root, NOW + timedelta(days=n), Client(), False)
        report = pipeline.run(dry_run=dry)
        if status == 200:
            assert not report["errors"]
        return pipeline.editions["sample-2027"], report


def test_pipeline(project):
    first, _ = run(project, 0, dry=True)
    assert not (project / "cache").exists()
    assert len(first["deadline_history"]) == 1
    assert first["conference_dates"]["end"] == "2027-07-23"
    first, _ = run(project, 0)
    second, _ = run(project, 1)
    assert len(second["deadline_history"]) == 1
    assert generate([first]) == generate([second])
    events = Calendar.from_ical(generate([first])).walk("VEVENT")
    assert len(events) == 4
    paper = next(e for e in events if "-paper@" in e["UID"])
    assert "DTEND" not in paper and "DURATION" not in paper
    assert paper.decoded("DTSTART") == datetime(2027, 1, 23, 11, 59, 59, tzinfo=UTC)
    changed, report = run(project, 2, fixture("dates").replace("22,", "29,"))
    assert len(changed["deadline_history"]) == 2
    assert any(q["kind"] == "page_changed" for q in report["review_queue"])
    for n in range(3, 6):
        failed, report = run(project, n, status=503)
        assert failed["deadlines"] == changed["deadlines"]
    assert any(q["kind"] == "fetch_failing" for q in report["review_queue"])


def test_override(project):
    original, _ = run(project, 0)
    path = project / "data/overrides.json"
    edit = dict(input=None, by="test", at=NOW.isoformat())
    override = dict(series_id="sample", year=2027, cycle=None, create=False,
                    fields={"deadlines.paper":edit})
    path.write_text(json.dumps(dict(schema_version=4, editions={"sample-2027": override})))
    cleared, _ = run(project, 1)
    assert cleared["deadlines"]["paper"] is None
    path.write_bytes((DATA / "overrides.json").read_bytes())
    restored, _ = run(project, 2)
    assert restored["deadlines"] == original["deadlines"]
    assert restored["deadline_history"] == original["deadline_history"]


def test_conflict():
    item = parsed("dates", series())[0]["deadlines.paper"]
    later = dict(item, value="2027-02-03T23:59:59-12:00")
    assert choose([item, later]) == later
    later["_extended"] = False
    assert choose([item, later]) is None


def test_joint_table_takes_priority_over_other_conference_prose():
    text = """Event | Other | Target
Submission | Other May 28 | Target Oct 15
Notification | Other Aug 6 | Target Dec 22
Submission deadline for Other: May 28, 2026
Main conferences (April 12–15, 2027)
All the dates are AoE."""
    values, warnings = parse(text, series(track_hint="Target"), 2027, None, URL)
    assert not warnings
    assert values["deadlines.paper"]["value"] == "2026-10-15T23:59:59-12:00"
    assert values["deadlines.notification"]["value"] == "2026-12-22"


def test_pause_and_delete(project):
    first, _ = run(project, 0)
    path = project / "data/watchlist.json"
    watch = json.loads(path.read_bytes())
    watch["series"][0]["active"] = False
    path.write_text(json.dumps(watch))
    with responses.RequestsMock():
        pipeline = Pipeline(project, NOW + timedelta(days=20), Client(), False)
        status = pipeline.run()
        assert not status["errors"] and not status["review_queue"]
        paused = pipeline.editions["sample-2027"]
        assert paused["deadlines"] == first["deadlines"]
        assert not paused["meta"]["monitoring"]
        assert not Calendar.from_ical(generate([paused])).walk("VEVENT")
        watch["series"] = []
        path.write_text(json.dumps(watch))
        assert Pipeline(project, NOW, Client(), False).run()["counts"]["editions"] == 0


def test_manual_edition(project):
    path = project / "data/overrides.json"
    edit = dict(input=dict(date="2026-12-20", time="17:00", tz_label="JST"),
                by="test", at=NOW.isoformat())
    item = dict(series_id="sample", year=2027, cycle=None, create=True,
                fields={"deadlines.paper":edit})
    path.write_text(json.dumps(dict(schema_version=4, editions={"sample-2027":item})))
    edition, report = run(project, 0, status=404)
    assert edition["deadlines"]["paper"]["value"].endswith("+09:00")
    assert any(q["kind"] == "unconfirmed" for q in report["review_queue"])


def test_robots(project):
    with responses.RequestsMock() as mock:
        mock.get("https://example.org/robots.txt", body="User-agent: *\nDisallow: /2027/")
        status = Pipeline(project, NOW, Client(), False).run()
        assert len(mock.calls) == 1
        assert status["counts"]["editions"] == 0
        assert status["errors"][0]["stage"] == "fetch"


def test_stale(project):
    run(project, 0)
    edition, _ = run(project, 15, status=503)
    assert any(w["code"] == "STALE_SOURCE" for w in edition["meta"]["validation_warnings"])


def test_transient(project):
    for n in range(7):
        with responses.RequestsMock() as mock:
            mock.get("https://example.org/robots.txt", status=404)
            mock.get(URL, status=503)
            status = Pipeline(project, NOW + timedelta(days=n), Client(), False).run()
            assert len(mock.calls) == 3
            assert any(q["kind"] == "fetch_transient" for q in status["review_queue"]) == (n == 6)


@responses.activate
def test_researchr_home_completes_event_details(project):
    dates = "https://conf.researchr.org/dates/sample-2027"
    home = "https://conf.researchr.org/home/sample-2027"
    item = series(platform="researchr", track_hint="Research", tags=["Testing"],
                  url_pattern="https://conf.researchr.org/dates/sample-{year}",
                  urls_by_year={}, page_candidates=[""])
    (project / "data/watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json")])))
    responses.get("https://conf.researchr.org/robots.txt", status=404)
    responses.get("https://conf.researchr.org/dates/sample-2026", status=404)
    responses.get("https://conf.researchr.org/home/sample-2026", status=404)
    responses.get("https://conf.researchr.org/dates/sample-2028", status=404)
    responses.get("https://conf.researchr.org/home/sample-2028", status=404)
    responses.get(dates, body="""<h1>Sample 2027</h1><table><tr>
        <td>Fri 16 Apr 2027</td><td>Research</td><td>Paper submission</td>
        </tr></table>""")
    responses.get(home, body="""<h1>Sample 2027</h1>
        <p>Sun 26 September - Fri 1 October 2027 Sample City, Japan</p>
        <p>Venue: Example Convention Center</p>
        <p>Paper submission: April 23, 2027 (AoE)</p>""")

    pipeline = Pipeline(project, NOW, Client(), False, no_llm=True)
    pipeline.run()
    edition = pipeline.editions["sample-2027"]
    assert edition["deadlines"]["paper"]["value"] == "2027-04-16T23:59:59-12:00"
    assert "TZ_ASSUMED" not in {w["code"] for w in edition["meta"]["validation_warnings"]}
    assert edition["conference_dates"]["start"] == "2027-09-26"
    assert edition["conference_dates"]["end"] == "2027-10-01"
    assert (edition["venue"], edition["city"], edition["country"]) == (
        "Example Convention Center", "Sample City", "Japan")
    assert edition["tags"] == ["Testing"]
    assert edition["urls"] == {"home":home, "cfp":dates}


def test_deadlines_from_date_cards_with_nested_headings():
    html = """<h5>Important Dates</h5><ul>
      <li><h6><time datetime="2027-04-06">April 6, 2027</time></h6><span>Abstract due</span></li>
      <li><h6><time datetime="2027-04-20">April 20, 2027</time></h6><span>Regular and Short papers due</span></li>
      <li><h6><time datetime="2027-05-13">May 13, 2027</time></h6><span>Workshop papers due</span></li>
      <li><h6><time datetime="2027-05-30">May 30, 2027</time></h6><span>Author notification (regular and short papers)</span></li>
      <li><h6><time datetime="2027-06-13">June 13, 2027</time></h6><span>Author notification (except for regular and short papers)</span></li>
    </ul>"""
    text, _ = extract(BeautifulSoup(html, "lxml"))
    values, warnings = parse(text, series(), 2027, None, URL)
    assert warnings == []
    assert values["deadlines.abstract"]["value"] == "2027-04-06T23:59:59-12:00"
    assert values["deadlines.paper"]["value"] == "2027-04-20T23:59:59-12:00"
    assert values["deadlines.notification"]["value"] == "2027-05-30"


def test_series_metadata_is_extracted_and_preserves_manual_values(project):
    watchlist = project / "data/watchlist.json"
    item = series(acronym="SAMPLE", full_name="SAMPLE", categories=["OTHER"], auto_metadata=True)

    def save_watchlist(item):
        watchlist.write_text(json.dumps(dict(schema_version=4, series=[item.model_dump(mode="json")])))

    save_watchlist(item)
    html = """<title>SAMPLE 2027</title>
      <meta name="keywords" content="software testing, test automation">
      <h1>2027 International Conference on Software Engineering (SAMPLE)</h1>
      <p>Paper submission: April 20, 2027 (AoE)</p>"""
    first, _ = run(project, 0, html)
    assert first["full_name"] == "International Conference on Software Engineering"
    assert first["categories"] == ["SE"]
    assert first["tags"] == ["software testing", "test automation"]

    save_watchlist(item.model_copy(update=dict(full_name="Manual name", categories=["FM"], tags=["Manual tag"])))
    second, _ = run(project, 1, status=503)
    assert second["full_name"] == "Manual name"
    assert second["categories"] == ["FM"]
    assert second["tags"] == ["Manual tag"]


def test_deadlines_from_description_list_and_ordinal_dates():
    html = """<h1>Sample 2027</h1><dl>
      <dt>Abstract submission</dt><dd>February 15, 2027 (AoE)</dd>
      <dt>Paper submission</dt><dd>February 22nd, 2027 (AoE)</dd>
      <dt>Author notification</dt><dd>April 20th, 2027</dd>
    </dl>"""
    text, _ = extract(BeautifulSoup(html, "lxml"))
    values, warnings = parse(text, series(), 2027, None, URL)
    assert warnings == []
    assert values["deadlines.abstract"]["value"] == "2027-02-15T23:59:59-12:00"
    assert values["deadlines.paper"]["value"] == "2027-02-22T23:59:59-12:00"
    assert values["deadlines.notification"]["value"] == "2027-04-20"


@responses.activate
def test_catalog_tracking_switches_to_verified_official_page(project):
    from scripts.catalogs import CCFDDL

    finder = "https://conffinder.com/conference/sample-2027"
    official = "https://sample.example.org/2027/"
    item = series(acronym="SAMPLE", track_catalogs=True, conffinder_by_year={"2027":finder}, urls_by_year={})
    (project / "data/watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json")])))

    def catalogs(link=None):
        responses.get("https://conffinder.com/robots.txt", status=404)
        responses.get("https://ccfddl.com/robots.txt", status=404)
        responses.get(CCFDDL, json=[dict(title="SAMPLE", confs=[
            dict(year=2027, date="July 5–9, 2027", place="Helsinki, Finland", link=link)])])
        event = {"@type":"Event", "startDate":"2027-07-05", "endDate":"2027-07-09",
                 "location":{"address":{"addressLocality":"Helsinki","addressCountry":"Finland"}}}
        responses.get(finder, body='<script type="application/ld+json">'+json.dumps(event)+'</script>')

    catalogs()
    first = Pipeline(project, NOW, Client(), False, no_llm=True)
    first.run()
    pending = first.editions["sample-2027"]
    assert pending["urls"] == {"home":None, "cfp":None}
    assert pending["conference_dates"]["source"] == "catalog"
    assert pending["conference_dates"]["source_url"] == finder
    assert (pending["city"], pending["country"]) == ("Helsinki", "Finland")
    assert pending["deadlines"]["paper"] is None

    responses.reset()
    catalogs(official)
    responses.get("https://sample.example.org/robots.txt", status=404)
    responses.get(official, body="""<h1>Sample 2027</h1>
        <p>Conference dates: July 6–9, 2027</p>
        <p>Paper submission: May 10, 2027 AoE</p>""")
    second = Pipeline(project, NOW + timedelta(days=1), Client(), False, no_llm=True)
    second.run()
    switched = second.editions["sample-2027"]
    assert switched["urls"]["home"] == official
    assert switched["conference_dates"]["start"] == "2027-07-06"
    assert switched["conference_dates"]["source"] == "generic"
    assert switched["deadlines"]["paper"]["source_url"] == official

    responses.reset()
    responses.get("https://ccfddl.com/robots.txt", status=404)
    responses.get(CCFDDL, json=[])
    responses.get("https://sample.example.org/robots.txt", status=404)
    responses.get(official, body="""<h1>Sample 2027</h1>
        <p>Paper submission: May 10, 2027 AoE</p>""")
    third = Pipeline(project, NOW + timedelta(days=2), Client(), False, no_llm=True)
    third.run()
    assert third.editions["sample-2027"]["urls"]["home"] == official
    assert all(call.request.url != finder for call in responses.calls)


def test_series_names_in_introductions_and_headings():
    from scripts.series_metadata import extract_metadata

    cases = [
        ("VMCAI", "<p>The 28th International Conference on Verification, Model Checking, and Abstract Interpretation (VMCAI) welcomes submissions.</p>",
         "International Conference on Verification, Model Checking, and Abstract Interpretation"),
        ("FORMATS", "<p>FORMATS, the International Conference on Formal Modeling and Analysis of Timed Systems, aims to promote research.</p>",
         "International Conference on Formal Modeling and Analysis of Timed Systems"),
        ("FMCAD", "<h1>Formal Methods in Computer-Aided Design 2027</h1>",
         "Formal Methods in Computer-Aided Design"),
        ("SEFM", "<title>SEFM 2026 | Website of the 24th International Conference on Software Engineering and Formal Methods</title>",
         "International Conference on Software Engineering and Formal Methods"),
    ]
    for acronym, html, expected in cases:
        assert extract_metadata(BeautifulSoup(html, "lxml"), acronym)["full_name"] == expected


def test_ended_edition_refreshes_metadata_without_recollecting_deadlines(project):
    item = series(acronym="SEFM", full_name="SEFM", categories=["OTHER"], auto_metadata=True)
    (project / "data/watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json")])))
    first, _ = run(project, 0)
    assert first["full_name"] == "SEFM"
    second, _ = run(project, 250, """<h1>SEFM 2027</h1>
        <p>International Conference on Software Engineering and Formal Methods (SEFM)</p>""")
    assert second["full_name"] == "International Conference on Software Engineering and Formal Methods"
    assert second["deadlines"] == first["deadlines"]
