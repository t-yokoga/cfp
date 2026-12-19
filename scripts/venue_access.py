"""Resolve municipalities from venue access pages linked by domestic organisers."""
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from .parsers.domestic import PREFECTURES

# Official sources for already tracked venues whose event listings omit an
# access link or link to a multi-campus site. Store URLs, never addresses.
ACCESS_PAGES = {
    "東京大学武田先端知ビル5階": "https://www.dlab.t.u-tokyo.ac.jp/about/access.html",
    "秋保リゾートホテルクレセント": "https://www.sentabi.jp/spots/179",
    "飛騨・世界生活文化センター": "https://www.pref.gifu.lg.jp/page/17805.html",
    "沖縄タイムスビル5階会議室": "https://okinawatimes.jp/recruit/",
    "札幌市教育文化会館": "https://kyobun.org/access.html",
    "大島町開発総合センター": "https://www.town.oshima.tokyo.jp/soshiki/soumu/public-office.html",
    "機械振興会館": "https://www.jspmi.or.jp/kaigishitsu/access.html",
    "愛媛大学校友会館": "https://www.ehime-u.ac.jp/data_event/homecoming_2026/",
    "大阪公立大学森之宮キャンパス": "https://www.omu.ac.jp/about/campus/morinomiya",
    "大濱信泉記念館": "https://ohamanobumoto.net/access/",
    "沖縄県青年会館会議室": "https://www.okiseikan.or.jp/user.php?CMD=115401600000000",
    "松江テルサ": "https://www.matsue-terrsa.jp/松江テルサについて/交通アクセス/",
    "エルトピア奈良": "https://www.job-nara.pref.nara.jp/1050.htm?cid=2583",
}

ACCESS = re.compile(r"アクセス|交通案内|所在地|地図|access|location|directions", re.I)
POSTAL = r"〒\s*\d{3}\s*[-‐−ー]\s*\d{4}"
NAME = r"[一-龯々ヶぁ-んァ-ン]{1,10}?"
MUNICIPALITY = rf"(?:{NAME}郡\s*)?(?P<city>{NAME}(?:市(?!市)|区|町|村))"
ADDRESS = re.compile(
    rf"(?:(?P<label>住所|所在地|住\s+所)\s*[:：]?\s*)?(?P<postal>{POSTAL})?\s*"
    rf"(?P<pref>{PREFECTURES.pattern})?\s*{MUNICIPALITY}"
    r"[一-龯々ヶぁ-んァ-ン\s]{0,30}\s*\d[\d丁目番地号−‐-]*"
)


def venue_key(value):
    text = unicodedata.normalize("NFKC", value)
    return "".join(text.split("(", 1)[0].split())


def page_url(base, href):
    url = urljoin(base, href)
    parsed = urlsplit(url)
    if parsed.scheme in ("https", "http") and parsed.hostname and parsed.username is None:
        return parsed._replace(fragment="").geturl()
    return None


def venue_link(links, venue):
    return next((url for label, url in links if venue_key(label) == venue_key(venue)), None)


def geography(soup, source, city=None, prefecture=None):
    candidates = {}
    # Separate unrelated blocks while allowing a postal code and its address
    # to be split across adjacent elements.
    text = unicodedata.normalize("NFKC", " ".join(soup.stripped_strings))
    for match in ADDRESS.finditer(text):
        region = match["pref"] or prefecture
        if not region or (prefecture and region != prefecture) or (city and match["city"] != city):
            continue
        if not (match["pref"] or match["postal"] or match["label"]):
            continue
        strength = 1 + bool(match["postal"]) + bool(match["label"])
        key = match["city"], region
        evidence = " ".join(match[0].split())
        candidates[key] = max(candidates.get(key, (0, "")), (strength, evidence))
    if not candidates:
        return {}
    strongest = max(score for score, _ in candidates.values())
    best = [(pair, evidence) for pair, (score, evidence) in candidates.items() if score == strongest]
    if len(best) != 1:
        return {}
    (city, prefecture), evidence = best[0]
    return {field: dict(source="generic", source_url=source, evidence=evidence[:200], value=value)
            for field, value in (("city", city), ("prefecture", prefecture))}


def resolve_venue(client, venue, url=None, city=None, prefecture=None):
    known = ACCESS_PAGES.get(venue_key(venue))
    pending = list(dict.fromkeys(link for link in (known, url) if link))
    visited = set()
    while pending and len(visited) < 5:
        link = pending.pop(0)
        if link in visited:
            continue
        visited.add(link)
        try:
            response = client.get(link)
        except requests.RequestException:
            continue
        if "pdf" in response.headers.get("Content-Type", "").lower():
            continue
        soup = BeautifulSoup(response.content, "lxml", from_encoding=response.encoding
                             if response.encoding != "ISO-8859-1" else None)
        for node in soup.select("script,style,noscript"):
            node.decompose()
        if result := geography(soup, response.url, city, prefecture):
            return result
        for anchor in soup.select("a[href]"):
            target = page_url(response.url, anchor["href"])
            if (target and target not in visited
                    and urlsplit(target).hostname == urlsplit(response.url).hostname
                    and ACCESS.search(" ".join((anchor.get_text(" ", strip=True), urlsplit(target).path)))):
                pending.append(target)
    return {}
