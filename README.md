# Compliance chatbot

Offline chatbot for Indian compliance questions (GST, TDS/income tax, Companies Act, EPF/ESI, labour codes).
Runs Llama 3.2 3B on Ollama and answers only from our dataset and official government documents, with citations.

Design and plan: see the "Compliance chatbot: system design" and "agile delivery plan" docs.

## Setup (Windows, Python 3.11)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

Ollama must be running with `llama3.2:3b` pulled.

## Run

```powershell
.\.venv\Scripts\uvicorn app.api:app --port 8000
```

Then open http://127.0.0.1:8000/health

## Test

```powershell
.\.venv\Scripts\pytest -q
```

## Measure model speed

```powershell
.\.venv\Scripts\python scripts\benchmark_llm.py
```

Close heavy apps first: the model needs about 3 GB of free RAM.

## Settings (environment variables)

| Variable | Default |
| --- | --- |
| `OLLAMA_URL` | `http://127.0.0.1:11434` |
| `LLM_MODEL` | `llama3.2:3b` |
| `EMBED_MODEL` | `nomic-embed-text` |
| `DATASET_DIR` | `D:\compliance-dataset` (read-only source data) |
| `NUM_CTX` | `4096` |

## Register answers (Sprint 1)

Load the compliance register into the facts store (SQLite at `data\facts.db` by default):

```powershell
.\.venv\Scripts\python -m app.facts.importer "D:\Downloads\Compliance requirements register - final.xlsx"
```

Ask questions in the terminal:

```powershell
.\.venv\Scripts\python -m app.cli
```

Or call the API: `POST /ask` with `{"question": "When is GSTR-3B due?"}`.
After re-importing a changed register, call `POST /reload` (or restart the server).

### Use PostgreSQL instead of SQLite

1. Create the database and user (psql asks for the new password):
   `& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -f scripts\setup_postgres.sql`
2. Set `DATABASE_URL` for your Windows user:
   `[Environment]::SetEnvironmentVariable('DATABASE_URL', 'postgresql+psycopg://compliance_app:<password>@localhost/compliance', 'User')`
3. Open a new terminal and run the importer again.

## Answers from the knowledge files (Sprint 2)

Questions about due dates and penalties for a known form are answered from the register.
Everything else is answered from the 10 knowledge files: hybrid search (BM25 + bge-m3 vectors, merged
by RRF) picks the top 3 passages, and Llama 3.2 3B answers only from them, with [n] citations.
It says "not found" instead of guessing when no passage is similar enough, when the model replies
NOT_FOUND, or when the answer has no citation or contains a number that is not in the passages.

Build the index (re-run after the knowledge files change):

```powershell
.\.venv\Scripts\python -m app.rag.index
```

Score it on the 73 Q&A pairs:

```powershell
.\.venv\Scripts\python scripts\eval_qa.py
.\.venv\Scripts\python scripts\eval_qa.py --generate --limit 10
```

Document answers take about a minute on this laptop; close heavy apps so about 4 GB of RAM is free.

## Chat page (Sprint 3)

A React + TypeScript page in `web/`, served by FastAPI at http://127.0.0.1:8000 once built:

```powershell
cd web; npm install; npm run build; cd ..
.\.venv\Scripts\uvicorn app.api:app --port 8000
```

For page development with live reload, run the API as above and `npm run dev` in `web/` (http://localhost:5173).

- `POST /ask/stream` streams newline-delimited JSON: `status`, `draft` (unchecked text while the model writes),
  then one `final` event with the checked answer, sources and as-of dates. The page shows the draft in grey
  and replaces it with the final answer.
- Users rate each answer; ratings are stored in the `feedback` table. Export them for the expert:

```powershell
.\.venv\Scripts\python scripts\export_feedback.py
```

## Official websites: our own search index (no API key)

The bot keeps a local copy of the open official sites and searches it together with the knowledge files
(knowledge files get a +0.08 similarity preference; the best 3 passages from either go to the model).
An answer that cites an official page is labelled "not yet reviewed by the expert" and queued for review. No API key or internet is needed at question time.

```powershell
.\.venv\Scripts\python -m app.web.crawl            # all sites
.\.venv\Scripts\python -m app.web.crawl cbic       # one site
```

- Sites: GST tutorial, CBIC GST, Income Tax help pages, EPFO (see `SITES` in `app/web/crawl.py`).
  incometaxindia.gov.in, labour.gov.in, gst.gov.in, pib.gov.in, indiacode.nic.in and mca.gov.in refuse
  automated access, and that is respected; esic.gov.in was unreachable.
- Polite: obeys robots.txt, one request a second, stays inside each site's section; Hindi copies and draft
  Bills are skipped. Pages are saved in `data/site_index/pages/`; re-running only rewrites changed pages.
- Documents whose newest year is before 2020 are never used for answers (CBIC still hosts 2017 FAQs on the
  Model GST Law). Each source shows its document year and fetch date.
- After a crawl, call `POST /reload` or restart the server.

## Daily update (new notifications, due-date changes)

```powershell
.\.venv\Scripts\python -m app.web.daily          # once a day; a second run the same day does nothing
.\.venv\Scripts\python -m app.web.daily --force  # run again today
powershell -ExecutionPolicy Bypass -File scripts\schedule_daily.ps1   # schedule it every day at 07:00
```

- Re-crawls the official sites. New and changed pages are searchable at once, labelled "not yet reviewed".
- Picks out new notifications, circulars and advisories, and changed lines about due dates, extensions,
  late fees or waivers, and names the register rows they may affect (by form code, e.g. GSTR-3B).
- Writes `data/updates/<date>.md`, adds the items to the `site_updates` table (the "Website updates" sheet
  of `scripts/export_feedback.py`) and reloads a running server. Log: `data/logs/daily-<date>.log`.
- The register is never edited automatically: the expert applies confirmed due-date changes to the Excel
  register and re-imports it.

## Live fallback to official websites (optional, Brave key)

If the saved pages have nothing either and a Brave key is set, the bot searches official government
websites only (Brave Search API, limited to an allowlist in `app/web/official.py`: CBIC, GST portal,
Income Tax, MCA, EPFO, ESIC, Labour, e-Gazette, India Code, PIB). It reads up to 3 pages, picks the best
passages, and answers with the same citation and number checks. Such answers are labelled
"Live from an official government website; not yet reviewed by the expert" and queued in the `web_review`
table; `scripts\export_feedback.py` puts them on a second sheet for the expert.

Turn it on by saving a Brave Search API key for your Windows user (then restart the server):

```powershell
[Environment]::SetEnvironmentVariable('BRAVE_API_KEY', 'YOUR_KEY', 'User')
```

Set `WEB_FALLBACK=0` to stay fully offline. Note: with the fallback on, the question text is sent to Brave.
Some sites (MCA) block automated requests; those pages are skipped.
