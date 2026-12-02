import json

from conftest import FakeSite, html, page
from seo_audit.llm import build_candidates, rule_based_actions, validate_actions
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


def facts_with(*metrics):
    return {"site": "https://x.com/", "pages_crawled": 21, "overall_score": 84, "metrics": [
        {"id": mid, "name": mid, "passed": passed, "score": 0 if not passed else 100, "summary": "", "issues": issues}
        for mid, passed, issues in metrics]}


def broken_site():
    return FakeSite({"/": page(html(meta=None, body='<a href="/gone">x</a>'))})


def test_candidates_are_built_by_code_failed_metrics_first():
    facts = facts_with(("indexability", True, ["1 page(s) declare a canonical URL other than themselves"]),
                       ("title_meta", False, ["17 title(s) longer than 60 chars", "2 page(s) have no title"]))
    c = build_candidates(facts)
    assert [(x["id"], x["metric"], x["metric_failed"]) for x in c] == [
        ("A1", "title_meta", True), ("A2", "title_meta", True), ("A3", "indexability", False)]


def test_llm_words_actions_but_metric_values_come_from_crawler(audit_site):
    # The fake LLM sees candidate ids in the prompt; A1 = missing meta, A2 = broken link (failed metrics).
    reply = json.dumps({
        "overall_score": 99,   # the LLM trying to "help" with the score must be ignored
        "actions": [
            {"id": "A2", "title": "Fix or redirect the /gone link", "why": "Dead end.", "how": "Redirect it.",
             "owner": "engineering", "effort": "low"},
            {"id": "A1", "title": "Write a meta description for the home page", "why": "Better snippets.",
             "how": "Write one.", "owner": "marketing|content", "effort": "low"},
        ]})
    llm = FakeLLM(reply)
    audit = audit_site(broken_site(), llm=llm)
    actions = audit["actions"]
    assert actions["source"] == "llm (fake)"
    assert [a["metric"] for a in actions["items"]] == ["broken_links", "title_meta"]
    assert actions["items"][1]["owner"] == "marketing"                       # normalised
    assert actions["items"][0]["fixes_issue"].startswith("https://shop.example.com/gone returns HTTP 404")
    assert audit["overall"]["score"] != 99
    # The prompt carries code-built candidates and retrieved guidance (RAG)
    assert '"id": "A1"' in llm.calls[0] and "GUIDANCE" in llm.calls[0]
    assert actions["grounded_on"]


def test_invented_or_wrongly_copied_numbers_are_dropped():
    # Real llama3.2 output on plausible.io: "shorten the 5 titles" while the crawler found 17.
    # "5" appears in ANOTHER issue ("+5 more"); it must still be rejected.
    c = build_candidates(facts_with(("title_meta", False, [
        "17 title(s) longer than 60 chars: https://x.com/a (75 chars) (+12 more)",
        "10 meta description(s) longer than 160 chars: https://x.com/b (201 chars) (+5 more)"])))
    raw = json.dumps({"actions": [
        {"id": "A1", "title": "Shorten the 5 page titles that are too long"},
        {"id": "A1", "title": "Shorten titles to gain 35% more traffic"},
        {"id": "A1", "title": "Shorten the 17 titles longer than 60 characters"},
        {"id": "A9", "title": "Add schema"},                                   # no such candidate
    ]})
    actions, warnings, _ = validate_actions(raw, c, guidance_text="")
    assert [a["title"] for a in actions] == ["Shorten the 17 titles longer than 60 characters"]
    assert any("['5']" in w for w in warnings) and any("35" in w for w in warnings)
    assert any("'A9'" in w for w in warnings)


def test_action_mixing_another_metrics_advice_is_dropped():
    # Real llama3.2 output: a title action that also told the marketer to remove noindex tags.
    c = build_candidates(facts_with(("title_meta", False, ["x"]), ("indexability", False, ["y"])))
    raw = json.dumps({"actions": [
        {"id": "A1", "title": "Shorten titles", "how": "Also remove noindex tags from blog pages."},
        {"id": "A2", "title": "Add JSON-LD structured data to all pages"},
        {"id": "A2", "title": "Remove the noindex tag from the pricing page"},
    ]})
    actions, warnings, _ = validate_actions(raw, c, "")
    assert [a["title"] for a in actions] == ["Remove the noindex tag from the pricing page"]
    assert len(warnings) == 2


def test_llm_failure_or_garbage_falls_back_to_rule_based(audit_site):
    for llm in (FakeLLM(error=TimeoutError("slow")), FakeLLM(reply="Sure! Here are some tips...")):
        actions = audit_site(broken_site(), llm=llm)["actions"]
        assert actions["source"] == "rule_based"
        assert actions["items"] and actions["warnings"]


def test_failed_metric_gets_an_action_even_if_llm_skips_it(audit_site):
    site = FakeSite({"/": page(html(title="Short", head_extra=
                                    '<link rel="canonical" href="https://shop.example.com/home">'
                                    '<script type="application/ld+json">{"@type":"Organization"}</script>'))})
    # Candidates: A1 = short title (failed metric), A2 = canonical note (informational). LLM only picks A2.
    reply = json.dumps({"actions": [{"id": "A2", "title": "Check the canonical tag on the home page"}]})
    actions = audit_site(site, llm=FakeLLM(reply))["actions"]
    assert [(a["metric"], a["source"]) for a in actions["items"]] == [
        ("title_meta", "rule_based"), ("indexability", "llm")]
    assert actions["source"] == "llm (fake) + rule_based"


def test_rule_based_list_puts_failures_before_review_notes():
    facts = facts_with(("indexability", True, ["1 page(s) declare a canonical URL other than themselves"]),
                       ("title_meta", False, ["17 title(s) longer than 60 chars"]))
    actions = rule_based_actions(facts)
    assert [a["metric"] for a in actions] == ["title_meta", "indexability"]
    assert actions[1]["title"].startswith("Review")


def test_retrieval_finds_relevant_guidance():
    kb = KnowledgeBase.load()
    top = kb.retrieve("3 page(s) have no meta description", k=2)
    assert "meta description" in top[0].title.lower()
    # Query shaped the way generate_actions builds it: metric name + issue strings.
    top = kb.retrieve("AI search crawler access robots.txt blocks PerplexityBot (blocked; Perplexity answers)", k=1)
    assert top[0].title == "Allowing AI search crawlers"


def test_wording_must_match_the_candidate_subject():
    # Real llama3.2 output (5 of 5 runs): candidate "17 title(s) longer than 60 chars"
    # worded as "Add meta description to highest-traffic pages".
    c = build_candidates(facts_with(("title_meta", False, ["17 title(s) longer than 60 chars: https://x.com/a"])))
    raw = json.dumps({"actions": [
        {"id": "A1", "title": "Add meta description to highest-traffic pages"},
        {"id": "A1", "title": "Add titles to the pages"},
        {"id": "A1", "title": "Shorten page titles to fit search results"},
    ]})
    actions, warnings, covered = validate_actions(raw, c, "")
    assert [a["title"] for a in actions] == ["Shorten page titles to fit search results"]
    assert covered == {"A1"} and len(warnings) == 2


def test_dropped_llm_action_is_replaced_so_no_failure_is_hidden(audit_site):
    site = FakeSite({"/": page(html(title="T" * 70, meta=None))})       # A1 = no meta, A2 = long title
    reply = json.dumps({"actions": [{"id": "A2", "title": "Add meta description to key pages"},   # wrong: dropped
                                    {"id": "A1", "title": "Write a meta description for the home page"}]})
    actions = audit_site(site, llm=FakeLLM(reply))["actions"]
    assert [(a["source"], a["fixes_issue"][:20]) for a in actions["items"]] == [
        ("llm", "1 page(s) have no me"), ("rule_based", "1 title(s) longer th")]


def test_informational_notes_become_review_items_never_fix(audit_site):
    # Real case: "titles shared by several pages" sat in a FAILING metric and came out as "Fix:".
    site = FakeSite({"/": page(html(title="Short", body='<a href="/a">a</a>')),
                     "/a": page(html(title="Short"))})
    audit = audit_site(site)
    tm = next(m for m in audit["metrics"] if m["id"] == "title_meta")
    assert tm["issues"] == [tm["issues"][0]] and "shorter than" in tm["issues"][0]
    assert "shared by several pages" in tm["notes"][0]
    titles = [a["title"] for a in audit["actions"]["items"]]
    assert titles[0].startswith("Fix: 2 title(s) shorter than")
    assert titles[1].startswith("Review: 1 title(s) are shared")


def test_adding_words_to_a_too_short_title_is_accepted():
    # Real Groq output for notebook.google.com (15-char title), wrongly dropped by the first version of the check.
    c = build_candidates(facts_with(("title_meta", False, ["1 title(s) shorter than 30 chars: https://x.com/ (15 chars)"])))
    actions, warnings, _ = validate_actions(json.dumps({"actions": [{"id": "A1", "title": "Add longer title tag to homepage"}]}), c, "")
    assert [a["title"] for a in actions] == ["Add longer title tag to homepage"] and not warnings


def test_pass_rule_numbers_are_allowed_and_urls_do_not_steer_retrieval():
    c = build_candidates(facts_with(("title_meta", False, ["3 title(s) shorter than 30 chars: https://x.com/sign-in/ (20 chars)"])))
    raw = json.dumps({"actions": [{"id": "A1", "title": "Lengthen titles under 30 characters",
                                   "how": "Aim for 30-60 characters."}]})
    actions, warnings, _ = validate_actions(raw, c, "")
    assert len(actions) == 1 and not warnings
    from seo_audit.llm import generate_actions
    audit = {"site": "https://www.website.com/", "crawl": {"pages_crawled": 3}, "overall": {"score": 90},
             "metrics": [{"id": "title_meta", "name": "Title and meta description", "passed": False, "score": 80,
                          "summary": "", "notes": [], "issues": [
                              "3 title(s) shorter than 30 chars: https://www.website.com/website-builder/sign-in/ (20 chars)"]}]}
    assert "Writing a good title tag" in generate_actions(audit, llm=None)["grounded_on"]
