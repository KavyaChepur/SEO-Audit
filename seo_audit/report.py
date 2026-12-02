"""Render an audit dict as Markdown (used by the CLI and for RESULTS.md)."""


def _cell(value) -> str:
    return str(value if value is not None else "—").replace("|", "\\|").replace("\n", " ")


def to_markdown(audit: dict) -> str:
    o, c = audit["overall"], audit["crawl"]
    out = [
        f"# SEO audit: {audit['site']}",
        "",
        f"Audited {audit['audited_at']} · {c['pages_crawled']} pages crawled (limit {c['max_pages']}"
        f"{', more pages exist' if c['truncated'] else ''}) · robots.txt: {c['robots_txt']} · "
        f"took {audit.get('duration_seconds', '?')} s",
        "",
        f"## Overall SEO score: {o['score']}/100 (grade {o['grade']})",
        "",
        f"{o['metrics_passed']} of {len(audit['metrics'])} metrics pass. Formula: {o['formula']}.",
        "",
        "| Metric | Result | Score | Weight | Summary |",
        "|---|---|---|---|---|",
    ]
    weights = {b["metric"]: b["weight"] for b in o["breakdown"]}
    for m in audit["metrics"]:
        out.append(f"| {m['name']}{' (mandatory)' if m['mandatory'] else ''} | {'PASS' if m['passed'] else 'FAIL'} "
                   f"| {m['score']} | {weights[m['id']]} | {_cell(m['summary'])} |")

    actions = audit.get("actions")
    if actions:
        out += ["", f"## Action list for this week (source: {actions['source']})", ""]
        for a in actions["items"]:
            out.append(f"{a['priority']}. **{a['title']}** [{a['metric']}, owner: {a['owner']}, effort: {a['effort']}]  ")
            out.append(f"   {a['why']} {a['how']}  ")
            out.append(f"   *Crawler evidence:* {_cell(a.get('fixes_issue'))} *(written by: {a.get('source', '?')})*")
        if actions["grounded_on"]:
            out += ["", f"Guidance retrieved for the LLM: {', '.join(actions['grounded_on'])}."]
        for w in actions["warnings"]:
            out.append(f"- note: {w}")

    for m in audit["metrics"]:
        out += ["", f"## {m['name']}: {'PASS' if m['passed'] else 'FAIL'} ({m['score']}/100)", "",
                f"- **Why it matters:** {m['why_it_matters']}",
                f"- **How measured:** {m['how_measured']}",
                f"- **Pass rule:** {m['pass_rule']}",
                f"- **Result:** {m['summary']}"]
        if m["issues"]:
            out.append("- **Issues:**")
            out += [f"  - {_cell(i)}" for i in m["issues"]]
        if m.get("notes"):
            out.append("- **Notes (informational):**")
            out += [f"  - {_cell(n)}" for n in m["notes"]]
        d = m["details"]
        if m["id"] == "title_meta":
            out += ["", "| Page | Title (len) | Meta description (len) |", "|---|---|---|"]
            for r in d["pages"]:
                t = f"{'✅' if r['title_pass'] else '❌'} {r['title_length']}: {_cell(r['title'])}"
                md = f"{'✅' if r['meta_pass'] else '❌'} {r['meta_length']}: {_cell(r['meta_description'])}"
                out.append(f"| {r['url']} | {t} | {md} |")
        elif m["id"] == "broken_links" and d["broken"]:
            out += ["", "| Broken link | Status | Found on |", "|---|---|---|"]
            for b in d["broken"]:
                out.append(f"| {b['url']} | {b['status']} | {', '.join(b['found_on'])} |")
        elif m["id"] == "ai_crawler_access":
            out += ["", "| Crawler | Used by | Access |", "|---|---|---|"]
            for b in d["search_bots"]:
                out.append(f"| {b['bot']} | {b['used_by']} | {b['state']} ({b['pages_allowed']}/{b['pages_checked']} pages) |")
            training = ", ".join(f"{t['bot']}: {'allowed' if t['allowed_home'] else 'blocked'}"
                                 for t in d["training_bots_info_only"])
            out.append(f"\nTraining crawlers (not scored): {training}")
        elif m["id"] == "structured_data":
            out += ["", "| Page | JSON-LD types |", "|---|---|"]
            for r in d["pages"]:
                out.append(f"| {r['url']} | {'✅' if r['pass'] else '❌'} {', '.join(r['types']) or 'none'} |")

    out += ["", "## Limitations", ""] + [f"- {x}" for x in audit["limitations"]]
    return "\n".join(out) + "\n"
