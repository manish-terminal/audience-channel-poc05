import httpx

from audience.adapters.hn import HNAdapter
from audience.http import Budget, HttpClient
from audience.queries import Query


def _q(text="gimp problem"):
    return Query(id="q_1", text=text, adapters=["hn"], seed="product_name", intent_hint="troubleshooting")


def _client(tmp_path, handler):
    return HttpClient(Budget(10), cache_dir=tmp_path, transport=httpx.MockTransport(handler),
                      sleep=lambda s: None)


SAMPLE = {"hits": [{
    "objectID": "123", "title": "Ask HN: gimp is hard", "author": "someuser",
    "comment_text": "<p>I find GIMP <i>hard to learn</i> &amp; slow.</p>",
    "points": 500, "num_comments": 90, "created_at": "2026-01-01T00:00:00Z",
}]}


def test_excerpt_is_clean_and_author_never_stored(tmp_path):
    client = _client(tmp_path, lambda r: httpx.Response(200, json=SAMPLE))
    res = HNAdapter().collect([_q()], client)
    assert res.status == "ok" and len(res.items) == 1
    item = res.items[0]
    assert item.excerpt == "I find GIMP hard to learn & slow."
    assert item.url == "https://news.ycombinator.com/item?id=123"
    dumped = res.model_dump_json()
    assert "someuser" not in dumped and "500" not in dumped  # no author, no engagement ranking


def test_429_returns_blocked_status(tmp_path):
    client = _client(tmp_path, lambda r: httpx.Response(429))
    res = HNAdapter().collect([_q()], client)
    assert res.status == "blocked" and res.items == []


def test_non_hn_queries_are_skipped(tmp_path):
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(200, json={"hits": []})

    q = Query(id="q_2", text="x", adapters=["search"], seed="use_case", intent_hint="learning")
    HNAdapter().collect([q], _client(tmp_path, handler))
    assert calls == []
