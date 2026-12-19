import socket
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests

from .config import REPOSITORY

UA = f"ConferenceDatesBot/1.0 (+https://github.com/{REPOSITORY})"


class Client:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = UA
        self.last = {}
        self.robots = {}
        self.delays = {}
        self.responses = {}

    def wait_for_host(self, url):
        host = urlsplit(url).hostname
        wait = self.last.get(host, -float("inf")) + self.delays.get(host, 1) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last[host] = time.monotonic()

    def request(self, url):
        for attempt in range(2):
            self.wait_for_host(url)
            try:
                response = self.session.get(url, timeout=20, allow_redirects=False)
                if response.status_code < 500 or attempt:
                    return response
            except requests.RequestException:
                if attempt:
                    raise

    def allowed(self, url):
        robots_url = urljoin(url, "/robots.txt")
        if robots_url not in self.robots:
            parser = RobotFileParser(robots_url)
            response = self.request(robots_url)
            if response.status_code in (404, 410):
                parser.allow_all = True
            elif response.status_code == 200:
                parser.parse(response.text.splitlines())
            else:
                parser.disallow_all = True
            self.robots[robots_url] = parser
            host = urlsplit(url).hostname
            # IEICE supplies a site-wide delay without a User-Agent group.
            self.delays[host] = max(7 if host == "ken.ieice.org" else 1, parser.crawl_delay(UA) or 1)
        return self.robots[robots_url].can_fetch(UA, url)

    def get(self, url):
        if url not in self.responses:
            self.responses[url] = self.fetch(url)
        return self.responses[url]

    def fetch(self, url):
        for _ in range(10):
            if urlsplit(url).scheme not in ("http", "https") or not self.allowed(url):
                raise requests.RequestException("robots.txt or URL policy")
            response = self.request(url)
            if not response.is_redirect:
                response.raise_for_status()
                return response
            url = urljoin(url, response.headers["Location"])
        raise requests.TooManyRedirects()


def unpublished(error):
    if isinstance(error, requests.HTTPError):
        return error.response.status_code in (404, 410)
    while error:
        if isinstance(error, socket.gaierror):
            return error.errno == socket.EAI_NONAME
        error = error.__cause__ or error.__context__
    return False


def record(page, now, outcome):
    status = outcome
    if outcome == "ok":
        page.update(ever_succeeded=True, last_success_at=now)
    elif page["ever_succeeded"]:
        status = "failed"
    page.update(last_status=status, fetched_at=now)
    for key, kind in [("consecutive_failures", "failed"), ("consecutive_transient", "transient")]:
        page[key] = page.get(key, 0) + 1 if status == kind else 0
