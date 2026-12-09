"""One HTTP client for every challenge: rate limit, retry with backoff, session refresh."""
import time

import httpx


class FetchError(Exception):
    pass


class Client:
    def __init__(self, base_url, rate=1.0, retries=5, refresh=None):
        """rate: max requests per second. refresh(session): log in again, called once on 401/403."""
        self.session = httpx.Client(base_url=base_url, http2=True, timeout=20, follow_redirects=True)
        self.interval = 1.0 / rate
        self.retries = retries
        self.refresh = refresh
        self.last = 0.0

    def get(self, url, check=None, **kwargs):
        """check(response) -> False means a 200 that is really a soft block: retry it."""
        refreshed = False
        for attempt in range(self.retries):
            time.sleep(max(0.0, self.last + self.interval - time.monotonic()))
            self.last = time.monotonic()
            pause = min(2 ** attempt, 60)
            try:
                r = self.session.get(url, **kwargs)
            except httpx.TransportError as e:  # timeouts, dropped connections
                problem = repr(e)
            else:
                if r.status_code in (401, 403) and self.refresh and not refreshed:
                    self.refresh(self.session)
                    refreshed = True
                    continue
                if r.status_code == 429 or r.status_code >= 500:
                    problem = f"HTTP {r.status_code}"
                    wait = r.headers.get("retry-after", "")
                    if wait.isdigit():
                        pause = int(wait)
                elif r.status_code >= 400:
                    raise FetchError(f"HTTP {r.status_code} {url}")  # 404 etc: don't retry
                elif check and not check(r):
                    problem = "soft block (check failed)"
                else:
                    return r
            print(f"  {url}: {problem}, retry {attempt + 1} in {pause:.0f}s")
            time.sleep(pause)
        raise FetchError(f"gave up on {url}: {problem}")
