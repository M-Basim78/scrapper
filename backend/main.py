"""FastAPI backend for the local B2B lead-gen tool.

Runs entirely on your machine. The React frontend (Vite dev server) talks to
these endpoints. The only secret (ANTHROPIC_API_KEY, optional) is read here on
the server from .env and never exposed to the browser.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# Load .env before importing modules that read os.getenv at call time.
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

from .core import db, analyzer, pipeline  # noqa: E402
from .core.pipeline import manager, DONE   # noqa: E402
from .states import US_STATES              # noqa: E402

app = FastAPI(title="Local B2B Lead Generator")

# The Vite dev server runs on :5173; allow it to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------
class SearchRequest(BaseModel):
    state: str
    city: str
    niche: str
    max_results: int = Field(default=20, ge=1, le=200)
    analysis_mode: str = "free"       # "free" | "llm"
    force: bool = False               # re-scrape even if cached


# --------------------------------------------------------------------------
# Config / meta
# --------------------------------------------------------------------------
@app.get("/api/config")
def config() -> dict:
    return {
        "llm_available": analyzer.llm_available(),
        "default_mode": os.getenv("DEFAULT_ANALYSIS_MODE", "free"),
        "offers": analyzer.OFFERS,
        "max_results_cap": int(os.getenv("MAX_RESULTS_CAP", "60")),
        "headed": os.getenv("HEADED", "true").lower() in ("1", "true", "yes", "on"),
    }


@app.get("/api/states")
def states() -> dict:
    return {"states": US_STATES}


# --------------------------------------------------------------------------
# Start a search (kicks off the pipeline as a background task)
# --------------------------------------------------------------------------
@app.post("/api/search")
async def start_search(req: SearchRequest) -> dict:
    if not req.city.strip() or not req.niche.strip() or not req.state.strip():
        raise HTTPException(400, "state, city and niche are all required.")

    cap = int(os.getenv("MAX_RESULTS_CAP", "60"))
    max_results = min(req.max_results, cap)

    job = manager.create()
    asyncio.create_task(
        pipeline.run_pipeline(
            job,
            state=req.state.strip(),
            city=req.city.strip(),
            niche=req.niche.strip(),
            max_results=max_results,
            analysis_mode=req.analysis_mode,
            force=req.force,
        )
    )
    return {"job_id": job.id, "max_results": max_results}


# --------------------------------------------------------------------------
# Live progress via Server-Sent Events
# --------------------------------------------------------------------------
@app.get("/api/jobs/{job_id}/stream")
async def stream(job_id: str):
    job = manager.get(job_id)
    if job is None:
        raise HTTPException(404, "unknown job")

    async def gen():
        # Replay any logs already produced before the client connected.
        for line in list(job.logs):
            yield _sse({"type": "log", "message": line})
        while True:
            item = await job.queue.get()
            if item is DONE:
                yield _sse({
                    "type": "done",
                    "status": job.status,
                    "error": job.error,
                    "search_id": job.search_id,
                })
                break
            yield _sse(item)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj)}\n\n"


# --------------------------------------------------------------------------
# Results + filtering + export
# --------------------------------------------------------------------------
def _filtered_rows(search_id: int, hot_only: bool, has_email: bool, offer: str):
    search = db.get_search(search_id)
    if search is None:
        raise HTTPException(404, "unknown search")
    rows = [lead.to_row() for lead in db.get_leads(search_id)]
    if hot_only:
        rows = [r for r in rows if r["hot"]]
    if has_email:
        rows = [r for r in rows if r["email"]]
    if offer:
        rows = [r for r in rows if r["offer"] == offer]
    return search, rows


@app.get("/api/searches/{search_id}/results")
def results(search_id: int, hot_only: bool = False, has_email: bool = False, offer: str = "") -> dict:
    search, rows = _filtered_rows(search_id, hot_only, has_email, offer)
    return {
        "search": {
            "id": search["id"], "state": search["state"],
            "city": search["city"], "niche": search["niche"],
        },
        "count": len(rows),
        "results": rows,
    }


CSV_FIELDS = [
    "name", "owner_name", "email", "phone", "website", "address",
    "rating", "review_count", "hot", "problems", "pain_flags",
    "offer", "pitch", "analysis_mode",
]


@app.get("/api/searches/{search_id}/export.csv")
def export_csv(search_id: int, hot_only: bool = False, has_email: bool = False, offer: str = ""):
    search, rows = _filtered_rows(search_id, hot_only, has_email, offer)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r.get(k, "") for k in CSV_FIELDS})
    fname = f"leads_{search['city']}_{search['niche']}".replace(" ", "_").lower()
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'},
    )


# --------------------------------------------------------------------------
# Optionally serve a built frontend (frontend/dist) so you can run one process.
# During development you'll usually use the Vite dev server on :5173 instead.
# --------------------------------------------------------------------------
_DIST = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")
if os.path.isdir(_DIST):
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="frontend")
