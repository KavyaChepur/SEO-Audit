# AI_USAGE

## Tools and what they did
- **Claude Code (Claude Opus).** Read the brief and drafted most of the code, tests and these documents,
  working in small commits that I reviewed. The commit history shows the iterations.
- **LLMs inside the app (free tiers).** They word the action list.
  - Groq `openai/gpt-oss-120b` was used for RESULTS.md.
  - Local Ollama `llama3.2` (3B) was used during development.
  - The Gemini connection was tested.
- **AI was not used for any metric value or the score.** They are computed in `seo_audit/metrics.py`.

## Where the AI was wrong, and how it was caught
1. **Coding assistant, duplicate pages (three times).**
   - First, www/apex variants were crawled as two pages. **Caught by** a test.
   - Then, on notebook.google.com, `/download` *redirected* to `/?utm_source=...`, so the home page was
     audited twice. That produced a false "shared title" note and doubled the title issue. **Caught by**
     the output: "2 pages" for a one-page site.
   - Fixed by de-duplicating on a key that ignores www and tracking parameters, checked just before a
     page is parsed.
2. **Coding assistant, wrong facts and judgments.**
   - The default Groq model name was out of date (`model_not_found`). **Caught by** a one-line test
     call; replaced with a model from Groq's live model list.
   - The first indexability metric failed plausible.io for noindexing `/login`, which is correct.
     **Caught by** reading the first live report.
   - A 0-of-0 denominator scored 0%. **Caught by** a test.
   - The crawler followed `mail.google.com` to the `accounts.google.com` sign-in page and audited *that*
     (72/100, "add JSON-LD to the sign-in page"). **Caught by** noticing the audited URL was not the one
     entered. It now stops with `redirected_off_site`.
3. **The in-app LLM wrote wrong actions.** All examples are from real runs.
   - **llama3.2:**
     - "remove noindex tags" inside a *title* action;
     - "remove trailing commas from JSON-LD" when none was invalid;
     - "shorten the **5** titles" when the crawler found **17**;
     - "**add** meta description" for descriptions that were too *long*.
   - **gpt-oss-120b:** advised pointing a tracking URL's canonical (and `/docs` → `/docs/`) "to itself",
     which is wrong SEO. Part of the cause was *my* knowledge-base paragraph; the other part was that the
     note did not show the canonical target.
   - **Caught by** comparing each action with the crawler evidence printed next to it.
   - **Fixes:**
     - code builds the candidate actions, and the LLM only picks, orders and words them by id;
     - numbers must come from the action's own issue;
     - title/meta wording must name the right element;
     - the guidance was corrected;
     - the code now recognises canonical URL variants (trailing slash, case, tracking parameters).
   - **My own checks were wrong too.**
     - A 1–5 "priority" whitelist let "5 titles" through.
     - Banning "add" also rejected "Add a longer title" for a too-*short* title.
     - On website.com, the number check rejected "aim for 30–60 characters" (the brief's own rule).
       Retrieval also fetched JSON-LD guidance for a title problem, because URL words like "website"
       steered the search.
   - **Crawler, website.com:** every link carried `?source=SC&country=IN`, so only parameter copies were
     audited ("0 of 0 pages indexable", "make canonicals self-referencing"). Fixed by learning which
     parameters the site's canonicals ignore. This also revealed a real finding: each canonical URL
     302-redirects back to a parameter URL.
     - Each was found on a live run and now has a regression test.

**Still not caught:** wording that overstates scope (e.g. "all pages" when one is affected). The evidence
line under each action shows the truth.

## A part written or checked without AI
I tested the app myself on real websites instead of relying only on the automated tests, because I wanted
to see if it works on a real site.

On website.com the report said "0 of 0 pages indexable", which made no sense because the site has many
pages. The cause was that every link had extra tracking parameters added to the URL, so the crawler was only auditing
copies of pages with those parameters. The LLM also suggested pointing each canonical tag to itself, which
would have been wrong.

I used Claude Code to fix it: the crawler now learns which parameters the site's canonical tags drop and
ignores them. I ran the audit again and checked that the real pages were audited. It also showed a real
problem on the site: its canonical URLs redirect back to the URLs with parameters.

## With one more day
- Compare Groq, Gemini and llama3.2 systematically on the same saved audits (`--actions-from`), counting dropped actions.
- Estimate title width in pixels, with a "warning" band instead of a hard 60-character cut-off.
- Run audits as background jobs (POST returns an id, then poll), and stream progress to the web page.
- Read `sitemap.xml` to find pages the link graph misses, and report sitemap URLs that return errors.
