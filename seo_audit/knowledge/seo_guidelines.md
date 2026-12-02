# SEO guidance knowledge base

Curated, short guidance the action-list LLM is grounded on. Each "## " section is
one retrievable chunk. Keep each chunk focused on one fix.

## Writing a good title tag
Every page needs a unique title tag that describes that page. Put the most important words, usually the product or feature name and the searcher's need, at the start, and the brand at the end. Titles longer than about 60 characters are often truncated in search results; titles shorter than 30 characters waste space that could carry keywords. Avoid repeating the same title on many pages because search engines may rewrite duplicate or boilerplate titles.

## Missing title tag
A page without a title tag forces the search engine to invent one from the page content, which is usually worse than a written title. Add a title tag in the head of the page template. On sites built with a CMS or a framework, the fix is often one template field that is empty for a whole page type.

## Writing a meta description
The meta description is the snippet text under the title in search results. It does not directly change ranking, but a clear description with the value proposition and a call to action raises click-through rate. Aim for 70 to 160 characters so it is not truncated and not too thin. Write a distinct description for each important page such as home, pricing, features and signup.

## Missing meta description
When the meta description is missing the search engine picks a random-looking text fragment from the page. Add a meta name description tag to the page template and fill it for the highest-traffic pages first: home, pricing, product and feature pages.

## Fixing broken internal links
An internal link that returns 404 or a 5xx server error loses visitors and wastes crawl budget. For each broken link either update the link to the correct live URL, or add a 301 redirect from the old URL to the closest relevant page. Fix links in shared navigation, header and footer first because one fix repairs every page. Server errors (5xx) should go to engineering because they may signal an outage.

## Removing an accidental noindex
A meta robots noindex tag or an X-Robots-Tag noindex header removes the page from search results. Noindex is correct for login, cart, thank-you and internal search pages, but wrong for product, pricing and blog pages. A noindex left over from a staging environment is a common release mistake. Remove the tag from pages that should rank and request re-indexing in Google Search Console.

## Robots.txt blocking pages
Robots.txt Disallow rules stop crawlers from reading pages. A page blocked in robots.txt can still appear in results without a description, and its content cannot be understood. Do not block CSS, JavaScript or important sections. Use robots.txt to control crawling and noindex to control indexing; they are not the same tool.

## Canonical tags
The rel canonical link tells search engines which URL is the main version of duplicate or similar pages. URL variants of the same page, such as URLs with tracking parameters (utm_source, gclid), a trailing slash or a different letter case, SHOULD point their canonical to the clean main URL: that is correct and needs no fix. A unique page that should rank should point its canonical to itself. Only a canonical from a unique page to a different page is a mistake, because it asks search engines to drop that page.

## Canonical URL that redirects
A canonical URL must answer HTTP 200 directly. If the page says its canonical is /pricing/ but /pricing/ redirects to /pricing/?country=IN, search engines receive two opposite signals and may pick the wrong URL or ignore the canonical. Fix it on the server: serve the clean canonical URL without a redirect, and keep tracking or country information out of the URL (use cookies or headers). If the redirect depends on the visitor's country, check what Googlebot receives, because Google mostly crawls from the United States.

## Allowing AI search crawlers
AI assistants cite pages that their search crawlers can read. OAI-SearchBot powers ChatGPT search and ChatGPT-User fetches pages users ask about; PerplexityBot powers Perplexity; Claude-SearchBot powers Claude search; Bingbot feeds Microsoft Copilot; Google AI Overviews use the normal Googlebot. Blocking these in robots.txt removes the brand from AI answers. Training crawlers such as GPTBot, ClaudeBot, Google-Extended and CCBot are separate: a company can block training while still allowing search crawlers. Also check CDN or firewall bot-blocking settings, which can block AI crawlers even when robots.txt allows them.

## Adding structured data
Structured data in JSON-LD format uses schema.org vocabulary to describe a page. A product website should mark up the home page with Organization (name, logo, url, sameAs social profiles) and WebSite, product pages with Product or SoftwareApplication (name, description, offers with price), and help pages with FAQPage or HowTo where the content really is a FAQ. Validate markup with the Schema Markup Validator or Google's Rich Results Test before release.

## Invalid structured data
JSON-LD that is not valid JSON, for example because of a trailing comma or an unescaped quote, is ignored completely by search engines. Run the page through a validator and fix the syntax error; template-generated JSON-LD usually breaks on special characters in product names.

## Prioritising SEO work for a week
Fix in this order: anything that hides important pages from search (noindex, robots blocks), then broken links in navigation, then titles and descriptions on the highest-traffic pages, then structured data. Prefer fixes in shared templates because one change fixes many pages. Each action should name the pages affected, who owns the fix (marketing, content or engineering) and how to verify it is done.
