"""Read public IEICE programme pages using the local macOS WebKit browser."""
import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import requests


class IEICEBrowser:
    def __init__(self, client):
        self.client = client
        self.pages = {}

    def get(self, url):
        if url not in self.pages:
            self.pages[url] = self.capture(url)
        return self.pages[url]

    def capture(self, url):
        if sys.platform != "darwin":
            raise requests.RequestException("IEICE browser collection requires macOS and Swift")
        if not self.client.allowed(url):
            raise requests.RequestException("IEICE robots.txt does not allow this programme URL")
        self.client.wait_for_host(url)
        script = Path(__file__).with_name("ieice_webkit.swift")
        try:
            result = subprocess.run(["/usr/bin/swift", str(script), url], capture_output=True,
                                    text=True, timeout=90, check=True)
            page = json.loads(result.stdout)
        except subprocess.CalledProcessError as exc:
            raise requests.RequestException(exc.stderr.strip() or "IEICE browser failed") from exc
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            raise requests.RequestException(f"IEICE browser failed: {exc}") from exc
        finally:
            # Throttle the next navigation from the end of the current browser request.
            self.client.last["ken.ieice.org"] = time.monotonic()
        return SimpleNamespace(url=page["url"], content=page["html"].encode(), encoding="UTF-8")
