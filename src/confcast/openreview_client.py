"""OpenReview API v2 client with login and guest browser-clearance support.

OpenReview currently challenges anonymous API traffic. Authenticated requests
skip that check. Guest runs can complete the public browser verification and
reuse the resulting clearance cookie. The cookie is short-lived, so the client
refreshes it when the API asks for another check.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

from confcast.io_utils import ensure_dir


class OpenReviewError(RuntimeError):
    pass


class OpenReviewClient:
    def __init__(
        self,
        api_base: str = "https://api2.openreview.net",
        site: str = "https://openreview.net",
        cache_dir: Path | None = None,
        cdp_url: str | None = None,
    ):
        self.api_base = api_base.rstrip("/")
        self.site = site.rstrip("/")
        self.cache_dir = ensure_dir(cache_dir or Path(".openreview"))
        self.cdp_url = cdp_url or os.environ.get("OPENREVIEW_CDP_URL") or ""
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
            }
        )
        self._token = os.environ.get("OPENREVIEW_TOKEN", "").strip()
        self._browser = None
        self._playwright = None
        self._api_page = None
        self._site_page = None
        self._owns_browser = False
        self._last_request_at = 0.0
        self._min_interval = 60.0 / 90.0
        if self._token:
            self.session.headers["Authorization"] = f"Bearer {self._token}"
        else:
            self._login_from_env()

    def close(self) -> None:
        if self._owns_browser and self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
        self._browser = None
        self._playwright = None

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._throttle()
        url = self._url(path, params)
        if self._token or self.session.headers.get("Authorization"):
            return self._request_json(url)
        return self._browser_json(url)

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_at
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_at = time.time()

    def download(self, url: str, dest: Path) -> None:
        ensure_dir(dest.parent)
        if dest.exists() and dest.stat().st_size > 1000:
            return
        if self._token or self.session.headers.get("Authorization"):
            response = self.session.get(url, timeout=120)
            if response.status_code == 403 and "ChallengeRequired" in response.text:
                raise OpenReviewError("OpenReview challenged an authenticated PDF download.")
            response.raise_for_status()
            dest.write_bytes(response.content)
            return
        payload = self._browser_bytes(url)
        dest.write_bytes(payload)

    def _login_from_env(self) -> None:
        username = os.environ.get("OPENREVIEW_USERNAME", "").strip()
        password = os.environ.get("OPENREVIEW_PASSWORD", "").strip()
        if not username or not password:
            return
        response = self.session.post(
            f"{self.api_base}/login",
            json={"id": username, "password": password, "expiresIn": 604800},
            timeout=60,
        )
        if response.status_code >= 400:
            raise OpenReviewError(f"OpenReview login failed: {response.text[:300]}")
        token = response.json().get("token")
        if not token:
            raise OpenReviewError("OpenReview login did not return a token.")
        self._token = token
        self.session.headers["Authorization"] = f"Bearer {token}"

    def _url(self, path: str, params: dict[str, Any] | None) -> str:
        if path.startswith("http"):
            base = path
        else:
            base = f"{self.api_base}{path}"
        if not params:
            return base
        return f"{base}?{urlencode(params, doseq=True)}"

    def _request_json(self, url: str) -> dict[str, Any]:
        for attempt in range(6):
            response = self.session.get(url, timeout=90)
            if response.status_code == 429:
                wait = int(response.headers.get("Retry-After") or 2 ** attempt)
                time.sleep(wait)
                continue
            if response.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            if response.status_code >= 400:
                raise OpenReviewError(f"OpenReview request failed ({response.status_code}): {response.text[:400]}")
            return response.json()
        raise OpenReviewError(f"OpenReview request failed after retries: {url}")

    def _ensure_browser(self) -> None:
        if self._api_page is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise OpenReviewError(
                "Guest OpenReview access needs Playwright. Install it with "
                "`pip install playwright` and `playwright install chrome`, or set "
                "OPENREVIEW_TOKEN / OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD."
            ) from exc

        self._playwright = sync_playwright().start()
        if self.cdp_url:
            self._browser = self._playwright.chromium.connect_over_cdp(self.cdp_url)
            context = self._browser.contexts[0]
            self._owns_browser = False
        else:
            user_dir = ensure_dir(self.cache_dir / "chrome-profile")
            self._browser = self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(user_dir),
                channel="chrome",
                headless=False,
                args=["--disable-blink-features=AutomationControlled"],
                viewport={"width": 1280, "height": 900},
            )
            context = self._browser
            self._owns_browser = True

        self._api_page = self._find_or_open(context, self.api_base, f"{self.api_base}/notes?limit=1")
        self._site_page = self._find_or_open(context, self.site, self.site)
        self._ensure_clearance()

    def _find_or_open(self, context: Any, origin: str, fallback_url: str) -> Any:
        for page in context.pages:
            if page.url.startswith(origin):
                return page
        page = context.new_page()
        page.goto(fallback_url, wait_until="domcontentloaded", timeout=60000)
        return page

    def _ensure_clearance(self, force: bool = False) -> None:
        assert self._api_page is not None
        if not force and self._probe_ok():
            return
        challenge = (
            f"{self.site}/challenge?redirect="
            + requests.utils.quote(f"{self.api_base}/notes?limit=1", safe="")
        )
        print(
            "OpenReview needs a browser verification. Complete the "
            f"'Verify you are human' check at {challenge}",
            flush=True,
        )
        page = self._api_page
        page.goto(challenge, wait_until="domcontentloaded", timeout=60000)
        self._try_click_challenge(page)
        deadline = time.time() + 180
        while time.time() < deadline:
            if "challenge" not in page.url:
                self._return_to_api()
                if self._probe_ok():
                    return
            self._try_click_challenge(page)
            time.sleep(2)
        raise OpenReviewError(
            "OpenReview browser verification did not complete. "
            "Open the challenge page, finish the check, and rerun the command."
        )

    def _return_to_api(self) -> None:
        assert self._api_page is not None
        if not self._api_page.url.startswith(self.api_base):
            self._api_page.goto(f"{self.api_base}/groups?id=ICLR.cc", wait_until="domcontentloaded", timeout=60000)

    def _try_click_challenge(self, page: Any) -> None:
        try:
            iframe = page.locator("iframe").first
            box = iframe.bounding_box(timeout=1000)
            if box:
                page.mouse.click(box["x"] + 28, box["y"] + box["height"] / 2)
        except Exception:
            return

    def _probe_ok(self) -> bool:
        try:
            self._return_to_api()
            result = self._api_page.evaluate(
                """async (url) => {
                  const res = await fetch(url, {credentials: "include"});
                  const text = await res.text();
                  return {status: res.status, text};
                }""",
                f"{self.api_base}/notes?limit=1",
            )
            status = int(result["status"])
            text = result.get("text") or ""
            if status == 403 and "ChallengeRequiredError" in text:
                return False
            return status < 500
        except Exception:
            return False

    def _browser_json(self, url: str) -> dict[str, Any]:
        self._ensure_browser()
        assert self._api_page is not None
        self._return_to_api()
        last_status = None
        last_text = ""
        for attempt in range(8):
            try:
                result = self._api_page.evaluate(
                    """async (url) => {
                      const res = await fetch(url, {credentials: "include"});
                      const text = await res.text();
                      return {status: res.status, text};
                    }""",
                    url,
                )
            except Exception as exc:
                last_status = "evaluate-error"
                last_text = str(exc)
                print(f"OpenReview browser fetch error, retrying: {exc}", flush=True)
                self._return_to_api()
                time.sleep(1 + attempt)
                continue
            status = int(result["status"])
            text = result["text"]
            last_status = status
            last_text = text
            if status == 200:
                return json.loads(text)
            if status == 429:
                print("OpenReview rate limit hit, waiting…", flush=True)
                time.sleep(2 ** attempt)
                continue
            if status == 403 and "ChallengeRequiredError" in text:
                self._ensure_clearance(force=True)
                continue
            if status >= 500:
                time.sleep(2 ** attempt)
                continue
            raise OpenReviewError(f"OpenReview request failed ({status}): {text[:400]}")
        raise OpenReviewError(
            f"OpenReview browser request failed after retries ({last_status}): {url}. "
            f"{last_text[:240]} "
            "If the browser check expired, complete it and rerun; cached pages will resume."
        )

    def _browser_bytes(self, url: str) -> bytes:
        self._ensure_browser()
        assert self._site_page is not None
        if not self._site_page.url.startswith(self.site):
            self._site_page.goto(self.site, wait_until="domcontentloaded", timeout=60000)
        result = self._site_page.evaluate(
            """async (url) => {
              const res = await fetch(url, {credentials: "include"});
              if (!res.ok) {
                return {status: res.status, b64: "", text: await res.text()};
              }
              const buf = await res.arrayBuffer();
              const bytes = new Uint8Array(buf);
              let binary = "";
              const chunk = 0x8000;
              for (let i = 0; i < bytes.length; i += chunk) {
                binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
              }
              return {status: res.status, b64: btoa(binary), text: ""};
            }""",
            url,
        )
        if int(result["status"]) != 200:
            if int(result["status"]) == 403:
                self._ensure_clearance(force=True)
                return self._browser_bytes(url)
            raise OpenReviewError(f"PDF download failed ({result['status']}): {result.get('text', '')[:200]}")
        import base64

        return base64.b64decode(result["b64"])
