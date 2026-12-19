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


@responses.activate
def test_domestic_pipeline_uses_separate_data_and_round_urls(project):
    domestic = project / "data/domestic"
    domestic.mkdir()
    item = series(urls_by_year={})
    (domestic / "watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json")])))
    first = URL + "round1"
    second = URL + "round2"
    audit = dict(by="test", at=NOW.isoformat())
    overrides = {f"sample-2027-c{i}":dict(create=True, series_id="sample", year=2027, cycle=i,
                                         fields={"urls.home":dict(audit, input=url)})
                 for i, url in enumerate((first, second), 1)}
    (domestic / "overrides.json").write_text(json.dumps(dict(schema_version=4, editions=overrides)))
    responses.get("https://example.org/robots.txt", status=404)
    for url, month in ((first, 2), (second, 4)):
        responses.get(url, body=f"""<h1>研究会 2027</h1><table>
          <tr><th>会期</th><td>2027年{month}月20日〜21日</td></tr>
          <tr><th>発表申込締切</th><td>{month}月5日 17:00</td></tr>
          <tr><th>原稿提出締切</th><td>{month}月10日</td></tr>
          <tr><th>参加登録締切</th><td>{month}月1日</td></tr>
          <tr><th>会場</th><td>中央会議室</td></tr>
          </table>""")

    pipeline = Pipeline(project, NOW, Client(), False, domestic=True)
    report = pipeline.run()
    assert not report["errors"]
    assert not (project / "data/conferences.json").exists()
    assert (project / "cache/domestic/state.json").exists()
    for event, month in zip(pipeline.editions.values(), (2, 4), strict=True):
        assert event["deadlines"]["presentation"]["value"] == f"2027-{month:02d}-05T17:00:00+09:00"
        assert event["deadlines"]["manuscript"]["time_assumed"]
        assert event["deadlines"]["registration"]["value"] == f"2027-{month:02d}-01T23:59:59+09:00"
        assert event["conference_dates"]["end"] == f"2027-{month:02d}-21"
        assert event["venue"] == "中央会議室"
    events = Calendar.from_ical((domestic / "calendar.ics").read_bytes()).walk("VEVENT")
    assert len(events) == 8
    assert all(str(event["uid"]).startswith("domestic-") for event in events)
    registration = next(event for event in events if "参加登録" in event["summary"])
    assert registration["dtstart"].params["VALUE"] == "DATE"


@responses.activate
def test_domestic_ieice_schedule_tracks_distinct_meetings_and_survives_failure(project):
    domestic = project / "data/domestic"
    domestic.mkdir()
    url = "https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&lang=jpn"
    past = "https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&tgs_regid=first"
    item = series(domestic_source="ieice", ieice_schedule=url, urls_by_year={})
    (domestic / "watchlist.json").write_text(json.dumps(dict(schema_version=4, series=[item.model_dump(mode="json")])))
    (domestic / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    responses.get("https://ken.ieice.org/robots.txt", status=404)
    responses.get(url, body=f"""<table><tr>
      <th>開催日</th><th>開催地</th><th>テーマ</th><th>共催/併催</th><th>発表申込締切</th><th>選択してください</th>
      </tr><tr><td>2026年12月10日(木)<br>- 12月11日(金)</td><td><a href="/">第一会場</a></td>
      <td>研究テーマA</td><td></td><td>[<s>10月13日(火)</s>]</td><td><a href="{past}">開催プログラム</a></td>
      </tr><tr><td>2027年3月4日(木)<br>- 3月6日(土)</td><td><a href="/">第二会場</a></td>
      <td>研究テーマB</td><td></td><td>[1月8日(金)]</td><td>
      <a href="/ken/form/index.php?tgid=IEICE-SS&amp;tgs_regid=second">発表申込受付中</a></td></tr></table>""")
    pipeline = Pipeline(project, NOW, Client(), False, domestic=True)
    pipeline.run()
    by_year = {e["year"]:e for e in pipeline.editions.values()}
    assert by_year[2026]["deadlines"]["presentation"]["value"] == "2026-10-13T23:59:59+09:00"
    upcoming = by_year[2027]
    assert upcoming["conference_dates"]["end"] == "2027-03-06"
    assert upcoming["venue"] == "第二会場"
    assert upcoming["event_title"] == "研究テーマB"
    assert upcoming["deadlines"]["manuscript"] is None
    assert all("form/index.php" not in call.request.url for call in responses.calls)
    responses.replace(responses.GET, url, status=403)
    retry = Pipeline(project, NOW + timedelta(days=1), Client(), False, domestic=True)
    report = retry.run()
    assert report["errors"][0]["stage"] == "schedule"
    assert retry.editions[upcoming["id"]]["conference_dates"] == upcoming["conference_dates"]


@responses.activate
def test_domestic_ipsj_calendar_matches_group_and_follows_event_details(project):
    from scripts.domestic_schedule import IPSJ_CALENDAR

    domestic = project / "data/domestic"
    domestic.mkdir()
    items = [series(series_id="dbs", acronym="DBS", domestic_source="ipsj", urls_by_year={}),
             series(series_id="ai", acronym="AI", domestic_source="ipsj", urls_by_year={})]
    (domestic / "watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json") for item in items])))
    (domestic / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    responses.get("https://www.ipsj.or.jp/robots.txt", status=404)
    responses.get(IPSJ_CALENDAR, body="""<strong>2027年</strong><table><tr>
      <td>開催日</td><td>名称</td><td>論文等応募締切日</td><td>参加締切日</td><td>開催地</td></tr>
      <tr><td>1月20日(水)～1月21日(木)</td><td><a href="/kenkyukai/event/dbs184.html">〔DBS184IFAT165〕合同研究発表会</a></td>
      <td>11月16日(月)</td><td>当日可 ※早期割引は12/23迄</td><td>〔関西〕第一会場</td></tr>
      <tr><td>1月25日(月)</td><td>AIシンポジウム</td><td>11月5日(木)</td><td>1月15日(金)</td><td>第二会場</td></tr></table>""")
    detail = "https://www.ipsj.or.jp/kenkyukai/event/dbs184.html"
    responses.get(detail, body='<h1>DBS研究発表会 2027</h1><p>原稿締切: 2026年12月14日 17:00</p>')
    pipeline = Pipeline(project, NOW, Client(), False, domestic=True)
    report = pipeline.run()
    assert not report["errors"]
    records = {e["series_id"]: e for e in pipeline.editions.values()}
    assert records["dbs"]["deadlines"]["presentation"]["value"] == "2026-11-16T23:59:59+09:00"
    assert records["dbs"]["deadlines"]["manuscript"]["source_url"] == detail
    assert records["dbs"]["deadlines"]["registration"] is None
    assert records["ai"]["deadlines"]["manuscript"]["value"] == "2026-11-05T23:59:59+09:00"
    assert records["ai"]["deadlines"]["registration"]["value"] == "2027-01-15T23:59:59+09:00"
    assert sum(call.request.url == IPSJ_CALENDAR for call in responses.calls) == 1


def test_domestic_ieice_browser_snapshot_works_without_direct_access(project, monkeypatch):
    domestic = project / "data/domestic"
    domestic.mkdir()
    source = "https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&lang=jpn"
    item = series(domestic_source="ieice", ieice_schedule=source, urls_by_year={})
    (domestic / "watchlist.json").write_text(json.dumps(dict(schema_version=4, series=[item.model_dump(mode="json")])))
    (domestic / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    snapshot = project / "saved.html"
    snapshot.write_text("""<meta charset="utf-8"><table>
      <tr><td>開催日</td><td>開催地</td><td>テーマ</td><td>発表申込締切</td><td>選択してください</td></tr>
      <tr><td>2027年3月4日(木)<br>- 3月6日(土)</td><td><a href="https://okimu.jp/">沖縄県立博物館・美術館</a> (沖縄県)</td><td>研究会</td><td>[1月8日(金)]</td>
      <td><a href="https://ken.ieice.org/ken/program/index.php?tgs_regid=sample&amp;tgid=IEICE-SS">開催プログラム</a></td>
      </tr></table>""")
    client = Client()

    def no_network(url):
        pytest.fail(f"Browser snapshot unexpectedly requested {url}")

    monkeypatch.setattr(client, "get", no_network)
    pipeline = Pipeline(project, NOW, client, False, domestic=True, ieice_snapshots={source:snapshot})
    status = pipeline.run()
    assert status["errors"] == []
    edition, = pipeline.editions.values()
    assert (edition["city"], edition["prefecture"]) == ("那覇市", "沖縄県")
    assert edition["conference_dates"]["source_url"] == source
    assert edition["conference_dates"]["start"] == "2027-03-04"
    assert edition["deadlines"]["presentation"]["value"] == "2027-01-08T23:59:59+09:00"

    snapshot.write_text("<h1>403 Forbidden</h1>")
    retry = Pipeline(project, NOW, client, False, domestic=True, ieice_snapshots={source:snapshot})
    assert retry.run()["errors"][0]["stage"] == "schedule"
    assert retry.editions[edition["id"]]["conference_dates"] == edition["conference_dates"]


def test_domestic_ieice_browser_collects_live_html_through_adapter(project, monkeypatch):
    from types import SimpleNamespace
    from scripts.ieice_browser import IEICEBrowser

    domestic = project / "data/domestic"
    domestic.mkdir()
    source = "https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&lang=jpn"
    item = series(domestic_source="ieice", ieice_schedule=source, urls_by_year={})
    (domestic / "watchlist.json").write_text(json.dumps(dict(schema_version=4, series=[item.model_dump(mode="json")])))
    (domestic / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    html = """<table><tr><th>開催日</th><th>開催地</th><th>テーマ</th><th>発表申込締切</th></tr>
      <tr><td>2027年3月4日～6日</td><td>会議室</td><td>研究会</td><td>1月8日</td></tr></table>"""

    def browser_get(self, url):
        assert url == source
        return SimpleNamespace(url=url, content=html.encode(), encoding="UTF-8")

    client = Client()
    monkeypatch.setattr(client, "get", lambda url: pytest.fail(f"Unexpected direct request {url}"))
    monkeypatch.setattr(IEICEBrowser, "get", browser_get)
    pipeline = Pipeline(project, NOW, client, False, domestic=True, ieice_browser=True)
    assert pipeline.run()["errors"] == []
    edition, = pipeline.editions.values()
    assert edition["conference_dates"]["end"] == "2027-03-06"
    assert edition["deadlines"]["presentation"]["value"] == "2027-01-08T23:59:59+09:00"


@responses.activate
def test_jssst_uses_announced_website_and_switches_without_guessing(project):
    from scripts.jssst import JSSST_DIRECTORY

    domestic = project / "data/domestic"
    domestic.mkdir()
    item = series(series_id="jssst", domestic_source="jssst", urls_by_year={}, page_candidates=[""])
    (domestic / "watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json")])))
    (domestic / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    responses.get("https://www.jssst.or.jp/robots.txt", status=404)

    def directory(link=""):
        return f"""<div class="conf_list">
        <h3>日本ソフトウェア科学会第44回大会</h3><p class="date">2026/12/10</p>
        <p>2027年9月7日～9月9日</p>{link}</div>
        <div class="conf_list">
        <h3>日本ソフトウェア科学会第43回大会</h3><p class="date">2026/03/09</p>
        <p>大会ウェブサイト：<a href="https://annual.example/previous/">公式サイト</a></p>
        <p>2026年9月8日～9月10日</p></div>"""

    listing = responses.get(JSSST_DIRECTORY, body=directory())
    responses.get("https://annual.example/robots.txt", status=404)
    responses.get("https://annual.example/previous/", body="<h1>大会 2026</h1><p>会期: 2026年9月8日～9月10日</p>")
    first = Pipeline(project, NOW, Client(), False, domestic=True)
    assert not first.run()["errors"]
    assert set(first.editions) == {"jssst-2026"}
    assert {call.request.url for call in responses.calls} == {
        "https://www.jssst.or.jp/robots.txt", JSSST_DIRECTORY,
        "https://annual.example/robots.txt", "https://annual.example/previous/",
    }

    for slug in ("next", "official"):
        home = f"https://annual.example/{slug}/"
        listing.body = directory(f'<p>大会ウェブサイト：<a href="{home}">開催案内</a></p>')
        responses.get(home, body="<h1>大会 2027</h1><p>会期: 2027年9月7日～9月9日</p>"
                      "<p>発表申込: 2027年7月20日 17:00</p>")
        pipeline = Pipeline(project, NOW, Client(), False, domestic=True)
        assert not pipeline.run()["errors"]
        edition = pipeline.editions["jssst-2027"]
        assert edition["urls"]["home"] == home
        assert edition["conference_dates"]["start"] == "2027-09-07"
        assert edition["deadlines"]["presentation"]["source_url"] == home


@responses.activate
def test_domestic_schedule_backfills_ended_meeting_from_venue_access(project):
    domestic = project / "data/domestic"
    domestic.mkdir()
    source = "https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&lang=jpn"
    item = series(domestic_source="ieice", ieice_schedule=source, urls_by_year={})
    (domestic / "watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[item.model_dump(mode="json")])))
    (domestic / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    responses.get("https://ken.ieice.org/robots.txt", status=404)
    responses.get("https://venue.example/robots.txt", status=404)
    responses.get(source, body="""<table><tr><td>開催日</td><td>開催地</td><td>テーマ</td>
      <td>発表申込締切</td></tr><tr><td>2026年11月20日(金)</td>
      <td><a href="https://venue.example/">テスト会館</a> (神奈川県)</td>
      <td>研究会</td><td>10月1日(木)</td></tr></table>""")
    home = responses.get("https://venue.example/", status=503)
    first = Pipeline(project, NOW, Client(), False, domestic=True)
    assert not first.run()["errors"]
    edition, = first.editions.values()
    assert edition["city"] is None

    home.status = 200
    home.body = '<a href="/guide">交通アクセス</a>'
    access = "https://venue.example/guide"
    responses.get(access, body="<h1>交通アクセス</h1><p>〒210-0001 神奈川県川崎市川崎区本町1-2</p>")
    second = Pipeline(project, NOW, Client(), False, domestic=True)
    assert not second.run()["errors"]
    updated = second.editions[edition["id"]]
    assert (updated["city"], updated["prefecture"]) == ("川崎市", "神奈川県")
    assert second.state["auto_values"][edition["id"]]["city"]["generic"]["value"]["source_url"] == access
    assert updated["deadlines"] == edition["deadlines"]


def test_venue_access_ignores_ambiguous_addresses():
    from scripts.venue_access import geography

    source = "https://venue.example/guide"
    soup = BeautifulSoup("""<p>〒100-0001 東京都千代田区千代田1</p>
      <p>〒210-0001 神奈川県川崎市川崎区本町1-2</p>""", "lxml")
    assert geography(soup, source) == {}
    assert geography(soup, source, prefecture="神奈川県")["city"]["value"] == "川崎市"
