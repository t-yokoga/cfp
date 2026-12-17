import json

import pytest
import requests
import responses

from scripts import config
from scripts.llm.extract import Extractor, ExtractionResult, verified
from scripts.main import Pipeline, extraction_key
from scripts.http import Client
from .test_pipeline import NOW, URL, series

BODY = "Manuscripts must arrive January 22, 2027 (AoE)."
GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/test:generateContent"
OTHER = "https://example.org/chat/completions"


def answer(year=2027):
    paper = dict(date_text="January 22, 2027", time_text=None, tz_text="AoE", evidence=BODY)
    fields = dict(abstract=None, paper=paper, notification=None, conference_start=None, conference_end=None)
    return dict(page_is_for_year=year, cycles=[dict(cycle_label=None, fields=fields)], place_text=None)


def gemini(result):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}}]}


def compatible(result):
    return {"choices": [{"message": {"content": json.dumps(result)}}]}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDERS", ("gemini", "compatible"))
    monkeypatch.setattr(config, "LLM_MAX_CALLS", 20)
    monkeypatch.setenv("GEMINI_MODEL", "test")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-test-key")
    monkeypatch.setenv("COMPATIBLE_URL", OTHER)
    monkeypatch.setenv("COMPATIBLE_MODEL", "test2")
    monkeypatch.setenv("COMPATIBLE_API_KEY", "other-test-key")


def ask(extractor, cache, context="a"):
    return extractor.extract(series(), 2027, BODY, NOW, cache, context, URL)


@pytest.mark.parametrize("bad", [
    {"evidence": "Unrelated January 22, 2027"},
    {"date_text": "January 23, 2027"},
    {"date_text": "Manuscripts"},
    {"time_text": "18:00"},
    {"tz_text": "UTC"},
])
def test_reject_field(bad):
    raw = answer()
    raw["cycles"][0]["fields"]["paper"].update(bad)
    result = ExtractionResult.model_validate(raw)
    values, issues = verified(result, None, BODY, 2027, URL, {})
    assert not values
    assert issues == [["LLM_EVIDENCE_REJECTED", "deadlines.paper"]]


@responses.activate
def test_budget_and_caching(monkeypatch):
    monkeypatch.setattr(config, "LLM_MAX_CALLS", 1)
    responses.post(GEMINI, json=gemini(answer()))
    client = Extractor()
    cache = {}
    assert ask(client, cache) == ask(client, cache)
    assert ask(client, cache, "different") is None
    assert client.stats["skipped_pages"] == 1
    assert len(responses.calls) == 1
    request = responses.calls[0].request
    assert request.headers["x-goog-api-key"] == "secret-test-key"
    assert "secret-test-key" not in str(cache) + request.url + str(request.body)
    cfg = json.loads(request.body)["generationConfig"]
    assert cfg["responseMimeType"] == "application/json"
    assert "cycles" in cfg["responseJsonSchema"]["properties"]


@pytest.mark.parametrize("failure", [429, 503, "timeout", "year", "schema", "invalid"])
@responses.activate
def test_failover(failure):
    if isinstance(failure, int):
        responses.post(GEMINI, status=failure)
    elif failure == "timeout":
        responses.post(GEMINI, body=requests.Timeout())
    elif failure == "invalid":
        responses.post(GEMINI, body="broken")
    else:
        responses.post(GEMINI, json=gemini(answer(2026) if failure == "year" else {}))
    responses.post(OTHER, json=compatible(answer()))
    client = Extractor()
    assert ask(client, {}).page_is_for_year == 2027
    assert client.stats["calls"] == {"gemini": 1, "compatible": 1}
    if failure == 429:
        assert client.stats["rate_limited"] == ["gemini"]
        assert ask(client, {}, "next")
        assert client.stats["calls"]["gemini"] == 1


@responses.activate
def test_json_mode(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDERS", ("compatible",))
    responses.post(OTHER, status=400, body="json_schema unsupported")
    responses.post(OTHER, json=compatible(answer()))
    client = Extractor()
    assert ask(client, {})
    modes = [json.loads(c.request.body)["response_format"]["type"] for c in responses.calls]
    assert modes == ["json_schema", "json_object"]
    assert client.stats["calls"]["compatible"] == 2


def test_config(monkeypatch):
    item = series()
    def key():
        return extraction_key(item, 2027, "hash", None, Extractor().context)
    initial = key()
    monkeypatch.setattr(config, "LLM_PROVIDERS", ("compatible", "gemini"))
    reordered = key()
    monkeypatch.setenv("GEMINI_MODEL", "changed")
    changed = key()
    monkeypatch.setattr(config, "LLM_MAX_INPUT_CHARS", 100)
    assert len({initial, reordered, changed, key()}) == 4
    assert not Extractor(enabled=False).providers
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("COMPATIBLE_MODEL")
    assert not Extractor().providers


@responses.activate
def test_pipeline_retry_and_no_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.http.time.sleep", lambda _: None)
    data = tmp_path / "data"
    data.mkdir()
    (data / "watchlist.json").write_text(json.dumps(
        dict(schema_version=4, series=[series().model_dump(mode="json")])))
    (data / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    responses.get("https://example.org/robots.txt", status=404)
    responses.get(URL, body=f"<p>Abstract submission: January 10, 2027</p><p>{BODY}</p>")
    responses.post(GEMINI, status=503)
    responses.post(OTHER, status=503)
    raw = answer()
    fields = raw["cycles"][0]["fields"]
    fields["abstract"] = fields["paper"]
    responses.post(GEMINI, json=gemini(raw))

    def collect(disabled=False):
        client = Pipeline(tmp_path, NOW, Client(), False, no_llm=disabled)
        status = client.run()
        assert not status["errors"]
        return client, client.editions["sample-2027"]["deadlines"], status["llm"]["calls"]

    disabled, dates, calls = collect(True)
    assert not dates["paper"] and not sum(calls.values())
    failed, dates, calls = collect()
    assert sum(calls.values()) == 2
    assert not dates["paper"] and not failed.state["llm_cache"]
    assert len(failed.state["extractions"]) == len(disabled.state["extractions"])
    success, dates, calls = collect()
    assert dates["paper"]["source"] == "llm"
    assert dates["paper"]["time_assumed"] and not dates["paper"]["tz_assumed"]
    assert dates["abstract"]["source"] == "generic"
    assert sum(calls.values()) == 1
    assert not sum(collect()[2].values())
    assert "secret-test-key" not in json.dumps(success.state)


def test_rule_success(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "overrides.json").write_text('{"schema_version":4,"editions":{}}')
    pipeline = Pipeline(tmp_path, NOW, Client(), False)
    parsed, success = pipeline.extract_page(series(), 2027, None,
        "Paper submission: January 22, 2027 (AoE)", URL, "hash")
    assert success and parsed[0]["deadlines.paper"]["source"] == "generic"
    assert not sum(pipeline.llm.stats["calls"].values())


@responses.activate
def test_multiple_cycles_share_one_request():
    item = series(cycle_hints=["round one", "round two"])
    raw = answer()
    fields = raw["cycles"][0]["fields"]
    raw["cycles"] = [dict(cycle_label=label, fields=fields) for label in item.cycle_hints]
    responses.post(GEMINI, json=gemini(raw))
    cache = {}
    client = Extractor()
    for label in item.cycle_hints:
        result = client.extract(item, 2027, BODY, NOW, cache, "shared", URL)
        values, issues = verified(result, label, BODY, 2027, URL, {})
        assert values["deadlines.paper"]["source"] == "llm" and not issues
    assert len(responses.calls) == 1


@responses.activate
def test_input_limit(monkeypatch):
    monkeypatch.setattr(config, "LLM_MAX_INPUT_CHARS", 12)
    responses.post(GEMINI, json=gemini(answer()))
    result = ask(Extractor(), {})
    prompt = json.loads(responses.calls[0].request.body)["contents"][0]["parts"][0]["text"]
    assert BODY[:12] in prompt and BODY not in prompt
    values, issues = verified(result, None, BODY[:12], 2027, URL, {})
    assert not values and issues
