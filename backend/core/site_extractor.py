"""Stage 2 — visit a business website and extract contact info + site signals.

Public business websites ONLY. We never touch LinkedIn or any login-gated page
(ToS + ban risk). From the homepage we follow likely Contact/About/Team pages
and aggregate:
  * emails (mailto links + regex on visible text)
  * owner / founder / doctor names (heuristics around role keywords)
  * phone numbers
  * boolean signals Stage 3 turns into "problems" (contact form, live chat,
    online booking, after-hours contact, mobile-friendliness)

Everything is best-effort and heavily guarded: a hostile/slow/broken site logs
a note and returns whatever we have, never raising.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse
from typing import Callable, Awaitable

from playwright.async_api import TimeoutError as PWTimeout

from .browser import BrowserSession, human_delay  # noqa: F401 (re-exported for callers)
from .models import Contact

LogFn = Callable[[str], Awaitable[None]]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+?1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}")

# Junk that matches the email regex but isn't a real contact address.
EMAIL_BLOCKLIST = ("sentry", "example.com", "@2x", ".png", ".jpg", ".gif", "wixpress", "@sentry")

ROLE_WORDS = ("owner", "founder", "co-founder", "principal", "president", "ceo", "proprietor", "director")

# Widget signatures (searched in raw HTML, lowercased).
CHAT_SIGNS = ("intercom", "drift.com", "tawk.to", "crisp.chat", "livechat", "zendesk",
              "tidio", "hubspot", "messenger/", "gorgias", "olark")
BOOKING_SIGNS = ("calendly", "acuityscheduling", "squareup.com/appointments", "opentable",
                 "resy.com", "setmore", "booksy", "schedulicity", "vagaro", "mindbody",
                 "book now", "book online", "schedule appointment", "request appointment")
AFTER_HOURS_SIGNS = ("24/7", "24 hours", "24-hour", "after hours", "after-hours", "emergency service",
                     "emergency call", "always open")

# Link text/href fragments that point at pages worth visiting.
CONTACT_LINK_HINTS = ("contact", "about", "team", "staff", "our-team", "meet", "who-we-are")


def _clean_emails(text: str) -> list[str]:
    found = []
    for e in EMAIL_RE.findall(text):
        el = e.lower()
        if any(b in el for b in EMAIL_BLOCKLIST):
            continue
        if el not in found:
            found.append(el)
    return found


def _clean_phones(text: str) -> list[str]:
    out = []
    for p in PHONE_RE.findall(text):
        digits = re.sub(r"\D", "", p)
        if 10 <= len(digits) <= 11:
            norm = p.strip()
            if norm not in out:
                out.append(norm)
    return out[:5]


# Capitalized words that look like names but aren't (trim these off matches).
NAME_STOPWORDS = {
    "The", "Our", "We", "Us", "Your", "Blends", "Team", "Family", "Office",
    "Dental", "Medical", "Clinic", "Center", "Studio", "Group", "Care",
    "Services", "Welcome", "Meet", "About", "Contact", "Home", "Today",
    "Book", "Call", "New", "Patient", "Patients", "Practice",
}


def _clean_name(raw: str) -> str:
    """Collapse whitespace and trim trailing non-name filler words."""
    parts = [p for p in re.split(r"\s+", raw.strip()) if p]
    while parts and parts[-1].strip(".,").capitalize() in NAME_STOPWORDS:
        parts.pop()
    return " ".join(parts)


def _find_owner_names(text: str) -> list[str]:
    # Work on a whitespace-collapsed copy so matches never carry newlines.
    text = re.sub(r"\s+", " ", text)
    names: list[str] = []

    # "Dr. Jane Smith" style (max two name words, trailing filler stripped).
    for m in re.finditer(r"\bDr\.?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,1})", text):
        n = _clean_name(m.group(1))
        if n:
            names.append("Dr. " + n)

    role_alt = "|".join(ROLE_WORDS)
    name_pat = r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}"
    # "Jane Smith, Owner" / "Jane Smith - Founder"
    for m in re.finditer(rf"({name_pat})\s*[,\-–—]\s*(?:{role_alt})\b", text, re.I):
        names.append(_clean_name(m.group(1)))
    # "Owner: Jane Smith" / "Founder Jane Smith"
    for m in re.finditer(rf"(?:{role_alt})\s*[:\-–—]?\s+({name_pat})", text, re.I):
        names.append(_clean_name(m.group(1)))

    # Dedupe case-insensitively and drop names contained within a longer one
    # (e.g. keep "Dr. Marc Alber", drop the bare "Dr. Marc" fragment).
    cleaned = [n for n in (s.strip() for s in names) if n and len(n) < 60]
    out: list[str] = []
    for n in cleaned:
        low = n.lower()
        if any(low == o.lower() for o in out):
            continue
        # skip if this is a strict substring of an already-kept longer name
        if any(low != o.lower() and low in o.lower() for o in out):
            continue
        # drop shorter existing entries that this one supersedes
        out = [o for o in out if o.lower() not in low or o.lower() == low]
        out.append(n)
    return out[:4]


def _same_domain(base: str, link: str) -> bool:
    try:
        return urlparse(base).netloc.split(":")[0].replace("www.", "") == \
               urlparse(link).netloc.split(":")[0].replace("www.", "")
    except Exception:
        return False


async def extract_site(session: BrowserSession, website: str, log: LogFn) -> tuple[Contact, str]:
    """Return (Contact, aggregated_page_text). Never raises.

    Uses a page from the shared `session` (one Chromium for the whole run)
    rather than launching a browser per site.
    """
    contact = Contact()
    if not website:
        contact.site_reachable = False
        contact.notes = "no website"
        return contact, ""

    if not website.startswith("http"):
        website = "https://" + website

    all_text_parts: list[str] = []
    all_html = ""

    page = await session.new_page()
    try:
        try:
            await page.goto(website, wait_until="domcontentloaded", timeout=25000)
        except (PWTimeout, Exception) as e:
            contact.site_reachable = False
            contact.notes = f"homepage failed to load ({type(e).__name__})"
            await log(f"  website unreachable: {website}")
            return contact, ""

        await human_delay(1.5, 3.0)

        # Which pages to visit: homepage + a few contact/about/team links.
        to_visit = [website]
        try:
            anchors = page.locator("a")
            n = min(await anchors.count(), 120)
            candidates: list[str] = []
            for i in range(n):
                a = anchors.nth(i)
                href = await a.get_attribute("href")
                txt = (await a.inner_text() or "").lower()
                if not href:
                    continue
                full = urljoin(website, href)
                if not full.startswith("http") or not _same_domain(website, full):
                    continue
                if any(h in href.lower() for h in CONTACT_LINK_HINTS) or \
                   any(h in txt for h in CONTACT_LINK_HINTS):
                    if full not in candidates:
                        candidates.append(full)
            to_visit += candidates[:3]
        except Exception:
            pass

        for i, url in enumerate(to_visit):
            try:
                if i > 0:  # homepage already loaded
                    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    await human_delay(1.5, 3.0)
                html = (await page.content()).lower()
                text = await page.inner_text("body")
                all_html += html
                all_text_parts.append(text)
                contact.pages_visited.append(url)

                # mailto links are the most reliable email source.
                mailtos = page.locator('a[href^="mailto:"]')
                for j in range(min(await mailtos.count(), 10)):
                    href = await mailtos.nth(j).get_attribute("href") or ""
                    addr = href.replace("mailto:", "").split("?")[0].strip()
                    if addr and "@" in addr:
                        all_text_parts.append(addr)

                # Contact form: a <form> containing an email/text input.
                if await page.locator('form input[type="email"], form textarea').count():
                    contact.has_contact_form = True
            except Exception as e:
                await log(f"  skipped a page ({type(e).__name__})")
                continue
    finally:
        try:
            await page.close()
        except Exception:
            pass

    full_text = "\n".join(all_text_parts)

    contact.emails = _clean_emails(full_text)
    contact.phones = _clean_phones(full_text)
    contact.owner_names = _find_owner_names(full_text)
    contact.has_live_chat = any(s in all_html for s in CHAT_SIGNS)
    contact.has_online_booking = any(s in all_html for s in BOOKING_SIGNS)
    contact.has_after_hours_contact = any(s in full_text.lower() for s in AFTER_HOURS_SIGNS)
    contact.is_mobile_friendly = 'name="viewport"' in all_html or "name='viewport'" in all_html

    await log(
        f"  emails={len(contact.emails)} phones={len(contact.phones)} "
        f"owners={len(contact.owner_names)} chat={contact.has_live_chat} "
        f"booking={contact.has_online_booking}"
    )
    # Trim page text handed to the (optional) LLM stage to keep tokens sane.
    return contact, full_text[:12000]
