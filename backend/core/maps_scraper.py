"""Stage 1 — scrape business listings from Google Maps via Playwright.

⚠️  THIS IS THE FRAGILE PART. Google changes the Maps DOM periodically and the
class names are obfuscated (e.g. `.Nv2PK`, `.hfpxzc`). Every Maps selector is
isolated in the SELECTORS block below with role/text fallbacks where possible.
When Maps "stops returning results", this block is almost always the fix.

Design choices for robustness + not getting blocked:
  * headed by default so you can watch it work
  * gradual scrolling of the results feed (scroll, wait, re-check count)
  * randomized 2-5s human delays between actions
  * every place visit is wrapped in try/except — one bad listing never
    aborts the run
  * if the results feed can't be found, we raise MapsLayoutError (the caller
    dumps a screenshot and shows a clear message instead of crashing)
"""
from __future__ import annotations

import os
import re
from urllib.parse import quote_plus
from typing import Callable, Awaitable

from playwright.async_api import Page, TimeoutError as PWTimeout

from .browser import BrowserSession, human_delay
from .models import Business

LogFn = Callable[[str], Awaitable[None]]

# --------------------------------------------------------------------------
# SELECTORS — the maintenance surface. If scraping breaks, start here.
# Each entry lists fallbacks tried in order.
# --------------------------------------------------------------------------
SELECTORS = {
    "results_feed": ['div[role="feed"]', 'div[aria-label^="Results for"]'],
    "result_links": ['a.hfpxzc', 'div[role="feed"] a[href*="/maps/place/"]'],
    "consent_accept": [
        'button[aria-label="Accept all"]',
        'button[aria-label="Accept the use of cookies and other data for the purposes described"]',
        'form[action*="consent"] button',
        'button:has-text("Accept all")',
        'button:has-text("Reject all")',
    ],
    "place_name": ["h1.DUwDvf", "h1"],
    "place_website": ['a[data-item-id="authority"]', 'a[aria-label^="Website:"]'],
    "place_phone_button": ['button[data-item-id^="phone:tel:"]', 'button[aria-label^="Phone:"]'],
    "place_address": ['button[data-item-id="address"]', 'button[aria-label^="Address:"]'],
    "rating_block": ["div.F7nice"],
    "review_text": [".wiI7pd", "span.wiI7pd"],
}

DEBUG_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug")


class MapsLayoutError(RuntimeError):
    """Raised when the expected Maps layout isn't found (likely a redesign)."""


async def _first_visible(page: Page, selectors: list[str], timeout: int = 4000):
    """Return the first locator from `selectors` that becomes visible, or None."""
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            await loc.wait_for(state="visible", timeout=timeout)
            return loc
        except PWTimeout:
            continue
    return None


async def _dismiss_consent(page: Page, log: LogFn) -> None:
    loc = await _first_visible(page, SELECTORS["consent_accept"], timeout=4000)
    if loc:
        try:
            await loc.click()
            await log("Dismissed Google consent dialog.")
            await human_delay(1.5, 3.0)
        except Exception:
            pass


async def _collect_place_urls(page: Page, max_results: int, log: LogFn) -> list[str]:
    """Gradually scroll the results feed and gather unique place URLs."""
    feed = await _first_visible(page, SELECTORS["results_feed"], timeout=8000)
    if feed is None:
        raise MapsLayoutError(
            "Could not find the Google Maps results panel. The page layout may "
            "have changed, or Google served a CAPTCHA/consent wall."
        )

    seen: list[str] = []
    stable_rounds = 0
    for _ in range(40):  # hard scroll cap
        # Gather links currently in the DOM.
        for sel in SELECTORS["result_links"]:
            links = page.locator(sel)
            count = await links.count()
            for i in range(count):
                href = await links.nth(i).get_attribute("href")
                if href and "/maps/place/" in href and href not in seen:
                    seen.append(href)
            if count:
                break

        await log(f"Found {len(seen)} listings so far…")
        if len(seen) >= max_results:
            break

        # Scroll the feed gradually and wait like a human would.
        await feed.evaluate("el => el.scrollBy(0, el.scrollHeight)")
        await human_delay(2.0, 4.0)

        # Detect the "end of list" sentinel or a stalled count.
        try:
            end = await page.locator('span:has-text("You\'ve reached the end")').count()
        except Exception:
            end = 0
        if end:
            await log("Reached the end of the results list.")
            break

        if len(seen) == 0:
            stable_rounds += 1
        else:
            prev = getattr(_collect_place_urls, "_prev", -1)
            stable_rounds = stable_rounds + 1 if len(seen) == prev else 0
            _collect_place_urls._prev = len(seen)
        if stable_rounds >= 3:
            await log("No new listings loading; stopping scroll.")
            break

    return seen[:max_results]


async def _extract_place(page: Page, url: str) -> Business:
    """Open one place URL and pull the fields we care about. Best-effort."""
    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
    await human_delay(2.0, 4.0)

    biz = Business(name="", maps_url=url)

    name_loc = await _first_visible(page, SELECTORS["place_name"], timeout=6000)
    if name_loc:
        biz.name = (await name_loc.inner_text()).strip()

    # Website: the <a data-item-id="authority"> href is the real site URL.
    for sel in SELECTORS["place_website"]:
        loc = page.locator(sel).first
        try:
            if await loc.count():
                href = await loc.get_attribute("href")
                if href and href.startswith("http"):
                    biz.website = href
                    break
        except Exception:
            pass

    # Phone: the number is embedded in the button's data-item-id / aria-label.
    for sel in SELECTORS["place_phone_button"]:
        loc = page.locator(sel).first
        try:
            if await loc.count():
                item = await loc.get_attribute("data-item-id") or ""
                m = re.search(r"phone:tel:(.+)$", item)
                if m:
                    biz.phone = m.group(1)
                else:
                    aria = await loc.get_attribute("aria-label") or ""
                    biz.phone = aria.replace("Phone:", "").strip()
                break
        except Exception:
            pass

    # Address.
    for sel in SELECTORS["place_address"]:
        loc = page.locator(sel).first
        try:
            if await loc.count():
                aria = await loc.get_attribute("aria-label") or ""
                biz.address = aria.replace("Address:", "").strip()
                break
        except Exception:
            pass

    # Rating + review count live together in the F7nice block, e.g. "4.6 (128)".
    for sel in SELECTORS["rating_block"]:
        loc = page.locator(sel).first
        try:
            if await loc.count():
                txt = await loc.inner_text()
                rm = re.search(r"([0-9]\.[0-9])", txt)
                cm = re.search(r"\(([\d,]+)\)", txt)
                if rm:
                    biz.rating = float(rm.group(1))
                if cm:
                    biz.review_count = int(cm.group(1).replace(",", ""))
                break
        except Exception:
            pass

    # A few visible review snippets (best-effort; used for pain flags).
    snippets: list[str] = []
    for sel in SELECTORS["review_text"]:
        try:
            revs = page.locator(sel)
            n = min(await revs.count(), 6)
            for i in range(n):
                t = (await revs.nth(i).inner_text()).strip()
                if t:
                    snippets.append(t)
            if snippets:
                break
        except Exception:
            pass
    biz.review_snippets = snippets

    if not biz.name:
        biz.name = "(name not found)"
    return biz


async def scrape_maps(
    state: str,
    city: str,
    niche: str,
    max_results: int,
    headed: bool,
    log: LogFn,
) -> list[Business]:
    """Run Stage 1 end-to-end and return a list of Business records."""
    query = f"{niche} in {city}, {state}"
    url = f"https://www.google.com/maps/search/{quote_plus(query)}"

    results: list[Business] = []
    async with BrowserSession(headed=headed) as session:
        page = await session.new_page()
        await log(f"Opening Google Maps for: {query!r}")
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except PWTimeout:
            raise MapsLayoutError("Google Maps did not load in time (network or block).")

        await human_delay(2.0, 4.0)
        await _dismiss_consent(page, log)

        try:
            place_urls = await _collect_place_urls(page, max_results, log)
        except MapsLayoutError:
            os.makedirs(DEBUG_DIR, exist_ok=True)
            shot = os.path.join(DEBUG_DIR, "maps_layout_error.png")
            try:
                await page.screenshot(path=shot, full_page=True)
                await log(f"Saved a debug screenshot to {shot}")
            except Exception:
                pass
            raise

        await log(f"Collected {len(place_urls)} listings. Opening each…")
        for idx, purl in enumerate(place_urls, 1):
            try:
                biz = await _extract_place(page, purl)
                results.append(biz)
                await log(f"[{idx}/{len(place_urls)}] Scraped: {biz.name}")
            except Exception as e:  # one bad listing must never stop the run
                await log(f"[{idx}/{len(place_urls)}] Skipped a listing ({e}).")
            await human_delay(2.0, 5.0)

    return results
