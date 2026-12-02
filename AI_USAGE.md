# AI_USAGE

## Tools and what they did
- **Claude Code (Claude Opus).** Read the brief and drafted most of the code, tests and these documents,
  working in small commits that I reviewed. The commit history shows the iterations.
- **Ollama + llama3.2 (3B, local, free).** The LLM inside the app that words the action list. A local
  model meant no API key and no data leaving the machine.
- **AI was not used for any metric value or the score.** They are computed in `seo_audit/metrics.py`.

## Where the AI was wrong, and how it was caught
1. **Coding assistant, duplicate pages.** The first crawler treated `www.shop.example.com/pricing` and
   `shop.example.com/pricing` as two pages, although the design said they are one site. **Caught by** the
   full-audit test, which listed one page too many. Fixed with a `dedup_key` in the crawler.
2. **Coding assistant, a metric that penalised correct behaviour.** The first indexability metric failed
   plausible.io for noindexing `/login` and `/register`, which is exactly right for those pages.
   **Caught by** reading the first live report: a FAIL that a marketer would dismiss.
3. **The in-app LLM wrote wrong actions.** All examples are from real plausible.io runs.
   - **What it got wrong:**
     - it told the marketer to "remove noindex tags" inside a *title* action;
     - it suggested "remove trailing commas from JSON-LD" when no JSON-LD was invalid;
     - it wrote "shorten the **5** titles" when the crawler found **17** (it counted the 5 example URLs);
     - it wrote "**Add** meta description" for descriptions that were too *long*.
   - **Caught by** comparing each action with the crawler data next to it.
   - **The fix took four rounds.** My own validator also had a loophole: it whitelisted 1–5 "for
     priorities", so "5" passed. Checking numbers against *all* facts then let "5" through via another
     issue's "+5 more".
   - **The final design:** code builds the candidate actions, the LLM only picks, orders and words them by
     id, and each action shows the crawler evidence it is based on.
   - **Measured:** over 5 runs, the old prompt gave 1 usable list, 1 timeout and 3 wrong ones. With the new
     design, every run gives valid JSON, and the bad wording is dropped and replaced by a labelled
     rule-based item.
4. **Coding assistant, empty denominator.** When every page canonicalised elsewhere, indexability scored
   0% (0 of 0). **Caught by** a new test whose expected result came out wrong.

**Still not caught:** the LLM says "fix canonical tags on all pages" when one page is affected. The
evidence line under it shows the truth, but the wording check does not catch it.

## A part written or checked without AI
> **TODO (candidate):** replace this with your own account. A suggestion that fits the project: check
> `seo_audit/robots.py` by hand against Google's robots.txt rules (longest match wins, `Allow` wins ties,
> `*` and `$`). It decides the AI-crawler metric, and the AI's first instinct, `urllib.robotparser`,
> applies *first* match. Then explain in your own words why.

## With one more day
- Run the action step with Groq `llama-3.3-70b` and compare it with llama3.2 on the same saved audit (`--actions-from`).
- Estimate title width in pixels, with a "warning" band instead of a hard 60-character cut-off.
- Run audits as background jobs (POST returns an id, then poll), and stream progress to the web page.
- Read `sitemap.xml` to find pages the link graph misses, and report sitemap URLs that return errors.
