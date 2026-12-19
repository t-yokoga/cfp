"""Read annual conference websites from the JSSST conference directory."""
import re
from urllib.parse import urljoin, urlsplit

JSSST_DIRECTORY = "https://www.jssst.or.jp/taikai/"
CONFERENCE = re.compile(r"日本ソフトウ[ェエ]ア科学会\s*第\s*\d+\s*回大会")
EVENT_YEAR = re.compile(r"(?<!\d)(20\d{2})\s*年\s*\d{1,2}\s*月")
URL_YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
SITE_LABEL = re.compile(r"大会\s*(?:ウェブサイト|Webサイト|公式サイト|ホームページ|サイト)", re.I)


def conference_websites(soup):
    websites = {}
    for card in soup.select(".conf_list"):
        heading = card.find("h3")
        if not heading or not CONFERENCE.search(heading.get_text(" ", strip=True)):
            continue
        date = card.select_one("p.date")
        for link in card.select("a[href]"):
            url = urljoin(JSSST_DIRECTORY, link["href"].strip())
            parsed = urlsplit(url)
            if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username is not None:
                continue
            label = link.get_text(" ", strip=True)
            context = link.parent.get_text(" ", strip=True)
            if "論文集" in label or re.search(r"(?:/files/|proceedings|\.pdf$)", parsed.path, re.I):
                continue
            if not (SITE_LABEL.search(label) or SITE_LABEL.search(context) or label.startswith(("http://", "https://"))):
                continue
            year = (EVENT_YEAR.search(card.get_text(" ", strip=True))
                    or URL_YEAR.search(parsed.netloc + parsed.path)
                    or (date and URL_YEAR.search(date.get_text(strip=True))))
            if year:
                websites.setdefault(year[1], url)
                break
    return websites
