"""Read series metadata from the configured conference pages."""
import re

from .config import ENUMS

VERSION = 2
NAME = re.compile(r"\b(?:conference|symposium|workshop|congress) (?:on|in|for|of)\b", re.I)
NAME_PREFIX = re.compile(r"^(?:website of\s+|welcome to\s+|the\s+|\d+(?:st|nd|rd|th)\s+|20\d\d\s+)+", re.I)
JOINERS = {"a", "and", "for", "in", "of", "on", "the", "to"}
CATEGORIES = {
    "FM": r"formal methods|formal verification|formal model(?:l)?ing|model checking|automated reasoning|satisfiability testing",
    "SE": r"software engineering|software language engineering|software quality|software testing|software maintenance",
    "PL": r"programming languages?|software language engineering|compilers?|programming language design",
    "DEP": r"dependability|dependable (?:computing|systems)|fault tolerance|reliability",
    "AI": r"artificial intelligence",
    "ML": r"machine learning|deep learning",
    "SEC": r"security|cryptography|privacy",
    "SYS": r"computer systems|operating systems|distributed systems",
}


def clean_name(raw):
    name = NAME_PREFIX.sub("", " ".join(raw.split()))
    name = re.sub(r"\s*\([^()]*\)\s*(?:20\d\d)?\s*$|\s+20\d\d\s*$", "", name)
    return name.strip(" .,")


def initials(name):
    return "".join(word[0] for word in re.findall(r"[A-Za-z]+", name)
                   if word.casefold() not in JOINERS).casefold()


def conference_name(soup, acronym):
    short = re.escape(acronym)
    # Prefer an explicit expansion in the introduction, especially on shared event sites.
    expanded = rf"(?<!\w)(?:(?:[0-9]+(?:st|nd|rd|th)|[A-Z][A-Za-z]+)[ -]){{0,8}}(?:{NAME.pattern}) [^.;()]{{3,135}}?"
    before = re.compile(rf"({expanded})\s*\({short}(?:\s+20\d\d)?\)", re.I)
    after = re.compile(
        rf"(?:^|[.!?] +){short}(?:\s+20\d\d)?\s*,\s*({expanded})"
        r"(?=,\s+(?:is|will|takes|runs|was|returns|brings|aims|provides|offers)\b|[.;]|$)", re.I)
    subject = re.compile(
        rf"^{short}(?:\s+20\d\d)? is [^.;]{{0,100}}?"
        r"conference on ([A-Z][^,.;()]{5,100})(?=,|[.;]|$)", re.I)
    for node in soup.select("p, meta[name=description], meta[property='og:description']"):
        text = " ".join((node.get("content") or node.get_text(" ", strip=True)).split())
        match = before.search(text) or after.search(text) or subject.search(text)
        if match:
            return clean_name(match[1])

    names = [tag.get("content", "") for tag in soup.select('meta[property="og:title"]')]
    names.extend(node.get_text(" ", strip=True) for node in soup.select("h1, title, h2"))
    for title in names:
        for part in re.split(r"\s+[|–—-]\s+", title):
            name = clean_name(part)
            if 5 <= len(name) <= 180 and (NAME.search(name) or initials(name) == acronym.casefold()):
                return name
    return None


def extract_metadata(soup, acronym):
    metadata = {}
    if name := conference_name(soup, acronym):
        metadata["full_name"] = name

    keywords = soup.find("meta", attrs={"name": re.compile(r"^keywords$", re.I)})
    tags = []
    if keywords:
        terms = [" ".join(term.split()) for term in re.split(r"[,;]", keywords.get("content", ""))]
        tags = list(dict.fromkeys(term for term in terms if 1 <= len(term) <= 40))[:8]
        if tags:
            metadata["tags"] = tags

    metadata.update(topic_metadata(" ".join([metadata.get("full_name", ""), *tags])))
    return metadata


def topic_metadata(topics):
    categories = [name for name in ENUMS["categories"]
                  if name in CATEGORIES and re.search(rf"\b(?:{CATEGORIES[name]})\b", topics, re.I)]
    return {"categories": categories} if categories else {}


def with_metadata(series, extracted):
    if not series.auto_metadata or not extracted:
        return series
    updates = {}
    if series.full_name == series.acronym and "full_name" in extracted:
        updates["full_name"] = extracted["full_name"]
    if series.categories == ["OTHER"] and "categories" in extracted:
        updates["categories"] = extracted["categories"]
    if not series.tags and "tags" in extracted:
        updates["tags"] = extracted["tags"]
    return series.model_copy(update=updates)
