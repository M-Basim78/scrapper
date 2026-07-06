"""Job registry + the end-to-end pipeline (Stage 1 -> 2 -> 3).

A "job" is one run of a search. It streams progress lines to the GUI via an
asyncio.Queue (consumed by the SSE endpoint) and persists everything to SQLite
as it goes, so results survive a page refresh and are cached for next time.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import dataclass, field
from typing import Optional

from . import db
from .browser import BrowserSession
from .maps_scraper import scrape_maps, MapsLayoutError
from .site_extractor import extract_site
from . import analyzer
from .models import Business

# Sentinel pushed onto a job's queue when the run finishes (success or error).
DONE = object()


@dataclass
class Job:
    id: str
    search_id: Optional[int] = None
    status: str = "pending"          # pending | running | done | error
    error: str = ""
    logs: list[str] = field(default_factory=list)
    queue: "asyncio.Queue" = field(default_factory=asyncio.Queue)
    total: int = 0
    processed: int = 0


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}

    def create(self) -> Job:
        job = Job(id=uuid.uuid4().hex[:12])
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)


manager = JobManager()


def _bool_env(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


async def _log(job: Job, msg: str) -> None:
    job.logs.append(msg)
    await job.queue.put({"type": "log", "message": msg})


async def _progress(job: Job) -> None:
    await job.queue.put({"type": "progress", "processed": job.processed, "total": job.total})


async def run_pipeline(
    job: Job,
    state: str,
    city: str,
    niche: str,
    max_results: int,
    analysis_mode: str,
    force: bool,
) -> None:
    """Full run. Guarded so nothing here can take the server down."""
    headed = _bool_env("HEADED", True)
    job.status = "running"
    try:
        # ---- Cache check -------------------------------------------------
        existing = db.find_search(state, city, niche)
        if existing and not force:
            job.search_id = existing["id"]
            leads = db.get_leads(job.search_id)
            if leads:
                await _log(job, f"Loaded {len(leads)} cached results (no re-scrape). "
                                f"Tick 'force re-scrape' to refresh.")
                job.total = job.processed = len(leads)
                await _progress(job)
                job.status = "done"
                await job.queue.put(DONE)
                return

        job.search_id = db.create_or_reset_search(state, city, niche, max_results)

        # ---- Stage 1: Google Maps ---------------------------------------
        await _log(job, "Stage 1 — scraping Google Maps…")
        try:
            businesses: list[Business] = await scrape_maps(
                state, city, niche, max_results, headed,
                lambda m: _log(job, m),
            )
        except MapsLayoutError as e:
            job.status = "error"
            job.error = str(e)
            await _log(job, f"ERROR: {e}")
            await job.queue.put(DONE)
            return

        if not businesses:
            await _log(job, "No businesses found. Try a broader niche or a bigger city.")
            job.status = "done"
            await job.queue.put(DONE)
            return

        job.total = len(businesses)
        await _log(job, f"Stage 1 done — {len(businesses)} businesses. "
                        f"Stage 2 — visiting websites…")

        use_llm = analysis_mode == "llm" and analyzer.llm_available()
        if analysis_mode == "llm" and not use_llm:
            await _log(job, "LLM mode requested but ANTHROPIC_API_KEY is not set — "
                            "falling back to FREE mode.")

        # ---- Stage 2 + 3: websites + analysis (shared browser) ----------
        async with BrowserSession(headed=headed) as session:
            for i, biz in enumerate(businesses, 1):
                biz_id = db.save_business(job.search_id, biz)
                await _log(job, f"[{i}/{len(businesses)}] {biz.name}")

                page_text = ""
                try:
                    contact, page_text = await extract_site(
                        session, biz.website, lambda m: _log(job, m)
                    )
                except Exception as e:  # one bad site never stops the run
                    from .models import Contact
                    contact = Contact(site_reachable=False, notes=f"extract error: {e}")
                    await _log(job, f"  extraction failed ({type(e).__name__})")
                db.update_business_contact(biz_id, contact)

                # Stage 3
                if use_llm:
                    analysis = analyzer.analyze_llm(biz, contact, page_text)
                else:
                    analysis = analyzer.analyze_free(biz, contact)
                db.update_business_analysis(biz_id, analysis)

                flag = "🔥 HOT" if analysis.hot else "•"
                await _log(job, f"  {flag} → offer: {analysis.offer}")

                job.processed = i
                await _progress(job)

        await _log(job, "Done. Results are ready.")
        job.status = "done"
    except Exception as e:  # last-resort guard
        job.status = "error"
        job.error = f"{type(e).__name__}: {e}"
        await _log(job, f"FATAL: {job.error}")
    finally:
        await job.queue.put(DONE)
