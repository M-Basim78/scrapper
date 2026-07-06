"""Merge enrichment into the app DB, run Stage 3, and export the lead list.

enrichment.json (produced by the WebFetch enrichment pass) is a list of:
  {"id": <business_id>, "emails": [...], "owner_names": [...], "phones": [...],
   "has_contact_form": bool, "has_live_chat": bool, "has_online_booking": bool,
   "has_after_hours_contact": bool, "is_mobile_friendly": bool,
   "site_reachable": bool, "notes": str}

Businesses without an entry keep a default Contact (site_reachable = has-website).
"""
import csv
import json
import sys

sys.path.insert(0, ".")
from backend.core import db, analyzer
from backend.core.models import Contact

stage1 = json.load(open("data/stage1.json", encoding="utf-8"))
search_id = stage1["search_id"]
by_id = {b["id"]: b for b in stage1["businesses"]}

try:
    enrich = {e["id"]: e for e in json.load(open("data/enrichment.json", encoding="utf-8"))}
except FileNotFoundError:
    enrich = {}

leads = db.get_leads(search_id)  # ordered; but we need ids -> re-query rows
rows = db.get_business_rows(search_id)

count_hot = 0
for row in rows:
    bid = row["id"]
    biz_json = by_id.get(bid, {})
    e = enrich.get(bid)
    if e:
        contact = Contact(
            emails=e.get("emails", []),
            owner_names=e.get("owner_names", []),
            phones=e.get("phones", []),
            has_contact_form=e.get("has_contact_form", False),
            has_live_chat=e.get("has_live_chat", False),
            has_online_booking=e.get("has_online_booking", False),
            has_after_hours_contact=e.get("has_after_hours_contact", False),
            is_mobile_friendly=e.get("is_mobile_friendly", True),
            site_reachable=e.get("site_reachable", True),
            notes=e.get("notes", "enriched via web fetch"),
        )
    else:
        has_site = bool(row["website"])
        contact = Contact(site_reachable=has_site,
                          notes="" if has_site else "no website")
    db.update_business_contact(bid, contact)

    # Rebuild a Business for the analyzer from the stored row.
    from backend.core.models import Business
    biz = Business(name=row["name"], website=row["website"] or "",
                   phone=row["phone"] or "", address=row["address"] or "",
                   rating=row["rating"], review_count=row["review_count"],
                   review_snippets=json.loads(row["review_snippets"] or "[]"))
    analysis = analyzer.analyze_free(biz, contact)
    db.update_business_analysis(bid, analysis)
    if analysis.hot:
        count_hot += 1

leads = db.get_leads(search_id)
with open("data/leads_export.csv", "w", newline="", encoding="utf-8") as f:
    fields = ["name", "owner_name", "email", "phone", "website", "address",
              "rating", "review_count", "hot", "problems", "pain_flags",
              "offer", "pitch", "analysis_mode"]
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    for lead in leads:
        r = lead.to_row()
        w.writerow({k: r.get(k, "") for k in fields})

with_email = sum(1 for l in leads if l.contact.emails)
with_owner = sum(1 for l in leads if l.contact.owner_names)
print(f"FINALIZED: {len(leads)} leads | HOT={count_hot} | with_email={with_email} "
      f"| with_owner={with_owner} | search_id={search_id}")
print("CSV -> data/leads_export.csv")
