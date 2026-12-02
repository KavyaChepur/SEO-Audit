# AI Marketing Intelligence Assistant: SEO audit

Enter a product website URL. The app crawls the site and reports **five SEO metrics** and an **overall
score**, plus a **prioritised action list for this week**. An LLM words the action list, grounded on a
small knowledge base (RAG). Every metric value and the score come from the crawler, never from the LLM.

| # | Metric | Type | Pass rule |
|---|---|---|---|
| 1 | Title and meta description | mandatory | title 30–60 chars, meta description 70–160 chars, on every page |
| 2 | Broken internal links | mandatory | zero internal links answering 4xx/5xx (listed with the page they were found on) |
| 3 | Indexability | choice | home page indexable and ≥ 90% of audited pages indexable |
| 4 | AI search crawler access | choice (AI search) | every AI search crawler (OAI-SearchBot, PerplexityBot, …) may fetch the home page; ≥ 90% of pages allowed on average |
| 5 | Structured data (JSON-LD) | choice (AI search) | home page declares Organization/WebSite/Product; ≥ 80% of pages carry valid JSON-LD |

Each metric's *why it matters / how measured / good vs bad* is in the API response and the report, and is
defined in [seo_audit/metrics.py](seo_audit/metrics.py). The audit of the chosen site is in [RESULTS.md](RESULTS.md).

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional: choose an LLM (see below)
```

**LLM (optional; all options are free):**
- `GROQ_API_KEY` (Groq free tier, `openai/gpt-oss-120b`): recommended.
- `GEMINI_API_KEY` (Gemini free tier).
- Ollama running locally (`ollama pull llama3.2`).

With `LLM_PROVIDER=auto` the first one available is used. With none, the app still works and returns a
deterministic rule-based action list; the response says which kind you got (`actions.source`).

## Run

```bash
# Web page + API, opens Chrome automatically (Linux/macOS)
./run.sh                                    # or: uvicorn seo_audit.api:app --reload, then open http://127.0.0.1:8000

# API directly
curl -X POST http://127.0.0.1:8000/api/audit -H 'content-type: application/json' \
     -d '{"url": "https://plausible.io", "max_pages": 25}'

# CLI (writes reports/plausible.json and .md)
python -m seo_audit.cli https://plausible.io --max-pages 25 --out reports/plausible
# Re-run only the LLM action step on a saved audit (no re-crawl)
python -m seo_audit.cli --actions-from reports/plausible.json
```

**API errors** all use `{"error": {"code", "message"}}`:

| Status | Codes | Meaning |
|---|---|---|
| 422 | `invalid_request`, `empty_url`, `unsupported_scheme`, `credentials_in_url`, `invalid_host`, `host_not_found` | The request body or URL is unusable |
| 400 | `blocked_host` | The URL is localhost or a private network address (SSRF protection) |
| 502 | `site_unreachable`, `start_page_error`, `not_html`, `blocked_by_robots`, `redirected_off_site` | The site could not be audited |

## Tests

```bash
LLM_PROVIDER=none python -m pytest -q
```

76 tests, with no network needed: a fake website is served through `httpx.MockTransport`. They cover:
- **Valid inputs:** a full audit, URL normalisation, the API returning JSON.
- **Invalid inputs:** bad schemes, credentials, localhost/private IPs, bad request bodies, unreachable sites.
- **Edge cases:**
  - an `<svg><title>` mistaken for the page title;
  - inclusive 30/60 and 70/160 bounds;
  - duplicate pages (www/apex, tracking parameters, redirects to a tracked URL);
  - a canonical that only adds a trailing slash;
  - HEAD answering 405 while GET works;
  - 429 counted as unverified, not broken;
  - redirect loops;
  - robots.txt longest-match and wildcards;
  - noindexed account pages;
  - a host that resolves to a private IP after the start URL passed the check, a page that trickles
    bytes, and an oversized page;
  - LLM output that invents numbers, mislabels actions, or is not JSON.

## Architecture

```
URL ─► url_utils (validate, normalise, SSRF guard)
     ─► crawler   (BFS, same site, robots.txt via robots.py, max_pages, no JS)
           └─ page_parser (title, meta, robots meta, canonical, links, JSON-LD)
     ─► link_checker (every internal link: HEAD, GET to confirm errors; threaded)
     ─► metrics   (5 metrics + weighted overall score)          ← all numbers come from here
     ─► llm       (code builds one candidate action per issue;
                   rag.py retrieves guidance per failing metric from knowledge/seo_guidelines.md;
                   the LLM selects/orders/words candidates by id; a validator checks the output;
                   rule-based fallback)
     ─► api.py (FastAPI + static/index.html) · cli.py · report.py (Markdown)
```

**Design choices:**
- **A plain pipeline, not an agent.** Numbers must be reproducible, so only the final wording step is
  non-deterministic.
- **RAG is a TF-IDF search over ~12 curated paragraphs.** It is deterministic, needs no API key, and can be tested.
- **No database.** Each audit is returned as JSON, and the CLI saves it to a file.

A step-by-step walk-through of one audit (with diagrams) is in [WORKFLOW.md](WORKFLOW.md). Reasons and trade-offs are in [DECISIONS.md](DECISIONS.md); how AI was used is in [AI_USAGE.md](AI_USAGE.md).

## What works / what does not

- **Works:**
  - the crawl, all five metrics, the score, the API, the web page and the CLI;
  - all 67 tests.
- **LLM providers tested live:** Groq (`openai/gpt-oss-120b`, used for RESULTS.md), Gemini
  (`gemini-2.5-flash`, connection test) and Ollama (`llama3.2`).
- **Limitations:**
  - JavaScript-rendered content is not seen.
  - AI-crawler access is read from robots.txt only; a CDN/firewall that blocks bots is not detected.
  - An audit is synchronous and takes ~1 minute for 25 pages.
