"""Central settings. Values a reviewer might want to tune live are all here."""
import os

from dotenv import load_dotenv

load_dotenv()

# Product token used in the User-Agent header and to look up our group in robots.txt.
BOT_TOKEN = "SEOAuditAssistant"
USER_AGENT = f"Mozilla/5.0 (compatible; {BOT_TOKEN}/0.1; marketing SEO audit)"

DEFAULT_MAX_PAGES = 25
HARD_MAX_PAGES = 100           # API refuses anything above this
MAX_LINK_CHECKS = 300          # internal links checked beyond the crawled pages
LINK_CHECK_WORKERS = 8
REQUEST_TIMEOUT_SECONDS = 10.0  # per network operation (connect, each read)
FETCH_DEADLINE_SECONDS = 20.0   # whole page download: stops a server that sends one byte every few seconds
MAX_HTML_BYTES = 3_000_000     # skip parsing pages larger than this
CRAWL_DELAY_SECONDS = float(os.getenv("CRAWL_DELAY_SECONDS", "0.3"))

# Pass rules from the brief (inclusive bounds).
TITLE_MIN, TITLE_MAX = 30, 60
META_MIN, META_MAX = 70, 160

# Weights of each metric in the overall score (sum = 100).
SCORE_WEIGHTS = {
    "title_meta": 25,
    "broken_links": 20,
    "indexability": 25,
    "ai_crawler_access": 15,
    "structured_data": 15,
}

# File extensions that are never HTML pages: still link-checked, never crawled.
NON_PAGE_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".avif", ".ico",
    ".css", ".js", ".json", ".xml", ".txt", ".zip", ".gz", ".mp4", ".webm",
    ".mp3", ".woff", ".woff2", ".ttf", ".dmg", ".exe",
)
