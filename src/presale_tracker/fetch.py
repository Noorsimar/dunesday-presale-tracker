"""A deliberately polite, read-only HTTP client.

Two rules are enforced in code, not just in the README:

1. GET only. Seat maps are read, never written. Any other method raises,
   so a chain adapter can't accidentally select, hold or reserve a seat.
2. One request per target site every `min_interval` seconds (default 3s),
   plus jitter, with exponential backoff on 429/5xx.

Two ways to route traffic (see .env.example):

* SCRAPEOPS_API_KEY set: each request goes through the ScrapeOps proxy API
  (https://proxy.scrapeops.io/v1/), with the country chosen per request.
* otherwise SCRAPER_PROXY_URL, any HTTP(S) proxy; or direct if neither is set.
"""
from __future__ import annotations

import os
import random
import time
from urllib.parse import urlparse

import httpx

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SCRAPEOPS_ENDPOINT = "https://proxy.scrapeops.io/v1/"

# Path fragments that indicate a checkout / seat-hold flow. Requests to
# these are refused even as GETs, because some chains create a hold on load.
BLOCKED_PATH_HINTS = ("hold", "reserve", "lock", "checkout", "cart", "basket", "order")


class WriteAttempted(RuntimeError):
    pass


class PoliteClient:
    def __init__(
        self,
        proxy_url: str | None = None,
        min_interval: float = 3.0,
        max_retries: int = 4,
        timeout: float = 90.0,
        blocked_path_hints: tuple[str, ...] = BLOCKED_PATH_HINTS,
        scrapeops_api_key: str | None = None,
        scrapeops_params: dict | None = None,
    ) -> None:
        if proxy_url is None:
            proxy_url = os.getenv("SCRAPER_PROXY_URL")
        proxy_url = proxy_url or None  # empty string means "no proxy"
        if scrapeops_api_key is None:
            scrapeops_api_key = os.getenv("SCRAPEOPS_API_KEY") or None
        self.scrapeops_api_key = scrapeops_api_key
        self.scrapeops_params = scrapeops_params or _env_params(os.getenv("SCRAPEOPS_PARAMS", ""))
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.blocked_path_hints = blocked_path_hints
        self.requests_made = 0
        self._last_hit: dict[str, float] = {}
        self._client = httpx.Client(
            proxy=None if scrapeops_api_key else proxy_url,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": DEFAULT_UA, "Accept-Language": "en-US,en;q=0.9"},
        )

    def request(self, method: str, url: str, country: str | None = None, **kwargs) -> httpx.Response:
        if method.upper() != "GET":
            raise WriteAttempted(f"refusing {method} {url}: this tracker is read-only")
        path = urlparse(url).path.lower()
        if any(h in path for h in self.blocked_path_hints):
            raise WriteAttempted(f"refusing {url}: looks like a checkout/hold endpoint")
        return self._get(url, country=country, **kwargs)

    def get(self, url: str, country: str | None = None, **kwargs) -> httpx.Response:
        return self.request("GET", url, country=country, **kwargs)

    def get_json(self, url: str, **kwargs):
        resp = self.get(url, **kwargs)
        resp.raise_for_status()
        return resp.json()

    def _throttle(self, host: str) -> None:
        wait = self._last_hit.get(host, 0) + self.min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait + random.uniform(0, self.min_interval * 0.5))
        self._last_hit[host] = time.monotonic()

    def _build(self, url: str, country: str | None) -> tuple[str, dict]:
        if not self.scrapeops_api_key:
            return url, {}
        params = {"api_key": self.scrapeops_api_key, "url": url, **self.scrapeops_params}
        if country:
            params["country"] = country.lower()
        return SCRAPEOPS_ENDPOINT, params

    def _get(self, url: str, country: str | None = None, **kwargs) -> httpx.Response:
        host = urlparse(url).netloc
        target, params = self._build(url, country)
        for attempt in range(self.max_retries + 1):
            self._throttle(host)
            self.requests_made += 1
            try:
                resp = self._client.get(target, params=params or None, **kwargs)
            except httpx.TransportError:
                if attempt == self.max_retries:
                    raise
            else:
                if resp.status_code not in (429, 500, 502, 503, 504) or attempt == self.max_retries:
                    return resp
            time.sleep(min(60, 2 ** attempt * 2) + random.uniform(0, 1))
        raise RuntimeError("unreachable")

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _env_params(s: str) -> dict:
    """Parse "residential=true&render_js=false" style extra proxy-API params."""
    out = {}
    for part in filter(None, s.split("&")):
        k, _, v = part.partition("=")
        out[k.strip()] = v.strip()
    return out
