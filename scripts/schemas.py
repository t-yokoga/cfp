import hashlib
import json
import unicodedata
from datetime import date as Date, datetime
from typing import Annotated, Literal

from pydantic import (AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field,
                      HttpUrl, PositiveInt, field_validator, model_validator)

from .config import DOMESTIC_FIELDS, ENUMS
from .timeutil import utc

SeriesId = Annotated[str, Field(pattern=r"^[a-z0-9-]+$")]
Rank = Literal["A*", "A", "B", "C"]
Text = Annotated[str, Field(min_length=1)]
Tag = Annotated[str, Field(min_length=1, max_length=40)]


def check_url(value):
    HttpUrl(value)
    return value


URL = Annotated[str, AfterValidator(check_url)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Rankings(Model):
    icore: Rank | None
    ccf: Rank | None


class Series(Model):
    series_id: SeriesId
    acronym: Text
    full_name: Text
    tags: list[Tag] = Field(default_factory=list)
    categories: list[Literal[*ENUMS["categories"]]] = Field(min_length=1)
    active: bool
    auto_metadata: bool = False
    track_catalogs: bool = False
    domestic_source: Literal["url_pattern", "ieice", "ipsj", "jssst"] = "url_pattern"
    ieice_schedule: URL | None = None
    ipsj_match: Text | None = None
    ipsj_submission: Literal["presentation", "manuscript"] | None = None
    conffinder_by_year: dict[Annotated[str, Field(pattern=r"^\d{4}$")], URL] = Field(default_factory=dict)
    rankings: Rankings
    platform: Literal[*ENUMS["platforms"]]
    url_pattern: str | None
    page_candidates: list[str]
    urls_by_year: dict[Annotated[str, Field(pattern=r"^\d{4}$")], list[URL]]
    track_hint: str | None
    cycle_hints: list[Text] | None
    note: str | None
    updated_at: AwareDatetime
    updated_by: Text

    @model_validator(mode="after")
    def validate_domestic_source(self):
        if self.domestic_source == "ieice":
            from .domestic_schedule import ieice_url
            if not self.ieice_schedule or not ieice_url(self.ieice_schedule):
                raise ValueError("Expected an IEICE group programme URL")
        return self

    @field_validator("conffinder_by_year")
    @classmethod
    def conference_listings(cls, value):
        from .catalogs import is_conffinder
        if not all(is_conffinder(url) for url in value.values()):
            raise ValueError("Expected ConfFinder conference detail URLs")
        return value

    @field_validator("url_pattern")
    @classmethod
    def pattern(cls, value):
        if value is not None:
            expanded = value.replace("{year}", "2027").replace("{yy}", "27")
            if expanded == value or "{" in expanded or "}" in expanded:
                raise ValueError("Expected {year} or {yy}")
            check_url(expanded)
        return value


class Watchlist(Model):
    schema_version: Literal[4]
    series: list[Series]

    @model_validator(mode="after")
    def unique_ids(self):
        if len({item.series_id for item in self.series}) != len(self.series):
            raise ValueError("Duplicate series_id")
        return self


class NotificationInput(Model):
    date: Date


class DeadlineInput(NotificationInput):
    time: Annotated[str, Field(pattern=r"^(([01]\d|2[0-3]):[0-5]\d|24:00)$")] | None
    tz_label: Literal[*[entry["label"] for entry in ENUMS["tz_labels"]]] | None


class Period(Model):
    start: Date
    end: Date

    @model_validator(mode="after")
    def ordered(self):
        if self.end < self.start:
            raise ValueError("End precedes start")
        return self


class Audit(Model):
    at: AwareDatetime
    by: Text


class Confirmation(Audit):
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class Edit(Audit):
    input: DeadlineInput | NotificationInput | Period | str | None


INPUTS = {
    "deadlines.abstract": DeadlineInput, "deadlines.paper": DeadlineInput,
    "deadlines.notification": NotificationInput, "conference_dates": Period,
    **{"deadlines." + name: DeadlineInput for name in DOMESTIC_FIELDS},
    "place": str, "venue": str, "city": str, "prefecture": str, "country": str, "urls.cfp": str, "urls.home": str,
}


class Override(Model):
    create: bool
    series_id: SeriesId
    year: int = Field(ge=1000, le=9999)
    cycle: PositiveInt | None
    occurrence_id: Annotated[str, Field(pattern=r"^[a-f0-9]{16}$")] | None = None
    fields: dict[str, Edit]
    confirmed: Confirmation | None = None
    note: str | None = None

    @field_validator("fields")
    @classmethod
    def validate_inputs(cls, fields):
        for key, edit in fields.items():
            value = edit.input
            if key not in INPUTS or (value is not None and type(value) is not INPUTS[key]):
                raise ValueError(f"Invalid override: {key}")
            if value is None:
                continue
            if key.startswith("urls."):
                check_url(value)
            elif key in ("place", "venue", "city", "prefecture", "country"):
                edit.input = unicodedata.normalize("NFC", value.strip())
                if not 1 <= len(edit.input) <= 100:
                    raise ValueError("Place exceeds 100 characters")
        return fields


class Overrides(Model):
    schema_version: Literal[4]
    editions: dict[str, Override]

    @model_validator(mode="after")
    def verify_ids(self):
        for key, item in self.editions.items():
            suffix = f"-e{item.occurrence_id}" if item.occurrence_id else f"-c{item.cycle}" if item.cycle else ""
            if key != f"{item.series_id}-{item.year}{suffix}":
                raise ValueError(f"Inconsistent edition ID: {key}")
        return self


class WarningRecord(Model):
    code: str
    level: Literal["warn", "info"]
    field: str | None
    message: Text

    @model_validator(mode="after")
    def verify_level(self):
        if ENUMS["warning_codes"].get(self.code) != self.level:
            raise ValueError("Invalid warning code or level")
        return self


def canonical_json(value):
    def normalize(item):
        if isinstance(item, str):
            return unicodedata.normalize("NFC", item)
        if isinstance(item, dict):
            return {normalize(k): normalize(v) for k, v in item.items()}
        if isinstance(item, list):
            return [normalize(v) for v in item]
        return item
    return json.dumps(normalize(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def snapshot_hash(edition):
    period = edition.get("conference_dates")
    dates = {key: period[key] for key in ("start", "end")} if period else None
    deadlines = {}
    for key in (*ENUMS["deadline_fields"], *(key for key in DOMESTIC_FIELDS if key in edition["deadlines"])):
        item = edition["deadlines"].get(key)
        if not item:
            deadlines[key] = None
        elif key == "notification":
            deadlines[key] = {"date": item["value"], "precision": "date"}
        else:
            instant = utc(datetime.fromisoformat(item["value"]))
            deadlines[key] = dict(utc=instant.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  precision="datetime", time_assumed=item["time_assumed"],
                                  tz_assumed=item["tz_assumed"])
    encoded = canonical_json(dict(deadlines=deadlines, conference_dates=dates))
    return hashlib.sha256(encoded.encode()).hexdigest()


class Evidence(Model):
    source: Literal[*ENUMS["sources"]]
    evidence: Annotated[str, Field(max_length=200)] | None
    source_url: URL | None = None


class Deadline(Evidence):
    value: AwareDatetime
    precision: Literal["datetime"]
    tz_label: Text
    time_assumed: bool
    tz_assumed: bool


class Notification(Evidence):
    value: Date
    precision: Literal["date"]


class Deadlines(Model):
    abstract: Deadline | None
    paper: Deadline | None
    notification: Notification | None
    presentation: Deadline | None = None
    manuscript: Deadline | None = None
    registration: Deadline | None = None


class History(Evidence):
    field: Literal["abstract", "paper", *DOMESTIC_FIELDS]
    old: AwareDatetime
    new: AwareDatetime
    kind: Literal["extension", "earlier"]
    detected_at: AwareDatetime


class Metadata(Model):
    status: Literal["announced", "tba"]
    monitoring: bool
    sources: list[Literal[*ENUMS["sources"]]]
    confirmed: bool
    last_checked: AwareDatetime | None
    last_changed: AwareDatetime
    field_versions: dict[str, Annotated[int, Field(ge=0)]]
    validation_warnings: list[WarningRecord]


class ConferenceDates(Period, Evidence):
    pass


class Links(Model):
    home: URL | None
    cfp: URL | None


class Edition(Model):
    id: str
    series_id: SeriesId
    acronym: Text
    full_name: Text
    year: int
    cycle: PositiveInt | None
    occurrence_id: Annotated[str, Field(pattern=r"^[a-f0-9]{16}$")] | None = None
    event_title: Text | None = None
    tags: list[Tag] = Field(default_factory=list)
    categories: list[Literal[*ENUMS["categories"]]]
    rankings: Rankings
    deadlines: Deadlines
    deadline_history: list[History]
    conference_dates: ConferenceDates | None
    place: str | None
    place_source: Literal[*ENUMS["sources"]] | None = None
    venue: str | None = None
    city: str | None = None
    prefecture: str | None = None
    country: str | None = None
    urls: Links
    meta: Metadata


class Conferences(Model):
    schema_version: Literal[4]
    generated_at: AwareDatetime
    editions: list[Edition]


class RunStatus(Model):
    last_run: AwareDatetime
    run_url: URL | None
    counts: dict[str, int]
    llm: dict
    review_queue: list[dict]
    errors: list[dict]


class PageState(Model):
    key: str
    final_url: URL | None
    content_hash: str | None
    prev_hash: str | None
    changed_at: AwareDatetime | None
    fetched_at: AwareDatetime
    ever_succeeded: bool
    last_success_at: AwareDatetime | None
    last_status: Literal["ok", "not_published", "transient", "failed"]
    consecutive_failures: int = Field(ge=0)
    consecutive_transient: int = Field(ge=0)


class CacheState(Model):
    schema_version: Literal[4] = 4
    pages: dict[URL, PageState] = Field(default_factory=dict)
    extractions: dict[str, dict] = Field(default_factory=dict)
    auto_values: dict[str, dict] = Field(default_factory=dict)
    series_metadata: dict[SeriesId, dict] = Field(default_factory=dict)
    probes: dict[SeriesId, dict[str, AwareDatetime]] = Field(default_factory=dict)
    llm_cache: dict[str, dict] = Field(default_factory=dict)
