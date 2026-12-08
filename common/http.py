"""One HTTP client for every challenge: rate limit, retry with backoff, session refresh."""
import logging
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from common.store import clean_url

log = logging.getLogger("scrape")


class FetchError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def retry_after(response):
    """Retry-After header in seconds (it can be a number or a date), else None."""
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, TypeError):
        return None


class Client:
    def __init__(self, base_url="", rate=2.0, retries=5, session=None, refresh=None):
        """
        rate:    max requests per second
        session: httpx.Client by default; pass curl_cffi.requests.Session() for browser TLS
        refresh: function(session) that logs in / gets fresh cookies, called on 401/403
        """
        self.base_url = base_url.rstrip("/")
        self.session = session or httpx.Client(http2=True, timeout=20, follow_redirects=True)
        self.interval = 1.0 / rate
        self.retries = retries
        self.refresh = refresh
        self.last_request = 0.0

    def wait(self):
        delay = self.last_request + self.interval - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last_request = time.monotonic()

    def request(self, method, url, sign=None, check=None, **kwargs):
        """
        sign:  function() -> dict of extra kwargs (e.g. {"headers": ...}), called before
               every attempt so signatures and timestamps are always fresh
        check: function(response) -> False if a 200 is really a soft block
        """
        if not url.startswith("http"):
            url = self.base_url + url
        refreshed = False
        attempt = 0
        problem, status = "", None

        while attempt < self.retries:
            self.wait()
            send = dict(kwargs)
            if sign:
                for key, value in sign().items():
                    if key in ("headers", "params", "cookies"):
                        send[key] = {**(send.get(key) or {}), **value}
                    else:
                        send[key] = value
            pause = min(2 ** attempt, 60)

            try:
                response = self.session.request(method, url, **send)
            except Exception as e:  # timeouts, dropped connections (httpx and curl_cffi differ)
                problem, status = f"{type(e).__name__}: {e}", None
            else:
                status = response.status_code
                log.info("%s %s %s", status, method, clean_url(response.url))

                if status in (401, 403) and self.refresh and not refreshed:
                    log.warning("%s: refreshing session", status)
                    self.refresh(self.session)
                    refreshed = True
                    continue  # retry right away, once
                if status == 429 or status >= 500:
                    problem = f"HTTP {status}"
                    asked = retry_after(response)
                    if asked is not None:
                        pause = asked
                elif status >= 400:
                    raise FetchError(f"HTTP {status} for {clean_url(url)}", status)
                elif check and not check(response):
                    problem = "failed check (soft block?)"
                else:
                    return response

            attempt += 1
            if attempt < self.retries:
                log.warning("%s, retry %s in %.1fs", problem, attempt, pause)
                time.sleep(pause)

        raise FetchError(f"gave up on {clean_url(url)}: {problem}", status)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)
