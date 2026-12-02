"""A small robots.txt evaluator that follows Google's rules (RFC 9309).

Why not urllib.robotparser? It differs from how search engines read the file:
  * it applies the FIRST matching rule; Google applies the LONGEST (most specific)
    match, and 'Allow' wins a tie;
  * it does not understand '*' wildcards or the '$' end anchor in paths.
Both matter for the AI-crawler metric, where sites often write
'Disallow: /' plus specific 'Allow:' lines.
"""
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class _Group:
    agents: list = field(default_factory=list)
    rules: list = field(default_factory=list)   # (allow: bool, pattern: str)


class RobotsTxt:
    def __init__(self, text: str = "", status: str = "missing"):
        # status: 'ok' (parsed), 'missing' (404 -> allow all), 'error' (5xx/unreachable)
        self.status = status
        self.sitemaps: list[str] = []
        self._groups: list[_Group] = []
        self._parse(text or "")

    def _parse(self, text: str) -> None:
        current = None
        last_was_agent = False
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if current is None or not last_was_agent:
                    current = _Group()
                    self._groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
            elif key in ("allow", "disallow"):
                last_was_agent = False
                if current is None:
                    continue  # rule before any user-agent line: ignored, as Google does
                if key == "disallow" and value == "":
                    continue  # empty Disallow means "allow everything"
                current.rules.append((key == "allow", value))
            elif key == "sitemap":
                self.sitemaps.append(value)
            # Other keys (crawl-delay, host...) neither start nor end a group.

    def _rules_for(self, agent: str) -> list:
        agent = agent.lower()
        specific = [g for g in self._groups if agent in g.agents]
        if specific:
            return [r for g in specific for r in g.rules]
        wildcard = [g for g in self._groups if "*" in g.agents]
        return [r for g in wildcard for r in g.rules]

    def has_group_for(self, agent: str) -> bool:
        return any(agent.lower() in g.agents for g in self._groups)

    def can_fetch(self, agent: str, url: str) -> bool:
        if self.status == "missing":
            return True
        if self.status == "error":
            # Google treats a 5xx robots.txt as "disallow all" for a while. We are
            # an auditor, not a search engine, so we allow and flag it instead.
            return True
        parts = urlsplit(url)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        best_len, best_allow = -1, True
        for allow, pattern in self._rules_for(agent):
            if _matches(pattern, path):
                length = len(pattern)
                if length > best_len or (length == best_len and allow):
                    best_len, best_allow = length, allow
        return best_allow


def _matches(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
    regex = "^" + regex + ("$" if anchored else "")
    return re.match(regex, path) is not None
