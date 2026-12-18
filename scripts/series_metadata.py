"""Read series metadata from the configured conference pages."""
import re

from .config import ENUMS

NAME = re.compile(r"\b(?:conference|symposium|workshop|congress) (?:on|in|for|of)\b", re.I)
CATEGORIES = {
    "FM": r"formal methods|formal verification|model checking|automated reasoning",
    "SE": r"software engineering|software quality|software testing|software maintenance",
    "PL": r"programming languages?|compilers?|programming language design",
    "DEP": r"dependability|dependable (?:computing|systems)|fault tolerance|reliability",
    "AI": r"artificial intelligence",
    "ML": r"machine learning|deep learning",
    "SEC": r"security|cryptography|privacy",
    "SYS": r"computer systems|operating systems|distributed systems",
}


def extract_metadata(soup):
    metadata = {}
    names = [tag.get("content", "") for tag in soup.select('meta[property="og:title"]')]
    names.extend(node.get_text(" ", strip=True) for node in soup.select("h1, title, h2"))
    for title in names:
        for part in re.split(r"\s+[|–—-]\s+", " ".join(title.split())):
            if not NAME.search(part):
                continue
            name = re.sub(r"^(?:(?:the|[0-9]+(?:st|nd|rd|th)|20\d\d)\s+)+", "", part, flags=re.I)
            name = re.sub(r"\s*\([^()]*\)\s*(?:20\d\d)?\s*$|\s+20\d\d\s*$", "", name).strip()
            if len(name) <= 180:
                metadata["full_name"] = name
                break
        if "full_name" in metadata:
            break

    keywords = soup.find("meta", attrs={"name": re.compile(r"^keywords$", re.I)})
    tags = []
    if keywords:
        terms = [" ".join(term.split()) for term in re.split(r"[,;]", keywords.get("content", ""))]
        tags = list(dict.fromkeys(term for term in terms if 1 <= len(term) <= 40))[:8]
        if tags:
            metadata["tags"] = tags

    topics = " ".join([metadata.get("full_name", ""), *tags])
    categories = [name for name in ENUMS["categories"]
                  if name in CATEGORIES and re.search(rf"\b(?:{CATEGORIES[name]})\b", topics, re.I)]
    if categories:
        metadata["categories"] = categories
    return metadata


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
