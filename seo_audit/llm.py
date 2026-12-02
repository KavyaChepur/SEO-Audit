"""Turn crawler findings into a short, prioritised action list.

Rule from the brief: metric values and the score come from the crawler, never
from the LLM. Design (after several failed iterations, see AI_USAGE.md):
  * CODE builds the candidate actions: one per crawler issue, with its counts and
    pages fixed (e.g. "A3: 17 title(s) longer than 60 chars: ...").
  * The LLM only SELECTS up to 5 candidates by id, ORDERS them, and WORDS them
    (title/why/how/owner/effort), grounded on retrieved guidance (RAG).
  * The answer is validated: unknown ids are dropped; numbers must come from that
    candidate's issue or the guidance; an action using another metric's vocabulary
    is dropped; failing metrics always rank above informational notes.
  * If the LLM is not configured, fails, or nothing survives, a deterministic
    rule-based list is returned (and the response says which one you got).
"""
import json
import os
import re

import httpx

from . import config
from .rag import KnowledgeBase

# The brief's pass-rule bounds: an action may always quote them ("aim for 30-60 characters").
RULE_NUMBERS = {str(n) for n in (config.TITLE_MIN, config.TITLE_MAX, config.META_MIN, config.META_MAX)}

MAX_ACTIONS = 5

SYSTEM_PROMPT = """You are an SEO consultant writing for a marketing manager.
You receive CANDIDATES: problems a crawler measured on the site, each with an id, the metric it belongs to
and whether that metric failed. You also receive GUIDANCE notes for each metric.
Choose at most 5 candidates the marketer should act on THIS WEEK, most impactful first
(failed metrics before informational notes), and write each one up.
Rules:
- Refer to candidates only by their id. Never invent problems, URLs, scores or metrics.
- The title must describe exactly that candidate's problem: if titles are too long, say shorten them;
  only say "add" when something is missing.
- Do not write any number unless it appears in that candidate's issue text.
- Use only the guidance for that candidate's metric; do not mix in advice about other metrics.
- A candidate whose metric_failed is false is informational: word it as a check ("Confirm...", "Check...",
  "Review..."), not as a definite error, because the crawler cannot know whether it is intended.
- Respond with JSON only, in this exact shape:
{"actions": [{"id": "<candidate id>", "title": "<imperative, max 12 words>",
  "why": "<one sentence, business impact>", "how": "<one or two concrete sentences>",
  "owner": "<one of: marketing, content, engineering>", "effort": "<one of: low, medium, high>"}]}"""


# --- providers ---------------------------------------------------------------

class LLMError(Exception):
    pass


class GroqLLM:
    def __init__(self, api_key: str, model: str):
        self.api_key, self.model, self.name = api_key, model, f"groq:{model}"

    def complete(self, system: str, user: str) -> str:
        resp = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "temperature": 0.2, "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=60,
        )
        if resp.status_code != 200:
            raise LLMError(f"Groq HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()["choices"][0]["message"]["content"]


class GeminiLLM:
    def __init__(self, api_key: str, model: str):
        self.api_key, self.model, self.name = api_key, model, f"gemini:{model}"

    def complete(self, system: str, user: str) -> str:
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            headers={"x-goog-api-key": self.api_key},   # header, so the key never lands in URL logs
            json={"systemInstruction": {"parts": [{"text": system}]},
                  "contents": [{"role": "user", "parts": [{"text": user}]}],
                  "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
            timeout=60,
        )
        if resp.status_code != 200:
            raise LLMError(f"Gemini HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


class OllamaLLM:
    def __init__(self, host: str, model: str):
        self.host, self.model, self.name = host.rstrip("/"), model, f"ollama:{model}"

    def complete(self, system: str, user: str) -> str:
        resp = httpx.post(
            f"{self.host}/api/chat",
            json={"model": self.model, "stream": False, "format": "json", "options": {"temperature": 0.2},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=180,
        )
        if resp.status_code != 200:
            raise LLMError(f"Ollama HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()["message"]["content"]


def _ollama_running(host: str) -> bool:
    try:
        return httpx.get(f"{host.rstrip('/')}/api/tags", timeout=1.5).status_code == 200
    except httpx.HTTPError:
        return False


def llm_from_env():
    """Pick the provider from LLM_PROVIDER (auto|groq|gemini|ollama|none). None = rule-based only."""
    provider = os.getenv("LLM_PROVIDER", "auto").strip().lower()
    groq_key, gemini_key = os.getenv("GROQ_API_KEY", "").strip(), os.getenv("GEMINI_API_KEY", "").strip()
    ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    groq = lambda: GroqLLM(groq_key, os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"))
    gemini = lambda: GeminiLLM(gemini_key, os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    ollama = lambda: OllamaLLM(ollama_host, os.getenv("OLLAMA_MODEL", "llama3.2"))
    if provider == "none":
        return None
    if provider == "groq":
        return groq() if groq_key else None
    if provider == "gemini":
        return gemini() if gemini_key else None
    if provider == "ollama":
        return ollama()
    if groq_key:
        return groq()
    if gemini_key:
        return gemini()
    if _ollama_running(ollama_host):
        return ollama()
    return None


# --- facts, validation, fallback --------------------------------------------

def build_facts(audit: dict) -> dict:
    """The only data the LLM sees: computed values and short issue strings."""
    return {
        "site": audit["site"],
        "pages_crawled": audit["crawl"]["pages_crawled"],
        "overall_score": audit["overall"]["score"],
        "metrics": [{"id": m["id"], "name": m["name"], "passed": m["passed"], "score": m["score"],
                     "summary": m["summary"], "issues": m["issues"][:8], "notes": m.get("notes", [])[:5]}
                    for m in audit["metrics"]],
    }


_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])")


def _numbers(text: str) -> set:
    return set(_NUMBER.findall(text))


# Words that identify a metric's topic. An action that uses another metric's words
# (and not its own) mixes advice, a failure seen with small local models.
TOPIC_WORDS = {
    "title_meta": ("meta description", "title tag"),
    "broken_links": ("broken link", "404"),
    "indexability": ("noindex", "canonical"),
    "ai_crawler_access": ("gptbot", "perplexitybot", "oai-searchbot", "ai crawler", "ai search crawler"),
    "structured_data": ("json-ld", "schema.org", "structured data"),
}


def _off_topic_words(metric: str, text: str) -> list:
    text = text.lower()
    own = TOPIC_WORDS.get(metric, ())
    return [w for mid, words in TOPIC_WORDS.items() if mid != metric
            for w in words if w in text and w not in own]


def _pick(value, allowed, default):
    """First allowed word found in the value ('marketing|content' -> 'marketing')."""
    text = str(value or "").lower()
    return next((a for a in allowed if a in text), default)


def build_candidates(facts: dict) -> list:
    """One candidate action per crawler issue or note. Built by code, not the LLM.
    Order: issues of failed metrics, then everything informational (issues of passing
    metrics and all notes), which can only become 'Review' items."""
    candidates = []
    for m in sorted(facts["metrics"], key=lambda m: m["passed"]):          # stable: failed first
        for issue in m["issues"]:
            candidates.append({"metric": m["id"], "metric_failed": not m["passed"], "issue": issue})
    for m in facts["metrics"]:
        for note in m.get("notes", []):
            candidates.append({"metric": m["id"], "metric_failed": False, "issue": note})
    candidates.sort(key=lambda c: not c["metric_failed"])
    for i, c in enumerate(candidates, 1):
        c["id"] = f"A{i}"
    return candidates


def _subject_problem(cand: dict):
    """For title/meta candidates: the wording must name the right element, and a
    length problem must not be worded as 'add' (llama3.2 wrote 'Add meta description'
    for '17 title(s) longer than 60 chars')."""
    if cand["metric"] != "title_meta":
        return None
    issue = cand["issue"].lower()
    subject = "meta description" if "meta description" in issue else "title"
    # Only a too-LONG element must not be "added"; "add words to a short title" is fine.
    return subject, "longer than" in issue


def validate_actions(raw: str, candidates: list, guidance_text: str):
    """Parse and check LLM output against the code-built candidates. Returns (actions, warnings)."""
    warnings = []
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [], [f"LLM output was not valid JSON (starts: {raw.strip()[:80]!r})"]
    items = data.get("actions") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], ["LLM output had no 'actions' list"]

    by_id = {c["id"]: c for c in candidates}
    guidance_numbers = _numbers(guidance_text)
    actions, used = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id", "")).strip()
        title = str(item.get("title", "")).strip()
        cand = by_id.get(cid)
        if cand is None or cid in used or not title:
            warnings.append(f"Dropped action with unknown or repeated candidate id '{cid}'")
            continue
        texts = " ".join(str(item.get(k, "")) for k in ("title", "why", "how"))
        # Numbers must come from THIS candidate's issue (or the guidance). Checking against all
        # facts was too loose: "shorten the 5 titles" (crawler: 17) passed via another issue's "+5 more".
        invented = sorted(_numbers(texts) - _numbers(cand["issue"]) - guidance_numbers - RULE_NUMBERS)
        if invented:
            warnings.append(f"Dropped action '{title[:60]}': numbers {invented} are not in the crawler issue")
            continue
        subject = _subject_problem(cand)
        if subject:
            word, too_long = subject
            low = title.lower()
            if word not in low or (too_long and low.split()[0] in ("add", "create", "write")):
                warnings.append(f"Dropped action '{title[:60]}': does not match the issue '{cand['issue'][:50]}'")
                continue
        off_topic = _off_topic_words(cand["metric"], texts)
        if off_topic:
            warnings.append(f"Dropped action '{title[:60]}': it is about {cand['metric']} but mentions {off_topic}")
            continue
        used.add(cid)
        actions.append({
            "metric": cand["metric"], "title": title, "fixes_issue": cand["issue"],
            "why": str(item.get("why", "")).strip(), "how": str(item.get("how", "")).strip(),
            "owner": _pick(item.get("owner"), ("marketing", "content", "engineering"), "marketing"),
            "effort": _pick(item.get("effort"), ("low", "medium", "high"), "medium"),
            "source": "llm", "metric_failed": cand["metric_failed"], "_cid": cid,
        })
    # Failed metrics first (an informational note never outranks a failed check); otherwise LLM order.
    actions = sorted(actions, key=lambda a: not a["metric_failed"])[:MAX_ACTIONS]
    covered_ids = {a.pop("_cid") for a in actions}
    _renumber(actions)
    return actions, warnings, covered_ids


def _renumber(actions: list) -> None:
    for i, a in enumerate(actions, 1):
        a["priority"] = i


_FALLBACK = {
    "indexability": ("Make hidden pages indexable again", "engineering", "low",
                     "Pages blocked by noindex or robots.txt cannot appear in search or AI answers.",
                     "Remove noindex / Disallow from the pages listed, then request re-indexing in Search Console."),
    "broken_links": ("Fix or redirect broken internal links", "engineering", "low",
                     "Each broken link is a lost visitor and wasted crawl budget.",
                     "Update each link to the live URL or add a 301 redirect; start with links in the header/footer."),
    "title_meta": ("Rewrite missing or badly sized titles and descriptions", "content", "medium",
                   "Titles and descriptions are the ad copy of the search result and drive click-through.",
                   "Write a unique 30-60 character title and 70-160 character description for each page listed."),
    "ai_crawler_access": ("Allow AI search crawlers in robots.txt", "engineering", "low",
                          "Blocked AI search crawlers keep the product out of ChatGPT, Perplexity and Copilot answers.",
                          "Remove Disallow rules for the AI search bots listed; training bots can stay blocked."),
    "structured_data": ("Add Organization and product JSON-LD", "engineering", "medium",
                        "Structured data helps search engines and AI answers describe the product correctly.",
                        "Add Organization + WebSite JSON-LD to the home page and Product/SoftwareApplication to product pages."),
}
_FALLBACK_ORDER = ["indexability", "broken_links", "title_meta", "ai_crawler_access", "structured_data"]


def rule_based_actions(facts: dict, skip_ids=frozenset()) -> list:
    """Deterministic list, one item per crawler issue: failed metrics first (in
    _FALLBACK_ORDER), then 'review' items for metrics that pass with a note."""
    order = {mid: i for i, mid in enumerate(_FALLBACK_ORDER)}
    candidates = sorted(build_candidates(facts), key=lambda c: (not c["metric_failed"], order[c["metric"]]))
    actions = []
    for c in candidates:
        if c["id"] in skip_ids:
            continue
        head = c["issue"].split(":")[0]
        _, owner, effort, why, how = _FALLBACK[c["metric"]]
        if c["metric_failed"]:
            actions.append({"metric": c["metric"], "title": f"Fix: {head}", "why": why, "how": how,
                            "owner": owner, "effort": effort, "source": "rule_based", "fixes_issue": c["issue"],
                            "metric_failed": True})
        else:
            actions.append({"metric": c["metric"], "title": f"Review: {head}",
                            "why": "Not a failure, but worth a quick check that it is intended.",
                            "how": "Open the pages listed and confirm the setup is deliberate.",
                            "owner": owner, "effort": "low", "source": "rule_based", "fixes_issue": c["issue"],
                            "metric_failed": False})
    actions = actions[:MAX_ACTIONS]
    _renumber(actions)
    return actions


def generate_actions(audit: dict, llm=None, kb: KnowledgeBase | None = None) -> dict:
    facts = build_facts(audit)
    kb = kb or KnowledgeBase.load()
    failing = [m for m in facts["metrics"] if not m["passed"] or m["issues"] or m.get("notes")]
    # Retrieve per metric (2 chunks each) so every problem gets its own guidance and the
    # guidance is labelled with the metric it belongs to.
    sections, used = [], []
    for m in failing:
        # URLs are left out of the query: words like 'website' or 'sign-in' in page addresses
        # pulled in unrelated guidance (website.com titles retrieved 'Adding structured data').
        query = re.sub(r"https?://\S+", " ", m["name"] + " " + " ".join(m["issues"] + m.get("notes", [])))
        for c in kb.retrieve(query, k=2):
            sections.append(f"### For metric '{m['id']}': {c.title}\n{c.text}")
            if c.title not in used:
                used.append(c.title)
    guidance = "\n\n".join(sections)
    result = {"source": "rule_based", "grounded_on": used, "warnings": [], "items": []}

    if not failing:
        result["items"] = []
        result["warnings"].append("All metrics pass; no actions needed.")
        return result
    if llm is not None:
        candidates = build_candidates(facts)
        context = {"site": facts["site"], "pages_crawled": facts["pages_crawled"],
                   "overall_score": facts["overall_score"],
                   "metrics": [{k: m[k] for k in ("id", "name", "passed", "score", "summary")} for m in facts["metrics"]]}
        user = (f"CONTEXT:\n{json.dumps(context, indent=1)}\n\nCANDIDATES:\n{json.dumps(candidates, indent=1)}"
                f"\n\nGUIDANCE:\n{guidance}\n\nReturn the JSON now.")
        try:
            raw = llm.complete(SYSTEM_PROMPT, user)
            items, warnings, covered_ids = validate_actions(raw, candidates, guidance)
            result["warnings"].extend(warnings)
            if items:
                # Every failed issue the LLM did not cover gets a rule-based item, so dropping
                # a bad LLM action never hides a problem. Stable sort: failures first.
                extra = [a for a in rule_based_actions(facts, skip_ids=covered_ids) if a["metric_failed"]]
                items = sorted(items + extra, key=lambda a: not a["metric_failed"])[:MAX_ACTIONS]
                _renumber(items)
                result.update(source=f"llm ({llm.name})" + (" + rule_based" if extra else ""), items=items)
                return result
            result["warnings"].append("LLM returned no usable actions; using rule-based list")
        except Exception as exc:  # network, quota, malformed response: never fail the audit
            result["warnings"].append(f"LLM call failed ({type(exc).__name__}: {str(exc)[:150]}); using rule-based list")
    else:
        result["warnings"].append("No LLM configured; using rule-based list")
    result["items"] = rule_based_actions(facts)
    return result
