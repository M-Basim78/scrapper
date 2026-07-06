"""Plain data structures passed between the scraping/analysis stages.

These are intentionally simple dataclasses (not the DB rows and not the API
schemas) so each stage stays decoupled. db.py maps them to/from SQLite and
main.py maps them to JSON.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


# The fixed set of offers you sell. Stage 3 must pick one of these.
OFFERS = [
    "Voice Agent for missed calls",
    "AI Chatbot",
    "Booking Automation",
    "Website Rebuild",
]


@dataclass
class Business:
    """Stage 1 output: one listing scraped from Google Maps."""
    name: str
    address: str = ""
    phone: str = ""
    website: str = ""
    rating: Optional[float] = None
    review_count: Optional[int] = None
    # A handful of visible review snippets, used for pain-flag analysis.
    review_snippets: list[str] = field(default_factory=list)
    maps_url: str = ""


@dataclass
class Contact:
    """Stage 2 output: what we could pull off the business website."""
    emails: list[str] = field(default_factory=list)
    owner_names: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    # Heuristic signals used by Stage 3.
    has_contact_form: bool = False
    has_live_chat: bool = False
    has_online_booking: bool = False
    has_after_hours_contact: bool = False
    is_mobile_friendly: bool = True
    site_reachable: bool = True
    pages_visited: list[str] = field(default_factory=list)
    notes: str = ""  # e.g. "site timed out", "no website"


@dataclass
class Analysis:
    """Stage 3 output: qualification + the offer to pitch."""
    problems: list[str] = field(default_factory=list)
    pain_flags: list[str] = field(default_factory=list)
    hot: bool = False
    offer: str = ""
    pitch: str = ""
    mode: str = "free"  # "free" or "llm"


@dataclass
class Lead:
    """The joined record shown in the results table / CSV."""
    business: Business
    contact: Contact
    analysis: Analysis

    def to_row(self) -> dict:
        b, c, a = self.business, self.contact, self.analysis
        return {
            "name": b.name,
            "owner_name": "; ".join(c.owner_names),
            "email": "; ".join(c.emails),
            "phone": c.phones[0] if c.phones else b.phone,
            "website": b.website,
            "address": b.address,
            "rating": b.rating,
            "review_count": b.review_count,
            "hot": a.hot,
            "problems": "; ".join(a.problems),
            "pain_flags": "; ".join(a.pain_flags),
            "offer": a.offer,
            "pitch": a.pitch,
            "analysis_mode": a.mode,
        }
