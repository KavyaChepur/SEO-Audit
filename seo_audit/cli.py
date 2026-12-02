"""Command line: python -m seo_audit.cli https://example.com --max-pages 25 --out reports/example"""
import argparse
import json
import sys
from pathlib import Path

from .audit import run_audit
from .crawler import SiteUnreachableError
from .report import to_markdown
from .url_utils import InvalidURLError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="SEO audit of a product website")
    parser.add_argument("url")
    parser.add_argument("--max-pages", type=int, default=25)
    parser.add_argument("--no-actions", action="store_true", help="skip the LLM action list")
    parser.add_argument("--out", help="write <out>.json and <out>.md")
    args = parser.parse_args(argv)
    if not 1 <= args.max_pages <= 100:
        parser.error("--max-pages must be between 1 and 100")

    try:
        audit = run_audit(args.url, max_pages=args.max_pages, include_actions=not args.no_actions)
    except (InvalidURLError, SiteUnreachableError) as exc:
        print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    markdown = to_markdown(audit)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_suffix(".json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
        out.with_suffix(".md").write_text(markdown, encoding="utf-8")
        print(f"wrote {out.with_suffix('.json')} and {out.with_suffix('.md')}", file=sys.stderr)
    print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
