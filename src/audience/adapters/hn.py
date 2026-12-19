"""T7a: Hacker News via the public Algolia search API. No key needed.

Rules: never read or store `author` (a username). Never use points or comment counts.
"""

from __future__ import annotations

from bs4 import BeautifulSoup

from audience.adapters.base import AdapterResult, RawItem
from audience.http import BudgetExhausted, SourceBlocked
from audience.queries import Query

HN_SEARCH = "https://hn.algolia.com/api/v1/search"
MAX_EXCERPT = 600


def _clean(html: str | None) -> str:
    if not html:
        return ""
    return BeautifulSoup(html, "html.parser").get_text(" ", strip=True)


class HNAdapter:
    name = "hn"

    def collect(self, queries: list[Query], http) -> AdapterResult:
        items: list[RawItem] = []
        seen_ids: set[str] = set()
        for q in queries:
            if "hn" not in q.adapters:
                continue
            try:
                data = http.get_json(
                    HN_SEARCH,
                    params={"query": q.text, "tags": "(story,comment)", "hitsPerPage": 20},
                )
            except SourceBlocked as e:
                return AdapterResult(status="blocked", items=items, errors=[str(e)])
            except BudgetExhausted as e:
                return AdapterResult(status="quota_exhausted", items=items, errors=[str(e)])

            for h in data.get("hits", []):
                object_id = str(h.get("objectID", ""))
                if not object_id or object_id in seen_ids:
                    continue
                seen_ids.add(object_id)
                title = h.get("title") or h.get("story_title")
                body = _clean(h.get("comment_text")) or _clean(h.get("story_text"))
                excerpt = (body or title or "").strip()[:MAX_EXCERPT]
                if not excerpt:
                    continue
                items.append(
                    RawItem(
                        url=f"https://news.ycombinator.com/item?id={object_id}",
                        excerpt=excerpt,
                        title=title,
                        published_at=h.get("created_at"),
                        adapter="hn",
                        query_id=q.id,
                    )
                )
        return AdapterResult(status="ok", items=items)
