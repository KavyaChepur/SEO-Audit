import json

from conftest import FakeSite, html, page
from seo_audit.llm import validate_actions
from seo_audit.rag import KnowledgeBase


class FakeLLM:
    name = "fake"

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def complete(self, system, user):
        self.calls.append(user)
        if self.error:
            raise self.error
        return self.reply


def broken_site():
    return FakeSite({"/": page(html(meta=None, body='<a href="/gone">x</a>'))})


def test_llm_actions_are_used_but_metric_values_come_from_crawler(audit_site):
    reply = json.dumps({
        "overall_score": 99,   # the LLM trying to "help" with the score must be ignored
        "actions": [
            {"priority": 2, "metric": "title_meta", "title": "Add a meta description to the home page",
             "why": "Better snippets.", "how": "Write one.", "owner": "content", "effort": "low"},
            {"priority": 1, "metric": "broken_links", "title": "Fix the /gone link",
             "why": "Dead end.", "how": "Redirect it.", "owner": "engineering", "effort": "low"},
        ]})
    llm = FakeLLM(reply)
    audit = audit_site(broken_site(), llm=llm)
    assert audit["actions"]["source"] == "llm (fake)"
    assert [a["metric"] for a in audit["actions"]["items"]] == ["broken_links", "title_meta"]   # re-sorted
    assert audit["overall"]["score"] != 99
    # The prompt carries crawler facts and retrieved guidance (RAG)
    assert '"broken_links"' in llm.calls[0] and "GUIDANCE" in llm.calls[0]
    assert audit["actions"]["grounded_on"]


def test_action_with_invented_number_is_dropped():
    facts = {"site": "https://x.com/", "pages_crawled": 3, "overall_score": 41,
             "metrics": [{"id": "title_meta", "name": "Title", "passed": False, "score": 50,
                          "summary": "1 of 3 pages pass", "issues": ["2 page(s) have no title"]}]}
    raw = json.dumps({"actions": [
        {"metric": "title_meta", "title": "Fix titles to gain 35% more traffic", "why": "", "how": ""},
        {"metric": "title_meta", "title": "Add titles to the 2 untitled pages", "why": "", "how": ""},
        {"metric": "structured_data", "title": "Add schema", "why": "", "how": ""},  # not in facts
    ]})
    actions, warnings = validate_actions(raw, facts, guidance_text="")
    assert [a["title"] for a in actions] == ["Add titles to the 2 untitled pages"]
    assert any("35" in w for w in warnings)


def test_llm_failure_or_garbage_falls_back_to_rule_based(audit_site):
    for llm in (FakeLLM(error=TimeoutError("slow")), FakeLLM(reply="Sure! Here are some tips...")):
        actions = audit_site(broken_site(), llm=llm)["actions"]
        assert actions["source"] == "rule_based"
        assert actions["items"] and actions["warnings"]


def test_retrieval_finds_relevant_guidance():
    kb = KnowledgeBase.load()
    top = kb.retrieve("3 page(s) have no meta description", k=2)
    assert "meta description" in top[0].title.lower()
    # Query shaped the way generate_actions builds it: metric name + issue strings.
    top = kb.retrieve("AI search crawler access robots.txt blocks PerplexityBot (blocked; Perplexity answers)", k=1)
    assert top[0].title == "Allowing AI search crawlers"


def test_action_mixing_another_metrics_advice_is_dropped():
    # Real failure seen with llama3.2 on plausible.io: a title action that told the
    # marketer to remove noindex tags, and an 'indexability' action about JSON-LD.
    facts = {"site": "https://x.com/", "pages_crawled": 3, "overall_score": 41, "metrics": [
        {"id": "title_meta", "name": "Title", "passed": False, "score": 50, "summary": "", "issues": ["x"]},
        {"id": "indexability", "name": "Indexability", "passed": False, "score": 50, "summary": "", "issues": ["y"]}]}
    raw = json.dumps({"actions": [
        {"metric": "title_meta", "title": "Shorten titles", "how": "Also remove noindex tags from blog pages."},
        {"metric": "indexability", "title": "Add JSON-LD structured data to all pages"},
        {"metric": "indexability", "title": "Remove the noindex tag from the pricing page"},
    ]})
    actions, warnings = validate_actions(raw, facts, "")
    assert [a["title"] for a in actions] == ["Remove the noindex tag from the pricing page"]
    assert len(warnings) == 2
