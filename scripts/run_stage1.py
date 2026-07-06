"""Run only Stage 1 (Google Maps) at scale and persist businesses to the app DB.

Used to gather the lead list; Stage 2 enrichment is done separately (from a
network that isn't blocked by small-business WAFs) and merged back in.
"""
import asyncio
import json
import sys

sys.path.insert(0, ".")
from backend.core import db
from backend.core.maps_scraper import scrape_maps


async def log(msg: str) -> None:
    print(msg, flush=True)


async def main():
    state, city, niche, n = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    db.init_db()
    businesses = await scrape_maps(state, city, niche, n, headed=False, log=log)
    search_id = db.create_or_reset_search(state, city, niche, n)
    dump = []
    for b in businesses:
        bid = db.save_business(search_id, b)
        dump.append({"id": bid, "name": b.name, "website": b.website,
                     "phone": b.phone, "address": b.address, "rating": b.rating,
                     "review_count": b.review_count, "review_snippets": b.review_snippets})
    with open("data/stage1.json", "w", encoding="utf-8") as f:
        json.dump({"search_id": search_id, "businesses": dump}, f, indent=2)
    print(f"\nSTAGE1 DONE: search_id={search_id} businesses={len(dump)} "
          f"with_website={sum(1 for d in dump if d['website'])}")


asyncio.run(main())
