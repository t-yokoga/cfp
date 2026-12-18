import re

from .config import SECTION_MAX_CHARS
from .parsers.event import BANNER, LOCATION, SPAN, WEEKDAY


def clean(node):
    return " ".join(node.get_text(" ", strip=True).split())


def extract(soup):
    for node in soup.select("script,style,noscript"):
        node.decompose()
    for node in soup.select("del,s,strike,[style]"):
        if node.name in ("del", "s", "strike") or "line-through" in node.get("style", ""):
            node.replace_with(f" ~~{clean(node)}~~ ")
    short = len(clean(soup)) < 200
    for row in soup.select("tr"):
        cells = [clean(cell) for cell in row.find_all(["td", "th"], recursive=False)]
        if cells:
            row.clear()
            row.string = " | ".join(cells)
    for br in soup.select("br"):
        br.replace_with("\n")
    event, priority, rest = [], [], []
    for term in soup.select("dl > dt"):
        definition = term.find_next_sibling()
        if definition and definition.name == "dd":
            priority.append(f"{clean(term)} | {clean(definition)}")
    dates = False
    for node in soup.find_all(["p","li","div","tr","h1","h2","h3","h4","h5","h6","section","aside","body"]):
        if node.name.startswith("h"):
            dates = bool(re.search("dates|deadlines", clean(node), re.I))
        # Date cards can put the date in a heading and its label beside it.
        if node.name == "li" and node.select_one(":scope > :is(h1,h2,h3,h4,h5,h6) time") and node.find("span", recursive=False):
            priority.append(clean(node))
            continue
        if node.find_parent("li") and node.name.startswith("h") and node.find("time"):
            continue
        if node.find(["p","li","div","tr","section","aside","h1","h2","h3","h4","h5","h6"]):
            continue
        target = priority if dates or node.name == "tr" or node.find_parent("aside") else rest
        for line in (" ".join(line.split()) for line in node.get_text(" ").splitlines() if line.strip()):
            if LOCATION.match(line) or (BANNER.match(line) and "|" not in line and
                                        SPAN.match(WEEKDAY.sub("", line))):
                event.append(line)
            else:
                target.append(line)
    return ("\n".join(event + priority + rest) or clean(soup))[:SECTION_MAX_CHARS], short
