# Workflow: how one audit runs

This document follows a single audit from the moment a marketer types a URL to the moment the report
appears, naming the file and function responsible for every step. Read it with the code open.

## 1. The big picture

```mermaid
flowchart LR
    U[Marketer] -->|URL + max pages| UI[Web page<br/>static/index.html]
    U -->|or| CLI[CLI<br/>cli.py]
    UI -->|POST /api/audit| API[FastAPI<br/>api.py]
    API --> RUN[run_audit<br/>audit.py]
    CLI --> RUN
    RUN --> V[1 Validate URL<br/>url_utils.py]
    V --> C[2 Crawl site<br/>crawler.py + robots.py + page_parser.py]
    C --> L[3 Check links<br/>link_checker.py]
    L --> M[4 Five metrics + score<br/>metrics.py]
    M --> A[5 Action list<br/>llm.py + rag.py]
    A --> J[Audit JSON]
    J --> UI
    J --> CLI
```

Steps 1–4 are **deterministic**: the same site gives the same numbers. Only step 5 uses an LLM, and
it only chooses, orders and words actions. It never produces a metric value or the score.

| Step | Module | Main function | Output |
|---|---|---|---|
| 0. Entry | [api.py](seo_audit/api.py), [cli.py](seo_audit/cli.py) | `audit()`, `main()` | calls `run_audit` |
| Orchestration | [audit.py](seo_audit/audit.py) | `run_audit()` | the final audit dict |
| 1. Validate | [url_utils.py](seo_audit/url_utils.py) | `validate_input_url()`, `assert_public_host()` | a clean start URL, or an error |
| 2. Crawl | [crawler.py](seo_audit/crawler.py) | `crawl()` | `CrawlResult` (pages, fetches, robots, learned params) |
| 2a. Robots rules | [robots.py](seo_audit/robots.py) | `RobotsTxt.can_fetch()` | allowed / blocked per bot and URL |
| 2b. Parse a page | [page_parser.py](seo_audit/page_parser.py) | `parse_page()` | `PageData` (title, meta, links, canonical, JSON-LD…) |
| 3. Links | [link_checker.py](seo_audit/link_checker.py) | `check_links()` | `LinkReport` (broken, unverified, counts) |
| 4. Metrics | [metrics.py](seo_audit/metrics.py) | `compute_all()`, `overall_score()` | 5 metric dicts + overall score |
| 5. Actions | [llm.py](seo_audit/llm.py), [rag.py](seo_audit/rag.py) | `generate_actions()` | ≤ 5 prioritised actions |
| Output | [report.py](seo_audit/report.py), [index.html](seo_audit/static/index.html) | `to_markdown()`, `render()` | Markdown report / web page |

All tunable numbers (page limits, timeouts, pass-rule bounds, score weights) live in
[config.py](seo_audit/config.py).

## 2. One request, step by step

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as api.py
    participant R as audit.run_audit
    participant S as Target website
    participant G as LLM (Groq/Gemini/Ollama)
    B->>A: POST /api/audit {"url": "plausible.io", "max_pages": 25}
    A->>A: pydantic checks the body (422 if bad)
    A->>R: run_audit(url, max_pages)
    R->>R: validate + normalise URL, refuse private IPs
    R->>S: GET start page, GET /robots.txt
    loop breadth-first, up to max_pages
        R->>S: GET next internal page
        R->>R: parse page, queue new internal links
    end
    R->>S: HEAD (then GET on error) every internal link not yet fetched
    R->>R: compute 5 metrics + weighted score
    R->>G: candidates + retrieved guidance (one call)
    G-->>R: JSON {actions: [{id, title, why, how, ...}]}
    R->>R: validate actions, top up / fall back to rule-based
    R-->>A: audit dict
    A-->>B: 200 JSON (or 400/422/502 error envelope)
    B->>B: render() draws score ring, tiles, actions, tables
```

### Step 0: Entry points
- **Web:** [index.html](seo_audit/static/index.html) sends `fetch('/api/audit', …)` and passes the JSON to `render()`.
- **API:** `audit()` in [api.py](seo_audit/api.py). The `AuditRequest` model rejects bad bodies:
  - `url` is missing;
  - `max_pages` is outside 1–100.

  The endpoint is a plain `def`, so FastAPI runs the long crawl in a worker thread.
- **CLI:** `main()` in [cli.py](seo_audit/cli.py).
  - `--out` saves JSON and Markdown.
  - `--actions-from` re-runs only step 5 on a saved audit.

### Step 1: Validate the URL ([url_utils.py](seo_audit/url_utils.py))
1. `validate_input_url()` trims the input and adds `https://` when no scheme is given.
2. It rejects:
   - empty input;
   - non-http(s) schemes;
   - `user:pass@` credentials;
   - bad ports;
   - single-word hosts.
3. `normalize_url()` produces one canonical form:
   - lower-case scheme and host;
   - no `#fragment`;
   - no default port;
   - path at least `/`.
4. `assert_public_host()` resolves DNS and refuses localhost and private, link-local or reserved IPs.
   This stops the server being used to probe its own network (SSRF). The same check runs again on
   every connection the crawler and link checker open (`PublicOnlyBackend` in
   [crawler.py](seo_audit/crawler.py)), so redirects and `www.` hosts cannot reach a private address either.

### Step 2: Crawl ([crawler.py](seo_audit/crawler.py) `crawl()`)
1. **Start page:** `fetch()` follows up to 5 redirects. The crawl stops with an error if the start page:
   - is unreachable (`site_unreachable`);
   - returns 4xx/5xx (`start_page_error`);
   - is not HTML (`not_html`);
   - redirects to **another site**, e.g. a login page (`redirected_off_site`).
2. **robots.txt:** `load_robots()` → `RobotsTxt` ([robots.py](seo_audit/robots.py)).
   - It uses Google's rules: the longest matching rule wins, `Allow` wins a tie, and `*` and `$` are wildcards.
   - A 404 means "allow all".
   - If the home page is disallowed for our bot, the crawl stops with `blocked_by_robots`.
3. **Breadth-first loop:** a queue of internal URLs, processed until `max_pages` fetches.
   - **Internal** means the same host, with `www.` ignored.
   - Asset URLs (`.pdf`, `.png`…) are never crawled; they are only link-checked.
   - URLs disallowed by robots.txt are skipped and counted.
   - A polite delay (`CRAWL_DELAY_SECONDS`) separates fetches.
4. **One page, one audit.** `dedup_key()` decides when two URLs are the same page. It ignores:
   - `www.`;
   - standard tracking parameters (`utm_*`, `gclid`…);
   - parameters the site's own canonical tags say don't matter. `params_dropped_by_canonical()` learns
     them as the crawl goes: website.com adds `?source=SC&country=IN` to every link.

   The check runs just before parsing, so duplicates reached via redirects are caught too, and the pages
   are de-duplicated once more at the end.
5. **Parse:** `parse_page()` in [page_parser.py](seo_audit/page_parser.py) extracts:
   - the first document `<title>` (an `<svg><title>` is ignored);
   - `<meta name=description>`;
   - robots meta and the `X-Robots-Tag` header;
   - the canonical URL;
   - every `<a href>` (made absolute, mailto/tel skipped);
   - JSON-LD blocks with their `@type`s;
   - the H1 count.

### Step 3: Check internal links ([link_checker.py](seo_audit/link_checker.py) `check_links()`)
1. Every internal link on the audited pages is collected with the pages it was found on. Variants of the
   same URL are grouped.
2. Links already fetched by the crawler reuse that status. The rest get `HEAD`, confirmed with `GET`
   whenever `HEAD` reports an error, because many servers reject `HEAD`. This runs on 8 threads, up to 300 links.
3. Each link is classified:
   - **Broken:** final status 4xx/5xx.
   - **Unverified:** 429 "rate-limited" or a timeout. These aren't proof the page is missing.
   - **Not checked:** over the limit. This is reported in the audit's limitations.

### Step 4: Metrics and score ([metrics.py](seo_audit/metrics.py))
Every metric returns the same shape:

```
id, name, mandatory, why_it_matters, how_measured, pass_rule,
passed, score (0-100), summary, issues[] (problems), notes[] (informational), details{}
```

| Metric | Pages considered | Score | Pass rule |
|---|---|---|---|
| `title_meta` | not noindex | % of title + meta checks OK | every title 30–60 and meta 70–160 chars |
| `broken_links` | all internal links | 100 − 10 per broken link | zero 4xx/5xx |
| `indexability` | all, excluding account pages noindexed on purpose and pages canonicalised elsewhere | % indexable (0 if home page is not) | home indexable and ≥ 90% |
| `ai_crawler_access` | robots.txt × crawled pages | mean % of pages each AI search bot may fetch | all bots allowed on home, ≥ 90% |
| `structured_data` | not noindex | % pages with valid JSON-LD | home has Organization/WebSite/Product, ≥ 80% |

`overall_score()` is a weighted average: `sum(score × weight) / sum(weights)`. The weights are titles 25,
broken links 20, indexability 25, AI access 15, structured data 15. The grade is A ≥ 90, B ≥ 75,
C ≥ 60, D ≥ 40, F below.

**Issues vs notes:**
- An *issue* breaks the pass rule: "17 title(s) longer than 60 chars".
- A *note* is worth a look but is never a failure. Examples: shared titles, a canonical pointing to
  another page, a canonical URL that redirects, links that could not be verified.

### Step 5: Action list ([llm.py](seo_audit/llm.py) `generate_actions()`)

```mermaid
flowchart TD
    F[build_facts: metric results only] --> C[build_candidates: one candidate per issue/note<br/>A1, A2… failed metrics first]
    F --> R[rag.py: TF-IDF retrieval per failing metric<br/>from knowledge/seo_guidelines.md]
    C --> P[Prompt = context + candidates + guidance]
    R --> P
    P --> Q{LLM configured?}
    Q -- no --> RB[rule_based_actions]
    Q -- yes --> LLM[One call: Groq / Gemini / Ollama, JSON mode]
    LLM --> VAL[validate_actions]
    VAL -->|nothing usable / error| RB
    VAL -->|valid actions| TOP[Top up: every uncovered failed issue<br/>gets a rule-based 'Fix:' item]
    TOP --> OUT[≤ 5 actions, failures before reviews]
    RB --> OUT
```

1. **Facts:** `build_facts()` passes only computed results to the LLM: scores, summaries, issues and notes.
2. **Candidates:** `build_candidates()` turns each issue or note into a candidate with an id (`A1`…).
   The counts and URLs are written by code, so the LLM cannot miscount.
3. **Retrieval (RAG):** `KnowledgeBase.retrieve()` in [rag.py](seo_audit/rag.py) picks the 2 most
   relevant guidance paragraphs per failing metric from
   [seo_guidelines.md](seo_audit/knowledge/seo_guidelines.md). It scores by TF-IDF cosine similarity,
   with URLs removed from the query.
4. **LLM:** `llm_from_env()` picks the provider from `.env`:
   - Groq, then Gemini, then a running Ollama;
   - or none, which means the rule-based list.

   The LLM is called once and answers JSON: `{"actions":[{"id","title","why","how","owner","effort"}]}`.
5. **Validation:** `validate_actions()` drops an action when:
   - its id is unknown or repeated;
   - it contains a number that is not in that candidate's issue, the guidance, or the brief's 30/60/70/160 rules;
   - it uses another metric's vocabulary (e.g. "noindex" in a title action);
   - it names the wrong element (a title candidate worded as "meta description");
   - it says "add" for something that is too long.

   Every dropped action is listed in `actions.warnings`.
6. **Safety net:** any failed issue the LLM did not cover gets a rule-based "Fix:" item. If the LLM
   fails completely, the whole list is rule-based. `actions.source` says which happened.

## 3. What comes back

```json
{
  "audit_id": "…", "site": "https://plausible.io/", "audited_at": "…", "duration_seconds": 16.0,
  "crawl":   { "pages_crawled": 24, "truncated": true, "robots_txt": "ok", "ignored_url_parameters": [], "pages": ["…"] },
  "overall": { "score": 84, "grade": "B", "metrics_passed": 4, "breakdown": [ … ], "formula": "…" },
  "metrics": [ { "id": "title_meta", "passed": false, "score": 36, "issues": [ … ], "notes": [], "details": { … } }, … ],
  "actions": { "source": "llm (groq:openai/gpt-oss-120b)", "grounded_on": [ … ], "warnings": [],
               "items": [ { "priority": 1, "metric": "title_meta", "title": "…", "why": "…", "how": "…",
                            "owner": "content", "effort": "medium", "fixes_issue": "17 title(s) longer than 60 chars: …",
                            "source": "llm", "metric_failed": true } ] },
  "limitations": [ "JavaScript is not executed…", … ]
}
```

## 4. Error paths

| Where | Situation | API response |
|---|---|---|
| api.py | body invalid (no url, `max_pages` 0 or 5000) | 422 `invalid_request` + field details |
| url_utils | empty, `ftp://`, credentials, `http://intranet`, unknown domain | 422 `empty_url` / `unsupported_scheme` / `credentials_in_url` / `invalid_host` / `host_not_found` |
| url_utils | localhost, 127.0.0.1, 10.x, 169.254.x | 400 `blocked_host` |
| crawler | timeout / connection refused / redirect loop | 502 `site_unreachable` |
| crawler | start page 4xx/5xx, not HTML, robots forbids, redirects to another site | 502 `start_page_error` / `not_html` / `blocked_by_robots` / `redirected_off_site` |
| llm | provider down, quota, bad JSON | **not an error**: rule-based list + a warning |

## 5. Where each stage is tested

All tests run offline: [conftest.py](tests/conftest.py) serves a fake website through `httpx.MockTransport`.

| Stage | Test file |
|---|---|
| URL validation, SSRF guard, robots.txt rules | [test_url_and_robots.py](tests/test_url_and_robots.py) |
| Crawling, redirects, de-duplication, link checking | [test_crawl_and_links.py](tests/test_crawl_and_links.py) |
| Parsing and the five metrics | [test_parser_and_metrics.py](tests/test_parser_and_metrics.py) |
| Candidates, validator, fallback, retrieval | [test_llm_and_rag.py](tests/test_llm_and_rag.py) |
| HTTP API and error envelope | [test_api.py](tests/test_api.py) |
| SSRF on every connection, download size and time limits | [test_network_safety.py](tests/test_network_safety.py) |

## 6. Common changes and where to make them

| Change | Edit |
|---|---|
| Pass-rule bounds (30–60, 70–160), page limits, weights | [config.py](seo_audit/config.py) |
| Add a sixth metric | a function in [metrics.py](seo_audit/metrics.py) returning the common shape, add it to `compute_all()` and `SCORE_WEIGHTS`, fallback text in `_FALLBACK` ([llm.py](seo_audit/llm.py)) |
| Add an AI crawler | `AI_SEARCH_BOTS` or `AI_TRAINING_BOTS` in [metrics.py](seo_audit/metrics.py) |
| Better advice in the action list | a `## ` paragraph in [seo_guidelines.md](seo_audit/knowledge/seo_guidelines.md) |
| Switch LLM | `LLM_PROVIDER` and model names in `.env` |
| Re-word actions without re-crawling | `python -m seo_audit.cli --actions-from results/plausible.json` |
