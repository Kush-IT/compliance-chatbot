# Compliance chatbot

Offline chatbot for Indian compliance questions (GST, TDS/income tax, Companies Act, EPF/ESI, labour codes).
Runs Llama 3.2 3B on Ollama and answers only from our dataset and official government documents, with citations.

Design and plan: see the "Compliance chatbot: system design" and "agile delivery plan" docs.

## Setup (Windows, Python 3.11)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

Ollama must be running with `llama3.2:3b` and `bge-m3` pulled. (`qwen2.5:7b` is more complete but about 2.7x slower on this laptop: set `LLM_MODEL=qwen2.5:7b` to use it.)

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
| `EMBED_MODEL` | `bge-m3` |
| `DATASET_DIR` | `D:\compliance-dataset` (read-only source data) |
| `NUM_CTX` | `4096` |
| `WARMUP` | `1` (load indexes and models when the server starts; `0` = off) |
| `BACKUP_DIR` | `D:\compliance-bot\backups` (better: another drive or a USB disk) |
| `BACKUP_KEEP` | `14` (newest backups kept) |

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

## Laws and rules (Sprint 4)

```powershell
.\.venv\Scripts\python -m app.laws.index        # extract (OCR where needed), split by section, save data/laws/chunks.jsonl
.\.venv\Scripts\python scripts\eval_retrieval.py  # recall on knowledge-file and law questions (~15 min, no answers)
```

- `app/laws/catalog.py` lists every PDF in the dataset with its title, area, regime (e.g. Income-tax Act 1961 vs
  2025), as-of date and whether it is searched. 34 of 40 are searched; left out: superseded CGST Act (Aug 2021),
  IGST *Bill*, scanned ESI Act (text copy used), the older SS Code copy, and `Code on Social Security, 2020.pdf`,
  which actually contains the Industrial Relations Code.
- Text with PyMuPDF; pages with no text layer are OCR'd with Tesseract. Acts and Rules are split by section/rule
  (contents pages and amendment footnotes skipped, Hindi lines of bilingual Gazettes dropped): ~11,900 chunks,
  each tagged with law, chapter, section, regime, as-of date and PDF page.
- Search: BM25 over all chunks + section-heading match (+ any section the question names, e.g. "section 16 of the
  CGST Act"), limited to the law or area the question is about, then a cross-encoder reranker
  (FlashRank ms-marco-MiniLM-L-12-v2, ~22 MB, CPU, ~3 s).
- Answers: knowledge files, saved official pages and laws are scored together by the reranker; the reviewed
  knowledge files and any law the question names get a 0.04 head start. The bge-m3 similarity gate (0.50) still
  decides whether anything relevant was found.
- Eval, 11 Dec 2026: knowledge-file questions 67/67 with the expected file in the top 3; law questions
  (`eval/law_questions.jsonl`) recall@5 28/30 (93%).
- `LAWS=0` switches law search off.

## Safe answers (Sprint 5)

Every question runs through one fixed LangGraph flow (`app/flow.py`):

    clarify -> register -> retrieve -> write -> check -> (live web) -> fallback

- **Right Income-tax Act for the period** (`app/regime.py`). The rule comes from the dataset (register #17, IT Act 2025 s.536):
  FY 2025-26 and earlier (AY 2026-27 and earlier) use the Income-tax Act, 1961 and Rules, 1962. Tax year 2026-27 onward
  uses the Income-tax Act, 2025 and Rules, 2026. "FY", "AY", "tax year", month-and-year ("March 2026") and "this/last year"
  are all understood. The law search, the prompt and the answer note then use only that Act.
- **Asks first when it matters.** An income-tax question about forms, sections, due dates, rates and similar, with no period
  and no Act named, gets two buttons: *FY 2025-26 or earlier* and *Tax year 2026-27 onwards*. A bare "2026-27" also gets
  them, because it could be an FY or an AY. Topics that differ by State (professional tax, minimum wages, shops and
  establishments, labour welfare fund) ask "Which State?".
- **Quoted fallback.** If the written answer fails the number check, the bot shows the source sentence that best answers
  the question, word for word and cited, instead of refusing. "Not in the sources" answers still refuse.
- **Several questions in one message** (`app/split.py`). "When are AOC-4 and MGT-7 due?", "TDS rate on rent and on
  professional fees?" or "When is GSTR-1 due? What about GSTR-3B?" are split, each part goes through the flow above
  (register parts stay instant), and the answers come back as one numbered reply with sources renumbered across parts.
  At most 3 parts. Comparisons ("difference between GSTR-2A and 2B"), halves that cannot stand alone ("... and what is
  its late fee?") and halves the same register row answers stay whole.
- **Stays on the law asked about.** A question that names one law (LLP, EPF, ESI, FEMA) is answered only from passages
  about that law when there are any, so an LLP question cannot borrow a number from the EPF Scheme.
- **Prompt injection.** Sources and questions are treated as data (rule 9 in the prompt). Even if the model obeys an
  injected instruction, the number check rejects any number that is not in a source. Only the period the user named
  (for example "2025-26") may be repeated without a source.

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

## Daily update, quarantine and expert review (Sprint 6)

    python -m app.web.daily            at most once a day: re-crawl the official sites, read the manual drop folder
    python -m app.web.daily --force    run again today
    python -m app.web.weekly           weekly freshness report -> data/updates/weekly-<date>.md

- **Quarantine.** New or changed pages found by the daily job are held in `data/site_index/quarantine/`. The bot does
  not use them until the expert approves them. (A first full crawl with `python -m app.web.crawl` still loads pages
  directly, because you start it yourself.)
- **Expert review page:** open `http://127.0.0.1:8000/#review` (or use the "Expert review" link on the chat page).
  - *Possible rule changes* come first: notifications, circulars, due-date or late-fee wording, and pages that name
    a form in the register. Each shows the lines that triggered it, the register rows it may affect, and the full text.
  - **Approve** makes the page live. Answers from it say "From an official government website page the expert
    approved on <date>" and are not queued for a second review.
  - **Reject** deletes the held copy. The same text is never queued again; a later change is.
  - *Routine page changes* (layout, news tickers) can be approved in one click.
  - The page also lists answers taken from live websites and answers users marked not helpful.
  - The register is never edited automatically: edit the register file, re-import it, then call `/reload`.
- **Manual drop** for sites that refuse automated access (mca.gov.in, pib.gov.in, gst.gov.in, incometaxindia.gov.in,
  labour.gov.in). The bot never works around that refusal. Save the document yourself into `data/manual/<site>/`
  (.pdf, .html, .txt). Optionally add `<file>.url` containing its official address. The next daily run queues it
  for review like a crawled page.
- **Weekly report:** the days the daily job ran, pages per site (live, out of date, waiting), what was found and
  decided this week, what is still waiting (oldest first), and user ratings. It is also on the review page.
- The daily job is **not scheduled**. `scripts/schedule_daily.ps1` registers it (07:00, plus 10 minutes after logon)
  when you decide to.

## Speed, privacy, backups and acceptance (Sprint 7)

**Speed (target: within 30 s).** Measured on this laptop, 11 Dec 2026, with the models loaded: 8-23 s per answer
(before: 20-70 s), and 0 s for a question asked again the same day.
- The server loads the indexes, reranker and both models in the background when it starts (about 6 s).
- Long passages (law sections up to 1,400 characters) are cut to the ~800 characters that match the question.
  Reading the prompt is the slowest step, at 30-60 tokens a second.
- The extra relevance check (bge-m3) stops at the first passage that passes it.
- A question asked again the same day reuses the checked answer. Saved answers are cleared by `/reload` and by
  every approve or reject on the review page.
- Every answer's time goes to `data/logs/questions-<date>.jsonl`; the weekly report shows the median and the share
  answered within 30 s.

**Privacy.** Logs and stored text mask GSTIN, PAN, TAN, CIN, Aadhaar, UAN, phone numbers, e-mail addresses, IFSC
codes and account numbers (`app/privacy.py`). The model also gets the masked question, because it never needs the
identifiers. Form names, sections, notification numbers, years and amounts are kept. Check text stored before this
sprint with `python scripts/mask_stored.py` (add `--apply` to mask it).

**Backups.**

```powershell
.\.venv\Scripts\python -m app.backup                          # backup now
.\.venv\Scripts\python -m app.backup list
.\.venv\Scripts\python -m app.backup restore <folder>          # shows what it would do
.\.venv\Scripts\python -m app.backup restore <folder> --yes    # current data is moved aside, not deleted
```

A backup holds every database table (JSON, plus a `pg_dump` file for PostgreSQL) and data/knowledge, register,
site_index, manual, updates and logs. The search indexes and models are rebuilt instead. Each daily update run
ends with a backup (`--no-backup` to skip). Nothing is scheduled until you register the task.

**Acceptance test for the expert (S7-3).**

```powershell
.\.venv\Scripts\python scripts\acceptance.py              # all 73 Q&A pairs, about 15-40 minutes
.\.venv\Scripts\python scripts\acceptance.py --ids 1,2,70 # try the workbook on a few
```

This writes `data/acceptance/acceptance-<date>.xlsx`:
- **Sign-off:** how to judge, the release gates, and yellow cells for name, role, date and decision.
- **Answers:** each question's expected answer next to the bot's answer, its sources and time, and a verdict
  dropdown for the expert.
- **Summary:** formulas for gate 1 (answer accuracy, at least 95%) and gate 2 (refusal accuracy, 100%), plus speed.

Accept v1.0 only when both gates say PASS.

## Fine-tuning the model on Google Colab (optional)

The bot runs Llama 3.2 3B because it answers in about 30 s on this PC. Qwen2.5 7B gave better answers in a test of
18 questions, but took about twice as long. We fine-tune Qwen2.5 7B to answer like a bigger teacher model
(Qwen2.5 14B), using passages from our own documents. Facts still come from the documents at answer time; training
only teaches the way to answer: pick the right source, cite it, copy numbers exactly, say NOT_FOUND when no source answers.

1. Build the upload bundle (740 passages: all knowledge chunks plus 700 law sections, each with up to 3 look-alike
   passages as distractors; about 10 minutes):
   `python scripts/make_train_bundle.py` -> `data/finetune/finetune_bundle.zip`
2. Open `notebooks/finetune_colab.ipynb` in Google Colab (File -> Upload notebook), pick a **T4 GPU** runtime,
   run the cells in order and upload the zip when asked. Work is saved to Drive folder `compliance-finetune`.
3. Download `compliance-qwen7b.Q4_K_M.gguf` from that folder into `data/finetune/`, then
   `python scripts/import_finetuned.py` -> Ollama model `compliance-qwen7b`.
4. Compare it before switching: run the acceptance questions with `LLM_MODEL=compliance-qwen7b`. Fine-tuning does not make 7B faster (about 65 s an answer on this PC)..

The 73 acceptance questions go into the bundle only so the notebook can drop look-alike training questions: they are
the test and are never trained on. The bundle holds our document passages; uploading it puts them in your Google Drive.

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
