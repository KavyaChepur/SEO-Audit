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
            {"priority": 2, "metric": "title_meta", "fixes_issue": "1 page(s) have no meta description",
             "title": "Add a meta description to the home page",
             "why": "Better snippets.", "how": "Write one.", "owner": "content", "effort": "low"},
            {"priority": 1, "metric": "broken_links", "fixes_issue": "https://shop.example.com/gone returns HTTP 404",
             "title": "Fix the /gone link",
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
        {"metric": "title_meta", "fixes_issue": "2 page(s) have no title",
         "title": "Fix titles to gain 35% more traffic", "why": "", "how": ""},
        {"metric": "title_meta", "fixes_issue": "2 page(s) have no title",
         "title": "Add titles to the 2 untitled pages", "why": "", "how": "", "owner": "marketing|content"},
        {"metric": "title_meta", "fixes_issue": "titles are too creative",          # not a crawler issue
         "title": "Rewrite titles", "why": "", "how": ""},
        {"metric": "structured_data", "title": "Add schema", "why": "", "how": ""},  # not in facts
    ]})
    actions, warnings = validate_actions(raw, facts, guidance_text="")
    assert [a["title"] for a in actions] == ["Add titles to the 2 untitled pages"]
    assert actions[0]["owner"] == "marketing" and actions[0]["fixes_issue"] == "2 page(s) have no title"
    assert any("35" in w for w in warnings)
    assert any("does not quote" in w for w in warnings)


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
        {"metric": "title_meta", "fixes_issue": "x", "title": "Shorten titles",
         "how": "Also remove noindex tags from blog pages."},
        {"metric": "indexability", "fixes_issue": "y", "title": "Add JSON-LD structured data to all pages"},
        {"metric": "indexability", "fixes_issue": "y", "title": "Remove the noindex tag from the pricing page"},
    ]})
    actions, warnings = validate_actions(raw, facts, "")
    assert [a["title"] for a in actions] == ["Remove the noindex tag from the pricing page"]
    assert len(warnings) == 2


def test_failing_metric_actions_outrank_informational_ones(audit_site):
    # LLM only addresses an informational canonical note; the failing title metric must
    # still get an action (rule-based top-up), ranked first.
    site = FakeSite({"/": page(html(title="Short", head_extra=
                                    '<link rel="canonical" href="https://shop.example.com/home">'
                                    '<script type="application/ld+json">{"@type":"Organization"}</script>'))})
    reply = json.dumps({"actions": [{"priority": 1, "metric": "indexability", "title": "Check the canonical tag",
                                     "fixes_issue": "1 page(s) declare a canonical URL other than themselves"}]})
    actions = audit_site(site, llm=FakeLLM(reply))["actions"]
    assert [(a["metric"], a["source"]) for a in actions["items"]] == [
        ("title_meta", "rule_based"), ("indexability", "llm")]
    assert actions["source"] == "llm (fake) + rule_based"


def test_wrong_count_copied_from_example_list_is_dropped():
    # Real llama3.2 output: the issue lists 5 example URLs, the model wrote "5 titles" (crawler: 17).
    facts = {"site": "https://x.com/", "pages_crawled": 21, "overall_score": 84, "metrics": [
        {"id": "title_meta", "name": "Title", "passed": False, "score": 36, "summary": "",
         "issues": ["17 title(s) outside 30-60 chars: https://x.com/a (75 chars) (+12 more)",
                    "10 meta description(s) outside 70-160 chars: https://x.com/b (201 chars) (+5 more)"]}]}
    raw = json.dumps({"actions": [
        {"metric": "title_meta", "fixes_issue": "17 title(s) outside 30-60 chars",
         "title": "Shorten the 5 page titles that are too long"}]})
    actions, warnings = validate_actions(raw, facts, "")
    assert actions == [] and "['5']" in warnings[0]      # "5" exists in the OTHER issue: still rejected


def test_rule_based_list_puts_failures_before_review_notes():
    from seo_audit.llm import rule_based_actions
    facts = {"metrics": [
        {"id": "indexability", "name": "Indexability", "passed": True, "score": 100, "summary": "",
         "issues": ["1 page(s) declare a canonical URL other than themselves"]},
        {"id": "title_meta", "name": "Title and meta description", "passed": False, "score": 36, "summary": "",
         "issues": ["17 title(s) outside 30-60 chars"]}]}
    actions = rule_based_actions(facts)
    assert [a["metric"] for a in actions] == ["title_meta", "indexability"]
    assert actions[1]["title"].startswith("Review")
