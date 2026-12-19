import httpx
import pytest

from audience.http import BudgetExhausted, Budget, HttpClient, RobotsDisallowed, SourceBlocked


def make(handler, tmp_path, budget=10):
    return HttpClient(Budget(budget), cache_dir=tmp_path,
                      transport=httpx.MockTransport(handler), sleep=lambda s: None)


def test_429_is_not_retried(tmp_path):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(429)

    with pytest.raises(SourceBlocked):
        make(handler, tmp_path).get_json("https://api.example.com/x")
    assert len(calls) == 1


def test_403_is_not_retried(tmp_path):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(403)

    with pytest.raises(SourceBlocked):
        make(handler, tmp_path).get_json("https://api.example.com/x")
    assert len(calls) == 1


def test_500_retried_then_succeeds(tmp_path):
    responses = iter([httpx.Response(500), httpx.Response(200, json={"ok": True})])
    client = make(lambda req: next(responses), tmp_path)
    assert client.get_json("https://api.example.com/x") == {"ok": True}


def test_gives_up_after_three_attempts(tmp_path):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(500)

    with pytest.raises(httpx.HTTPStatusError):
        make(handler, tmp_path).get_json("https://api.example.com/x")
    assert len(calls) == 3


def test_cache_hit_does_not_spend_budget(tmp_path):
    client = make(lambda req: httpx.Response(200, json={"n": 1}), tmp_path, budget=1)
    client.get_json("https://api.example.com/x")
    assert client.get_json("https://api.example.com/x") == {"n": 1}
    assert client.budget.used == 1


def test_budget_exhaustion_raises(tmp_path):
    client = make(lambda req: httpx.Response(200, json={}), tmp_path, budget=1)
    client.get_json("https://api.example.com/a")
    with pytest.raises(BudgetExhausted):
        client.get_json("https://api.example.com/b")


def test_robots_disallow_is_honoured(tmp_path):
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        return httpx.Response(200, text="<html></html>")

    client = make(handler, tmp_path)
    assert client.allowed("https://site.example/public/page")
    assert not client.allowed("https://site.example/private/page")
    with pytest.raises(RobotsDisallowed):
        client.get_html("https://site.example/private/page")


def test_robots_403_means_do_not_fetch(tmp_path):
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(403)
        return httpx.Response(200, text="ok")

    assert not make(handler, tmp_path).allowed("https://blocked.example/page")
