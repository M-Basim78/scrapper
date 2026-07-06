# Local B2B Lead Generator

A desktop tool that runs **entirely on your machine**. You enter a US
state/city + business niche in a browser GUI; the app:

1. **Stage 1 — Google Maps** (Playwright): scrapes matching local businesses
   (name, address, phone, website, rating, review count, review snippets).
2. **Stage 2 — Websites** (Playwright): visits each business site, follows
   Contact/About/Team pages, and extracts emails, owner/founder/doctor names,
   phone numbers, and site signals (contact form, live chat, online booking,
   after-hours contact, mobile-friendliness). **Public business sites only —
   no LinkedIn, no login-gated pages.**
3. **Stage 3 — Analysis & offer matching**: flags website problems + review
   pain (e.g. "couldn't get through", "voicemail", "never called back" → **HOT**),
   and suggests one offer per lead from a fixed list, with a one-line pitch.

Output: a filterable results table + CSV export.

Everything is **free** (no paid APIs) by default. An optional LLM mode uses the
Anthropic API for richer analysis — off unless you turn it on.

---

## Architecture

- **Backend:** Python + FastAPI + Playwright (Chromium). SQLite for storage and
  per-search caching. Server-Sent Events stream live progress to the GUI.
- **Frontend:** React (Vite dev server), talking to the backend over `/api`.
- **Secrets:** any API key lives in a server-side `.env`, read only by the
  Python backend. It never reaches the browser.

```
backend/
  main.py            FastAPI app: endpoints, SSE, CSV export
  states.py          US states for the dropdown
  core/
    models.py        dataclasses (Business, Contact, Analysis, Lead) + OFFERS
    db.py            SQLite + per-search cache
    browser.py       shared Playwright session + anti-blocking
    maps_scraper.py  Stage 1  ← the fragile part (selectors live here)
    site_extractor.py Stage 2
    analyzer.py      Stage 3 (FREE rules + optional LLM)
    pipeline.py      job registry + Stage 1→2→3 orchestration
frontend/            React GUI (Vite)
data/leads.db        SQLite (created on first run, gitignored)
.env.example         copy to .env; only needed for LLM mode
```

---

## Setup

**Prerequisites:** Python 3.10+ and Node.js 18+.

### 1. Backend

```bash
# from the project root
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python -m playwright install chromium
```

### 2. Environment (optional)

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

You only need to edit `.env` if you want **LLM mode**. Set `ANTHROPIC_API_KEY`.
FREE mode needs nothing.

### 3. Frontend

```bash
cd frontend
npm install
```

---

## Running

Open **two terminals** from the project root.

**Terminal 1 — backend:**
```bash
# with the venv activated
uvicorn backend.main:app --reload --port 8000
```

**Terminal 2 — frontend:**
```bash
cd frontend
npm run dev
```

Then open **http://localhost:5173**.

A Chromium window will open when you start a search (headed by default so you
can watch it — set `HEADED=false` in `.env` to hide it). If Google shows a
CAPTCHA, solve it in that window and the run continues.

> **Single-process option:** run `npm run build` in `frontend/`, then just start
> the backend — it will serve the built UI at http://localhost:8000.

---

## Using it

1. Pick a state, type a city and niche (e.g. "med spas"), set max results.
2. Choose **FREE** (default, $0) or **LLM** analysis mode.
3. Click **Find leads** and watch the live log.
4. Filter by **HOT only / Has email / offer type**, then **Export CSV**.

Results are cached per (state, city, niche). Re-running the same search loads
instantly from SQLite unless you tick **Force re-scrape**.

---

## Avoiding Google rate-limits / blocks

The tool already does the sane things: a realistic user-agent, randomized 2–5s
delays between actions, gradual scrolling, headed browsing, and a hard results
cap (`MAX_RESULTS_CAP`, default 60). To stay unblocked:

- **Keep batches modest.** Scrape tens of businesses, not thousands. Do a few
  focused searches rather than one giant sweep.
- **Space runs out.** Don't hammer back-to-back large searches.
- **Leave the delays on.** They're the main thing keeping you human-paced.
- If you hit a CAPTCHA, solve it manually in the headed window — there is no
  free, legal way to bypass it, and trying to is what gets you hard-blocked.

**Expect occasional selector maintenance.** Google changes the Maps DOM
periodically and the class names are obfuscated. All Maps selectors are isolated
in `backend/core/maps_scraper.py` (the `SELECTORS` block) with fallbacks. If a
run reports "Could not find the results panel", check the debug screenshot in
`backend/debug/` and update that block — it's usually a 5-minute fix, not a
rewrite. This is inherent to Maps scraping.

**Realistic expectations:** owner-name and email extraction are hit-or-miss —
many small-business sites simply don't expose an email or a named owner. The
"has email" filter helps you focus on the ones that do. Site-quality signals
(mobile-friendly, live chat, booking) are heuristic, not a full audit.

---

## Legal note

This tool collects **only public data** and is intended for legitimate B2B
outreach and research. Use it responsibly:

- Scrape only publicly visible information; never anything behind a login.
- **No LinkedIn or other ToS-restricted / auth-gated automation.**
- Respect `robots.txt` and site terms; keep request volume reasonable and
  human-paced.
- Follow applicable laws on outreach (e.g. CAN-SPAM, and phone/DNC rules) when
  you contact the leads.

You are responsible for how you use the data you collect.
