"""Shared Playwright browser factory + anti-blocking helpers.

All anti-detection lives here so both stages behave consistently:
  * a realistic desktop User-Agent, viewport, locale and timezone
  * light stealth patches (strip navigator.webdriver, plausible plugins)
  * randomized human-like delays between actions

None of this makes scraping undetectable. It keeps a modest, human-paced
volume under the radar. Push hard and Google WILL still challenge you.
"""
from __future__ import annotations

import asyncio
import random

from playwright.async_api import async_playwright, Browser, BrowserContext, Playwright

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

VIEWPORT = {"width": 1366, "height": 850}

# Injected before any page script runs, to smooth over the most obvious
# headless/automation tells. Deliberately minimal.
STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
window.chrome = window.chrome || { runtime: {} };
"""


async def human_delay(min_s: float = 2.0, max_s: float = 5.0) -> None:
    """Sleep a randomized, human-ish amount. Used between every real action."""
    await asyncio.sleep(random.uniform(min_s, max_s))


class BrowserSession:
    """Async context manager wrapping a single Playwright browser+context."""

    def __init__(self, headed: bool = True):
        self.headed = headed
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self.context: BrowserContext | None = None

    async def __aenter__(self) -> "BrowserSession":
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=not self.headed,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--start-maximized",
            ],
        )
        self.context = await self._browser.new_context(
            user_agent=USER_AGENT,
            viewport=VIEWPORT,
            locale="en-US",
            timezone_id="America/New_York",
        )
        await self.context.add_init_script(STEALTH_JS)
        # Block heavy media so pages load faster and we look less like a crawler
        # hammering full assets. Keep CSS/JS so layout + widgets are detectable.
        await self.context.route(
            "**/*.{png,jpg,jpeg,gif,webp,svg,mp4,woff,woff2,ttf}",
            lambda route: asyncio.ensure_future(route.abort()),
        )
        return self

    async def new_page(self):
        assert self.context is not None
        return await self.context.new_page()

    async def __aexit__(self, *exc) -> None:
        try:
            if self.context:
                await self.context.close()
            if self._browser:
                await self._browser.close()
        finally:
            if self._pw:
                await self._pw.stop()
