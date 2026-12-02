# RESULTS

## The website: https://plausible.io

**Why this site.**
- **It is a MarTech product.** Plausible is privacy-friendly web analytics. Its buyers are the same marketing
  people this tool is for, so its SEO matters to its business.
- **The crawler can read it.** The marketing pages are server-rendered HTML. The crawler does not run
  JavaScript, so a client-rendered single-page app would have been audited as nearly empty pages. I
  checked this on the first run: titles, links and JSON-LD were all present in the raw HTML.
- **It is a fair test.** It has a real robots.txt and sitemap, account pages that are noindexed, and many
  landing pages (`/for-saas`, `/vs-matomo`...). That gives the metrics real edge cases instead of a toy site.
- **It is a good size.** It is big enough that the 25-page limit matters (239 more URLs were queued), and
  small enough to audit politely.

## Summary (run of 2026-12-02, 25-page limit, local llama3.2 for the action list)

| | |
|---|---|
| Overall SEO score | **84/100 (B)**, 4 of 5 metrics pass |
| Pages audited | 24 HTML pages (21 indexable, 3 account pages noindexed on purpose) |
| Internal links checked | 264, **0 broken** |

**What the numbers mean for a marketer**
1. **Titles are the one real problem: 17 of 21 are over 60 characters.** 16 of those 17 end in
   " | Plausible Analytics" (21 chars). Dropping or shortening that suffix alone brings 11 of them into the
   30–60 range. This is a template-level fix, not 17 rewrites.
2. **Meta descriptions: 10 are over 160 characters.** 6 of these are only 1–15 characters over, so a light edit fixes them.
3. **Everything else is in good shape.** Nothing is wrongly noindexed. All AI search crawlers (and the
   training crawlers) are allowed. Every indexable page has valid JSON-LD (Organization + WebSite on the home page).
4. **A note to check (not a failure):** `/docs` declares `/docs/` as its canonical. That is probably a
   trailing-slash inconsistency worth confirming.

**Caveat on the title rule.** The brief's 30–60 characters is a proxy; Google truncates by pixel width (~600px).
A 62-character title such as `/open-source-website-analytics` probably displays in full. I kept the
brief's rule as the pass rule (see DECISIONS.md).

**The action list.** The local 3B model (llama3.2) wrote 2 of the 3 items. Its third suggestion ("Add meta
description to top-traffic pages", for descriptions that are too *long*) was rejected by the validator,
and a rule-based item took its place. Item 3 says "all pages" when only `/docs` is affected; this is a
known limitation of the wording check (see AI_USAGE.md). Raw JSON: [results/plausible.json](results/plausible.json).

---

### App output: SEO audit of https://plausible.io/

Audited 2026-12-02T08:34:21+00:00 · 24 pages crawled (limit 25, more pages exist) · robots.txt: ok · took 49.9 s

### Overall SEO score: 84/100 (grade B)

4 of 5 metrics pass. Formula: sum(metric_score * weight) / sum(weights); weights: title_meta=25, broken_links=20, indexability=25, ai_crawler_access=15, structured_data=15.

| Metric | Result | Score | Weight | Summary |
|---|---|---|---|---|
| Title and meta description (mandatory) | FAIL | 36 | 25 | 3 of 21 pages pass both checks; titles OK on 4, meta descriptions OK on 11. 3 noindex page(s) not audited. |
| Broken internal links (mandatory) | PASS | 100 | 20 | 0 broken of 264 internal links checked |
| Indexability | PASS | 100 | 25 | 20 of 20 pages indexable; 1 canonicalised to another URL; 3 account page(s) noindexed on purpose |
| AI search crawler access | PASS | 100 | 15 | 6 of 6 AI search crawlers fully allowed |
| Structured data (JSON-LD) | PASS | 100 | 15 | 21 of 21 pages have valid JSON-LD; home page types: Organization, WebSite |

### Action list for this week (source: llm (ollama:llama3.2) + rule_based)

1. **Trim title length on all pages** [title_meta, owner: marketing, effort: low]  
   Avoid truncated titles in search results and waste space Edit title tags to be 60 characters or less, with brand at the end  
   *Crawler evidence:* 17 title(s) longer than 60 chars: https://plausible.io/ (75 chars), https://plausible.io/simple-web-analytics (79 chars), https://plausible.io/lightweight-web-analytics (79 chars), https://plausible.io/privacy-focused-web-analytics (100 chars), https://plausible.io/open-source-website-analytics (62 chars) (+12 more) *(written by: llm)*
2. **Fix: 10 meta description(s) longer than 160 chars** [title_meta, owner: content, effort: medium]  
   Titles and descriptions are the ad copy of the search result and drive click-through. Write a unique 30-60 character title and 70-160 character description for each page listed.  
   *Crawler evidence:* 10 meta description(s) longer than 160 chars: https://plausible.io/simple-web-analytics (169 chars), https://plausible.io/lightweight-web-analytics (162 chars), https://plausible.io/privacy-focused-web-analytics (165 chars), https://plausible.io/open-source-website-analytics (173 chars), https://plausible.io/for-ecommerce (201 chars) (+5 more) *(written by: rule_based)*
3. **Fix canonical tags on all pages** [indexability, owner: engineering, effort: medium]  
   Avoid dropping unique pages in favour of others and ensure correct ranking Edit rel canonical link to point to the same URL as the page itself  
   *Crawler evidence:* 1 page(s) declare a canonical URL other than themselves (check intended): https://plausible.io/docs *(written by: llm)*

Guidance retrieved for the LLM: Writing a meta description, Missing meta description, Canonical tags, Writing a good title tag.
- note: Dropped action 'Add meta description to top-traffic pages': does not match the issue '10 meta description(s) longer than 160 chars: http'

### Title and meta description: FAIL (36/100)

- **Why it matters:** The title and meta description are what a searcher sees in the result before clicking. Missing or truncated ones lower click-through rate even when the page ranks.
- **How measured:** For every crawled HTML page that is not noindex: first <title> in the document (SVG titles ignored) and <meta name="description">, whitespace collapsed, length in characters.
- **Pass rule:** Title 30-60 chars and meta description 70-160 chars on every page (bounds inclusive).
- **Result:** 3 of 21 pages pass both checks; titles OK on 4, meta descriptions OK on 11. 3 noindex page(s) not audited.
- **Issues:**
  - 17 title(s) longer than 60 chars: https://plausible.io/ (75 chars), https://plausible.io/simple-web-analytics (79 chars), https://plausible.io/lightweight-web-analytics (79 chars), https://plausible.io/privacy-focused-web-analytics (100 chars), https://plausible.io/open-source-website-analytics (62 chars) (+12 more)
  - 10 meta description(s) longer than 160 chars: https://plausible.io/simple-web-analytics (169 chars), https://plausible.io/lightweight-web-analytics (162 chars), https://plausible.io/privacy-focused-web-analytics (165 chars), https://plausible.io/open-source-website-analytics (173 chars), https://plausible.io/for-ecommerce (201 chars) (+5 more)

| Page | Title (len) | Meta description (len) |
|---|---|---|
| https://plausible.io/ | ❌ 75: Plausible Analytics \| Simple, privacy-friendly Google Analytics alternative | ✅ 151: Plausible is a lightweight and open-source Google Analytics alternative. Your website data is 100% yours and the privacy of your visitors is respected. |
| https://plausible.io/simple-web-analytics | ❌ 79: Simple web analytics for people who just want the numbers \| Plausible Analytics | ❌ 169: Simple web analytics that shows you what matters, nothing more. One dashboard, no complex menus, no cookies, no consent banners. See your data the moment you install it. |
| https://plausible.io/lightweight-web-analytics | ❌ 79: Lightweight web analytics built for fast-loading websites \| Plausible Analytics | ❌ 162: Plausible Analytics is a lightweight alternative to Google Analytics. A tiny script, no cookies, no consent banner and no negative effect on your Core Web Vitals. |
| https://plausible.io/privacy-focused-web-analytics | ❌ 100: Privacy-focused web analytics: no cookies, no personal data, no consent banner \| Plausible Analytics | ❌ 165: Privacy-friendly web analytics without cookies, consent banners or personal data collection. GDPR, CCPA and PECR compliant out of the box. Your data stays in the EU. |
| https://plausible.io/open-source-website-analytics | ❌ 62: Open source Google Analytics alternative \| Plausible Analytics | ❌ 173: Plausible is an open source analytics tool. Open source means anyone can audit the code and verify how your data is handled. A privacy-friendly Google Analytics alternative. |
| https://plausible.io/eu-hosted-web-analytics | ❌ 83: EU-hosted web analytics with no data transfers outside Europe \| Plausible Analytics | ✅ 152: Plausible Analytics is incorporated, built and hosted in the EU. All visitor data is processed on European-owned infrastructure and never leaves the EU. |
| https://plausible.io/for-ecommerce | ❌ 88: Web analytics for ecommerce: simple, accurate and privacy-friendly \| Plausible Analytics | ❌ 201: Web analytics for ecommerce that doesn’t rely on cookies or consent banners. Simple dashboard, accurate data less affected by ad blocker blocking and a privacy-friendly alternative to Google Analytics. |
| https://plausible.io/for-saas | ❌ 82: Web analytics for SaaS: track signups, activation and growth \| Plausible Analytics | ✅ 158: Simple, accurate analytics for SaaS teams. Track trial signups, activation funnels and campaign attribution. No cookies, no consent banners, no GA complexity. |
| https://plausible.io/for-freelancers-agencies | ❌ 81: Google Analytics alternative for agencies and their clients \| Plausible Analytics | ✅ 147: Run every client site from one Plausible account. Clients get a dashboard they can read without training, and no client site needs a cookie banner. |
| https://plausible.io/for-bloggers-creators | ❌ 75: Content analytics for publishers and content creators \| Plausible Analytics | ✅ 155: Simple, accurate analytics for publishers and content teams. No cookie banners, no data gaps. Understand what drives traffic, engagement and subscriptions. |
| https://plausible.io/for-public-sector | ❌ 71: Privacy-first web analytics for the public sector \| Plausible Analytics | ❌ 222: Privacy-first analytics for governments, municipalities, libraries and public institutions. No cookies, no consent banners, data on EU-owned infrastructure. Here’s what your procurement and compliance review needs to know. |
| https://plausible.io/white-label-web-analytics | ❌ 87: White label web analytics for SaaS platforms and website builders \| Plausible Analytics | ❌ 177: Embed a white-label analytics dashboard into your website builder, hosting service, SaaS platform or marketplace. No Plausible branding, no cookies, no analytics consent banner. |
| https://plausible.io/enterprise-web-analytics | ❌ 79: Enterprise web analytics without the compliance headaches \| Plausible Analytics | ❌ 223: See the traffic GA4 loses to cookie consent and ad blockers. Plausible is used by Stripe, Mozilla, Hugging Face, MongoDB, Harvard and 600+ other enterprise accounts. No cookies, no consent banners, EU hosting, DPA included. |
| https://plausible.io/vs-google-analytics | ❌ 80: Plausible vs GA4: a simpler Google Analytics 4 alternative \| Plausible Analytics | ✅ 158: Looking for a GA4 alternative? Plausible shows your traffic on one simple dashboard, with no cookie banner and no personal data. Installs with one script tag. |
| https://plausible.io/migrate-from-google-analytics | ❌ 71: How to migrate from Google Analytics to Plausible \| Plausible Analytics | ✅ 133: A practical guide to switching from GA4 to Plausible. Import your historical data, recreate your reports and understand what changes. |
| https://plausible.io/vs-matomo | ❌ 78: Plausible vs Matomo: A simple, privacy-first alternative \| Plausible Analytics | ✅ 155: Looking for a Matomo alternative? Plausible swaps dozens of reports for one simple dashboard. No cookies, no consent banner and a 2.5 KB script, not 22 KB. |
| https://plausible.io/vs-cloudflare-web-analytics | ❌ 95: Cloudflare Web Analytics vs Plausible: A dedicated tool vs a side feature \| Plausible Analytics | ❌ 161: Cloudflare Web Analytics is free and privacy-friendly, but it is a limited side feature. Compare it with Plausible on history, campaigns, goals and independence. |
| https://plausible.io/docs | ✅ 50: Plausible Analytics documentation \| Plausible docs | ❌ 162: Plausible Analytics documentation. No cookies, no personal data, no consent banners. Get started with setup guides, dashboard explanations and feature references. |
| https://plausible.io/blog | ✅ 40: The Plausible Blog \| Plausible Analytics | ✅ 126: Stay updated with the Plausible blog. Find practical guides, privacy insights, analytics tips, and the latest product updates. |
| https://plausible.io/tools | ✅ 48: Free tools and calculators \| Plausible Analytics | ✅ 135: Free calculators and utilities to help you understand your analytics data, evaluate campaign performance and get more out of Plausible. |
| https://plausible.io/changelog | ✅ 32: What’s New \| Plausible Analytics | ✅ 153: This is the changelog for Plausible Analytics. It lists new and updated features so you can get a quick overview of what’s new in your Plausible account. |

### Broken internal links: PASS (100/100)

- **Why it matters:** A broken link is a dead end for a visitor who was about to convert, and wastes the search engine's crawl on pages that do not exist.
- **How measured:** Every same-site <a href> on the crawled pages is requested (HEAD, confirmed with GET on an error). Final status after redirects is used. 429 and network errors are 'unverified'.
- **Pass rule:** Zero internal links answering HTTP 4xx or 5xx.
- **Result:** 0 broken of 264 internal links checked

### Indexability: PASS (100/100)

- **Why it matters:** A page that search engines are told not to index cannot rank or be cited, however good it is. A stray 'noindex' left over from staging is one of the most expensive SEO mistakes.
- **How measured:** Per crawled page: <meta name=robots|googlebot> and X-Robots-Tag header for noindex/none, robots.txt rules for Googlebot (longest-match), and whether rel=canonical points elsewhere.
- **Pass rule:** Home page indexable and at least 90% of audited pages indexable (account pages such as login/signup/cart, and pages canonicalised elsewhere, are not counted).
- **Result:** 20 of 20 pages indexable; 1 canonicalised to another URL; 3 account page(s) noindexed on purpose
- **Issues:**
  - 1 page(s) declare a canonical URL other than themselves (check intended): https://plausible.io/docs

### AI search crawler access: PASS (100/100)

- **Why it matters:** ChatGPT, Perplexity, Copilot, Claude and Google AI Overviews can only cite pages their crawlers may read. A robots.txt copied from a 'block AI' template can silently remove the product from AI answers, where buyers increasingly research.
- **How measured:** robots.txt is evaluated (Google's longest-match rules) for each AI search/user-fetch crawler against every crawled page. Training-only crawlers are listed but not scored.
- **Pass rule:** Every listed AI search crawler may fetch the home page, and the average share of pages allowed is at least 90%.
- **Result:** 6 of 6 AI search crawlers fully allowed

| Crawler | Used by | Access |
|---|---|---|
| Googlebot | Google Search and Google AI Overviews | allowed (24/24 pages) |
| Bingbot | Bing, Microsoft Copilot (and a source for ChatGPT search) | allowed (24/24 pages) |
| OAI-SearchBot | ChatGPT search results | allowed (24/24 pages) |
| ChatGPT-User | ChatGPT fetching a page a user asked about | allowed (24/24 pages) |
| PerplexityBot | Perplexity answers | allowed (24/24 pages) |
| Claude-SearchBot | Claude search results | allowed (24/24 pages) |

Training crawlers (not scored): GPTBot: allowed, ClaudeBot: allowed, Google-Extended: allowed, CCBot: allowed, Applebot-Extended: allowed

### Structured data (JSON-LD): PASS (100/100)

- **Why it matters:** Schema.org markup tells search engines and AI systems, unambiguously, what the product is, who makes it and what it costs. It enables rich results and helps AI answers quote the brand correctly.
- **How measured:** Per crawled page that is not noindex: <script type="application/ld+json"> blocks are JSON-parsed and their @type values collected (including @graph). Microdata/RDFa are not counted.
- **Pass rule:** Home page declares Organization, WebSite, Product or SoftwareApplication, and at least 80% of pages carry valid JSON-LD with no unparseable blocks.
- **Result:** 21 of 21 pages have valid JSON-LD; home page types: Organization, WebSite

| Page | JSON-LD types |
|---|---|
| https://plausible.io/ | ✅ Organization, WebSite |
| https://plausible.io/simple-web-analytics | ✅ BlogPosting |
| https://plausible.io/lightweight-web-analytics | ✅ BlogPosting |
| https://plausible.io/privacy-focused-web-analytics | ✅ BlogPosting |
| https://plausible.io/open-source-website-analytics | ✅ BlogPosting |
| https://plausible.io/eu-hosted-web-analytics | ✅ BlogPosting |
| https://plausible.io/for-ecommerce | ✅ BlogPosting |
| https://plausible.io/for-saas | ✅ BlogPosting |
| https://plausible.io/for-freelancers-agencies | ✅ BlogPosting |
| https://plausible.io/for-bloggers-creators | ✅ BlogPosting |
| https://plausible.io/for-public-sector | ✅ BlogPosting |
| https://plausible.io/white-label-web-analytics | ✅ BlogPosting, FAQPage |
| https://plausible.io/enterprise-web-analytics | ✅ BlogPosting |
| https://plausible.io/vs-google-analytics | ✅ BlogPosting |
| https://plausible.io/migrate-from-google-analytics | ✅ BlogPosting |
| https://plausible.io/vs-matomo | ✅ BlogPosting |
| https://plausible.io/vs-cloudflare-web-analytics | ✅ BlogPosting |
| https://plausible.io/docs | ✅ BreadcrumbList |
| https://plausible.io/blog | ✅ WebPage |
| https://plausible.io/tools | ✅ BlogPosting |
| https://plausible.io/changelog | ✅ WebPage |

### Limitations

- JavaScript is not executed: content and links added only by client-side JS are not seen.
- At most 25 pages are crawled (breadth-first from the home page).
- AI crawler access is read from robots.txt only; CDN/firewall bot blocking is not detected.