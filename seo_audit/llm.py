"""Turn crawler findings into a short, prioritised action list.

Rule from the brief: metric values and the score come from the crawler, never
from the LLM. So the LLM only receives the computed facts, and its answer is
validated before use:
  * must be JSON with at most 5 actions, each tied to a metric that has issues;
  * any number in an action must already appear in the facts or in the retrieved
    guidance; an action with an invented number is dropped;
  * if the LLM is not configured, fails, or every action is dropped, a
    deterministic rule-based list is returned instead (and the response says so).
"""
import json
import os
import re

import httpx

from .rag import KnowledgeBase

MAX_ACTIONS = 5

SYSTEM_PROMPT = """You are an SEO consultant writing for a marketing manager.
You receive (1) SEO audit FACTS measured by a crawler and (2) GUIDANCE notes.
Write a prioritised action list the marketer can act on THIS WEEK.
Rules:
- Use only the FACTS. Never invent numbers, URLs, scores or metrics.
- At most 5 actions, most impactful first. Only for metrics whose "passed" is false or that list issues.
- Each action fixes the issues of ONE metric; its "metric" field is that metric's id. Use the guidance written
  for that metric only; do not add advice about other metrics (e.g. no noindex advice in a title action).
- Each action: concrete, names the affected page(s) from FACTS when available, says who owns it.
- Respond with JSON only, in this exact shape:
{"actions": [{"priority": 1, "metric": "<metric id from FACTS>",
  "fixes_issue": "<copy the exact issue text from FACTS that this action fixes>",
  "title": "<imperative, max 12 words, must match what the issue says>",
  "why": "<one sentence, business impact>", "how": "<one or two sentences>",
  "owner": "<one of: marketing, content, engineering>", "effort": "<one of: low, medium, high>"}]}
Example: issue "4 title(s) outside 30-60 chars: ..." -> title "Shorten the 4 page titles that are too long" (not "add titles")."""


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
    groq = lambda: GroqLLM(groq_key, os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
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
                     "summary": m["summary"], "issues": m["issues"][:8]} for m in audit["metrics"]],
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


def _match_issue(quoted: str, issues: list):
    """The crawler issue the action quotes: compared on the issue's leading text
    (before the URL examples), so small paraphrases at the end still match."""
    q = " ".join(quoted.lower().split())
    if not q:
        return None
    for issue in issues:
        head = " ".join(issue.lower().split(":")[0].split())
        if head and (head in q or q in issue.lower()):
            return issue
    return None


def validate_actions(raw: str, facts: dict, guidance_text: str):
    """Parse and check LLM output. Returns (actions, warnings)."""
    warnings = []
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [], ["LLM output was not valid JSON"]
    items = data.get("actions") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], ["LLM output had no 'actions' list"]

    metric_ids = {m["id"] for m in facts["metrics"] if not m["passed"] or m["issues"]}
    issues_by_metric = {m["id"]: m["issues"] for m in facts["metrics"]}
    guidance_numbers = _numbers(guidance_text)
    actions = []
    for item in items:
        if not isinstance(item, dict):
            continue
        metric = str(item.get("metric", ""))
        title = str(item.get("title", "")).strip()
        if metric not in metric_ids or not title:
            warnings.append(f"Dropped action with unknown or passing metric '{metric}'")
            continue
        texts = " ".join(str(item.get(k, "")) for k in ("title", "why", "how"))
        issue = _match_issue(str(item.get("fixes_issue", "")), issues_by_metric.get(metric, []))
        if issue is None:
            warnings.append(f"Dropped action '{title[:60]}': does not quote a {metric} issue from the crawler")
            continue
        # Every number must come from the issue this action fixes (or the guidance).
        # Checking against *all* facts was too loose: "shorten the 5 titles" (crawler: 17)
        # passed because "+5 more" appeared in a different issue.
        invented = sorted(_numbers(texts) - _numbers(issue) - guidance_numbers)
        if invented:
            warnings.append(f"Dropped action '{title[:60]}': numbers {invented} are not in the crawler issue")
            continue
        off_topic = _off_topic_words(metric, texts)
        if off_topic:
            warnings.append(f"Dropped action '{title[:60]}': tagged {metric} but talks about {off_topic}")
            continue
        actions.append({
            "metric": metric, "title": title,
            "why": str(item.get("why", "")).strip(), "how": str(item.get("how", "")).strip(),
            "fixes_issue": issue,
            "owner": _pick(item.get("owner"), ("marketing", "content", "engineering"), "marketing"),
            "effort": _pick(item.get("effort"), ("low", "medium", "high"), "medium"),
            "_priority": item.get("priority", 99), "source": "llm",
        })
    # Failing metrics first (an informational note never outranks a failed check),
    # then the LLM's own priority.
    failing_ids = {m["id"] for m in facts["metrics"] if not m["passed"]}
    actions.sort(key=lambda a: (a["metric"] not in failing_ids,
                                a["_priority"] if isinstance(a["_priority"], int) else 99))
    actions = actions[:MAX_ACTIONS]
    for i, a in enumerate(actions, 1):
        a.pop("_priority")
        a["priority"] = i
    return actions, warnings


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


def rule_based_actions(facts: dict) -> list:
    """Deterministic list: failing metrics first (in _FALLBACK_ORDER), then a 'review'
    item for metrics that pass but carry an informational note."""
    by_id = {m["id"]: m for m in facts["metrics"]}
    failing, review = [], []
    for mid in _FALLBACK_ORDER:
        m = by_id.get(mid)
        if not m or (m["passed"] and not m["issues"]):
            continue
        if not m["passed"]:
            title, owner, effort, why, how = _FALLBACK[mid]
            failing.append({"metric": mid, "title": title, "why": why, "how": how, "owner": owner,
                            "effort": effort, "source": "rule_based", "fixes_issue": m["issues"][0] if m["issues"] else m["summary"]})
        else:
            owner = _FALLBACK[mid][1]
            review.append({"metric": mid, "title": f"Review a {m['name'].lower()} note (metric passes)",
                           "why": "Not a failure, but worth a quick check that it is intended.",
                           "how": "Open the pages listed and confirm the setup is deliberate.",
                           "owner": owner, "effort": "low", "source": "rule_based", "fixes_issue": m["issues"][0]})
    actions = (failing + review)[:MAX_ACTIONS]
    for i, a in enumerate(actions, 1):
        a["priority"] = i
    return actions


def generate_actions(audit: dict, llm=None, kb: KnowledgeBase | None = None) -> dict:
    facts = build_facts(audit)
    kb = kb or KnowledgeBase.load()
    failing = [m for m in facts["metrics"] if not m["passed"] or m["issues"]]
    # Retrieve per metric (2 chunks each) so every problem gets its own guidance and the
    # guidance is labelled with the metric it belongs to.
    sections, used = [], []
    for m in failing:
        for c in kb.retrieve(m["name"] + " " + " ".join(m["issues"]), k=2):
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
        user = f"FACTS:\n{json.dumps(facts, indent=1)}\n\nGUIDANCE:\n{guidance}\n\nReturn the JSON now."
        try:
            raw = llm.complete(SYSTEM_PROMPT, user)
            items, warnings = validate_actions(raw, facts, guidance)
            result["warnings"].extend(warnings)
            if items:
                # Every failing metric gets an action: top up with rule-based ones the LLM missed.
                covered = {a["metric"] for a in items}
                extra = [a for a in rule_based_actions(facts)
                         if a["metric"] not in covered and not next(m for m in facts["metrics"] if m["id"] == a["metric"])["passed"]]
                failing_ids = {m["id"] for m in facts["metrics"] if not m["passed"]}
                items = sorted(items + extra, key=lambda a: a["metric"] not in failing_ids)[:MAX_ACTIONS]
                for i, a in enumerate(items, 1):
                    a["priority"] = i
                result.update(source=f"llm ({llm.name})" + (" + rule_based" if extra else ""), items=items)
                return result
            result["warnings"].append("LLM returned no usable actions; using rule-based list")
        except Exception as exc:  # network, quota, malformed response: never fail the audit
            result["warnings"].append(f"LLM call failed ({type(exc).__name__}: {str(exc)[:150]}); using rule-based list")
    else:
        result["warnings"].append("No LLM configured; using rule-based list")
    result["items"] = rule_based_actions(facts)
    return result
