# DECISIONS

## Ambiguities in the brief and how I resolved them

| Unclear | My resolution |
|---|---|
| "Top 5 SEO metrics": the site's best five, or five metrics to report? | Five metrics to report: the 2 mandatory ones plus 3 I chose. |
| "Crawls the site": how much of it? | Breadth-first from the home page, same site only, default 25 pages (max 100). Closest-to-home pages matter most to marketers. The report says when the limit was hit. |
| What is "internal"? | `www.x.com` and `x.com` count as one site; `docs.x.com` is another site. Mailto/tel/JS links are ignored. |
| "Characters" in 30–60 / 70–160 | Unicode characters after HTML entities are decoded and whitespace collapsed; bounds are inclusive. The brief's character rule is used even though Google truncates by pixel width. |
| When are two URLs the same page? | When they differ only by www, a fragment, tracking parameters (`utm_*`, `gclid`…), or parameters the site's own canonical tags drop (website.com adds `?source=SC&country=IN` to every link; its canonicals say these don't change the page, so they are learned and ignored). Such a page is audited once, however it was reached (link or redirect). A canonical that differs only by trailing slash or letter case is correct and is not reported. |
| "Present" | An empty `<title>` or `content=""` counts as missing. An `<svg><title>` is not a page title. With duplicate tags, the first is used and the duplicate is flagged. |
| "Each page" | Only pages that can appear in search. Noindexed pages (login, signup) are not judged on titles or JSON-LD, because they never show in results. |
| Broken = 4xx/5xx; what about 429 or timeouts? | 429 means "you are rate-limited", not "page missing", so it is reported as *unverified*, as are timeouts. Redirects are followed; the final status counts. |
| HEAD or GET? | HEAD first (cheap); any error is confirmed with GET, because many servers reject HEAD. |
| No formula for the "overall SEO score" | Weighted average of the 5 metric scores. Weights: indexability 25, titles 25, broken links 20, AI access 15, structured data 15. Anything that hides pages, or is the first thing a searcher sees, weighs most. |
| "Prioritised action list … this week" | At most 5 items, failures before informational notes, each with owner and effort. |
| "Metric values must never come from the LLM" | Code builds one candidate action per crawler issue (counts and pages included). The LLM only selects, orders and words candidates by id. Its text is checked for numbers that are not in that issue. |
| Should the crawler obey robots.txt? | Yes, for our own user agent. Robots.txt is also how the AI-access metric is measured, so I wrote a Google-style evaluator (longest match, `*`, `$`); Python's `robotparser` uses first-match. |

## Assumptions
- **The site is server-rendered.** JavaScript is not executed. This is why plausible.io was chosen (RESULTS.md).
- **Account pages are noindexed on purpose.** Noindex on login/register/cart/account is intended. Noindex on any other page is a problem.
- **A canonical pointing elsewhere is deliberate.** It is shown as a note to review, not a failure.
- **Only AI search crawlers are scored.** OAI-SearchBot, ChatGPT-User, PerplexityBot, Claude-SearchBot,
  Googlebot (AI Overviews) and Bingbot (Copilot) are scored. *Training* crawlers (GPTBot, ClaudeBot,
  Google-Extended, CCBot) are shown but not scored: blocking training is a legitimate business choice that
  does not remove the site from AI answers.
- **JSON-LD only.** Microdata/RDFa are not counted; JSON-LD is the format Google recommends.
- **No `llms.txt` metric.** No major AI engine has confirmed using it, so scoring it would reward guesswork.
- **Safety: no private networks.** The server refuses URLs that resolve to localhost or private IPs, so
  it cannot be used to probe the network it runs on. Every connection is checked, not just the first,
  so redirects and `www.` hosts are covered. Each page download is capped at 20 s and 3 MB.
- **No database.** Each audit is returned as JSON and the CLI saves it to a file; history was not asked for.

## Three choices I would most want to revisit
1. **The 60-character title rule.** It flags 17 of 21 plausible.io titles, mostly because of a brand
   suffix. A pixel-width estimate would match what searchers actually see, and could become a "warning" band.
2. **The LLM's role.** A 3B local model needed four rounds of validation (wrong counts, wrong metric,
   "add" vs "shorten"). With a stronger model (Groq gpt-oss-120b) I would compare the outputs. The checks would
   still stay: they are the guarantee, not the model.
3. **Robots.txt as the only signal for AI access.** Many CDNs block AI bots at the firewall even when
   robots.txt allows them. Detecting this honestly would need requests from the bots' real IP ranges, so
   for now it is listed as a limitation.
