"""Stage 3 — turn scraped signals into problems, a HOT flag, an offer + pitch.

Two modes, toggled per run:
  * FREE  — pure keyword/rule engine. No network, $0. The default.
  * LLM   — sends page text + reviews to Claude for richer analysis. Only used
            if you enable it AND ANTHROPIC_API_KEY is set in .env. The key stays
            server-side; it is never sent to the browser.

Both modes must choose exactly one offer from models.OFFERS.
"""
from __future__ import annotations

import json
import os

from .models import Business, Contact, Analysis, OFFERS

# Review phrases that signal missed-call / phone-capture pain -> HOT lead.
PHONE_PAIN_PHRASES = [
    "couldn't get through", "could not get through", "couldn't reach", "could not reach",
    "no answer", "no one answered", "nobody answered", "never answer",
    "on hold", "left on hold", "wait on hold", "hold forever",
    "voicemail", "went to voicemail", "straight to voicemail",
    "never called back", "didn't call back", "did not call back", "no call back",
    "hard to reach", "impossible to reach", "unresponsive", "doesn't answer the phone",
]

# Other review pains worth surfacing (not necessarily phone-capture -> not HOT).
OTHER_PAIN_PHRASES = {
    "no online booking": ["couldn't book online", "no online booking", "had to call to book"],
    "slow response": ["slow to respond", "took days to respond", "never responded", "no response"],
    "scheduling issues": ["double booked", "missed appointment", "cancelled my appointment"],
}


def _pain_flags(review_snippets: list[str]) -> tuple[list[str], bool]:
    """Return (flags, hot). hot = any phone-capture pain detected."""
    blob = " ".join(review_snippets).lower()
    flags: list[str] = []
    hot = False
    for phrase in PHONE_PAIN_PHRASES:
        if phrase in blob:
            flags.append(f'phone pain: "{phrase}"')
            hot = True
    for label, phrases in OTHER_PAIN_PHRASES.items():
        if any(p in blob for p in phrases):
            flags.append(label)
    # Dedupe while preserving order.
    seen = set()
    uniq = [f for f in flags if not (f in seen or seen.add(f))]
    return uniq, hot


def _detect_problems(contact: Contact) -> list[str]:
    problems: list[str] = []
    if not contact.site_reachable:
        problems.append("Website broken or unreachable")
        return problems  # nothing else to check on a dead site
    if not contact.is_mobile_friendly:
        problems.append("Not mobile-friendly (no viewport meta tag)")
    if not contact.has_contact_form:
        problems.append("No contact form detected")
    if not contact.has_online_booking:
        problems.append("No online booking")
    if not contact.has_live_chat:
        problems.append("No live chat")
    if not contact.has_after_hours_contact:
        problems.append("No visible after-hours contact")
    if not contact.emails:
        problems.append("No public email address")
    return problems


def _pick_offer(problems: list[str], hot: bool, contact: Contact) -> str:
    """Priority-ranked mapping from the biggest detected gap to one offer."""
    if hot:
        return "Voice Agent for missed calls"
    if not contact.site_reachable or "Not mobile-friendly (no viewport meta tag)" in problems:
        return "Website Rebuild"
    if not contact.has_online_booking:
        return "Booking Automation"
    if not contact.has_live_chat:
        return "AI Chatbot"
    return "AI Chatbot"


def _pitch(business: Business, offer: str, problems: list[str], hot: bool) -> str:
    name = business.name
    if offer == "Voice Agent for missed calls":
        return (f"Reviews mention callers can't get through to {name} — an AI voice agent "
                f"answers every missed call 24/7 so you stop losing booked jobs.")
    if offer == "Website Rebuild":
        issue = "your site isn't mobile-friendly" if not business.website else "your website has technical gaps"
        return f"Noticed {issue} — a fast, mobile-first rebuild would convert more of {name}'s visitors into calls."
    if offer == "Booking Automation":
        return (f"{name} has no way to book online — adding self-serve booking captures "
                f"customers after hours instead of sending them to a competitor.")
    # AI Chatbot
    return (f"{name}'s site has no live chat — an AI chatbot answers common questions "
            f"instantly and captures leads that would otherwise bounce.")


def analyze_free(business: Business, contact: Contact) -> Analysis:
    problems = _detect_problems(contact)
    pain_flags, hot = _pain_flags(business.review_snippets)
    offer = _pick_offer(problems, hot, contact)
    pitch = _pitch(business, offer, problems, hot)
    return Analysis(problems=problems, pain_flags=pain_flags, hot=hot,
                    offer=offer, pitch=pitch, mode="free")


# --------------------------------------------------------------------------
# LLM mode
# --------------------------------------------------------------------------
def llm_available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


_LLM_SYSTEM = (
    "You are a B2B sales analyst qualifying local-business leads for an agency that "
    "sells exactly four services. Analyze the provided website text and Google review "
    "snippets, then return STRICT JSON only."
)


def _llm_prompt(business: Business, contact: Contact, page_text: str) -> str:
    reviews = "\n".join(f"- {r}" for r in business.review_snippets) or "(none)"
    return f"""Business: {business.name}
Website: {business.website or '(none)'}
Detected signals: mobile_friendly={contact.is_mobile_friendly}, contact_form={contact.has_contact_form}, live_chat={contact.has_live_chat}, online_booking={contact.has_online_booking}, after_hours={contact.has_after_hours_contact}, emails_found={len(contact.emails)}

Google review snippets:
{reviews}

Website text (truncated):
\"\"\"
{page_text[:8000]}
\"\"\"

Pick the single best offer for this lead from EXACTLY this list:
{OFFERS}

Return JSON with this shape and nothing else:
{{
  "problems": ["short problem strings you can solve"],
  "pain_flags": ["review-based pains; include phone-capture pains if reviews mention missed calls/voicemail/no answer"],
  "hot": true/false,   // true ONLY if reviews indicate missed-call / phone-capture pain
  "offer": "one item copied verbatim from the list above",
  "pitch": "one specific sentence referencing the concrete problem found"
}}"""


def analyze_llm(business: Business, contact: Contact, page_text: str) -> Analysis:
    """Richer analysis via Claude. Falls back to FREE mode on any error."""
    try:
        import anthropic
    except ImportError:
        return analyze_free(business, contact)

    model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    try:
        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
        resp = client.messages.create(
            model=model,
            max_tokens=1024,
            system=_LLM_SYSTEM,
            messages=[{"role": "user", "content": _llm_prompt(business, contact, page_text)}],
        )
        text = next((b.text for b in resp.content if b.type == "text"), "")
        data = _extract_json(text)
        offer = data.get("offer", "")
        if offer not in OFFERS:  # keep the model honest
            offer = _pick_offer(data.get("problems", []), bool(data.get("hot")), contact)
        return Analysis(
            problems=list(data.get("problems", [])),
            pain_flags=list(data.get("pain_flags", [])),
            hot=bool(data.get("hot", False)),
            offer=offer,
            pitch=str(data.get("pitch", "")).strip() or _pitch(business, offer, [], bool(data.get("hot"))),
            mode="llm",
        )
    except Exception:
        # Never let an API hiccup crash the run — degrade to FREE.
        free = analyze_free(business, contact)
        free.mode = "free (llm fallback)"
        return free


def _extract_json(text: str) -> dict:
    text = text.strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1:
        return json.loads(text[start:end + 1])
    return {}
