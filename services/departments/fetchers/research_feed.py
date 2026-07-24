"""Prefetch: pull a weekly external signal feed for the research-intel department.

Public HN Algolia search API, no auth. Tolerates failure (network down, rate
limit) by writing a "(feed unavailable)" placeholder rather than raising —
prefetch failure should never block the department run.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / ".runtime" / "departments" / "research-intel" / "feed.md"
USER_AGENT = "FounderOS-ResearchIntel/1.0"
QUERIES = ['"AI agents"', '"multi-agent"']
HITS_PER_PAGE = 25
TIMEOUT_SECONDS = 15


def fetch_query(query: str) -> str:
    url = (
        "https://hn.algolia.com/api/v1/search_by_date"
        f"?query={urllib.parse.quote(query)}&tags=story&hitsPerPage={HITS_PER_PAGE}"
    )
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read())
    except Exception:
        return "(feed unavailable)"
    lines = []
    for hit in payload.get("hits", []):
        title = hit.get("title") or hit.get("story_title") or "(untitled)"
        points = hit.get("points", 0)
        url_field = hit.get("url") or hit.get("story_url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        lines.append(f"- {title} ({points} pts) — {url_field}")
    return "\n".join(lines) if lines else "(no hits)"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sections = [f"## query: {query}\n{fetch_query(query)}" for query in QUERIES]
    OUT.write_text("# Research feed (HN, by date)\n\n" + "\n\n".join(sections) + "\n", encoding="utf-8")
    print(f"research feed -> {OUT}")


if __name__ == "__main__":
    main()
