"""SEO-15 / SEO-17: DataForSEO live SERP + intent, and SERP-feature drift."""
from lib import seo_provider
from lib.serp_drift import feature_drift


SERP_PAYLOAD = {"tasks": [{"status_code": 20000, "result": [{"items": [
    {"type": "ai_overview"},
    {"type": "organic", "rank_group": 1, "url": "https://a.com/x", "title": "A", "domain": "a.com"},
    {"type": "people_also_ask", "items": [{"title": "What is x?"}, {"title": "Is x free?"}]},
    {"type": "organic", "rank_group": 2, "url": "https://b.com/y", "title": "B", "domain": "b.com"},
]}]}]}
INTENT_PAYLOAD = {"tasks": [{"status_code": 20000, "result": [{"items": [
    {"keyword": "best x tool", "keyword_intent": {"label": "commercial", "probability": 0.81}}]}]}]}
VOLUME_PAYLOAD = {"tasks": [{"status_code": 20000, "result": [{"search_volume": 900, "competition_index": 40}]}]}


class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def _fake_post(calls):
    def post(url, **kw):
        calls.append((url, kw.get("json")))
        if "serp/google/organic" in url:
            return _Resp(SERP_PAYLOAD)
        if "search_intent" in url:
            return _Resp(INTENT_PAYLOAD)
        return _Resp(VOLUME_PAYLOAD)
    return post


def test_parse_serp_splits_organic_features_and_paa():
    out = seo_provider.parse_dataforseo_serp(SERP_PAYLOAD["tasks"][0]["result"])
    assert [r["url"] for r in out["serp"]] == ["https://a.com/x", "https://b.com/y"]
    assert out["serp"][0]["rank"] == 1
    assert out["serp_features"] == ["ai_overview", "people_also_ask"]
    assert out["paa"] == ["What is x?", "Is x free?"]


def test_fetch_uses_serp_and_intent(monkeypatch):
    monkeypatch.delenv("DATAFORSEO_SANDBOX", raising=False)
    monkeypatch.setenv("DATAFORSEO_LOCATION_CODE", "2826")
    calls = []
    monkeypatch.setattr(seo_provider.requests, "post", _fake_post(calls))
    data = seo_provider._dataforseo_fetch("best x tool")
    assert data["volume"] == 900
    assert data["intent"] == "commercial" and data["intent_source"] == "dataforseo_labs"
    assert len(data["serp"]) == 2 and "ai_overview" in data["serp_features"]
    assert data["paa"]
    assert data["market"]["location_code"] == 2826
    assert all("errors" not in data for _ in [0])


def test_fetch_survives_serp_failure_and_switches(monkeypatch):
    monkeypatch.delenv("DATAFORSEO_SANDBOX", raising=False)
    monkeypatch.setenv("DATAFORSEO_INTENT", "0")

    def post(url, **kw):
        if "serp/google" in url:
            raise RuntimeError("boom")
        return _Resp(VOLUME_PAYLOAD)
    monkeypatch.setattr(seo_provider.requests, "post", post)
    data = seo_provider._dataforseo_fetch("x")
    assert data["volume"] == 900 and data["serp"] == []
    assert data["intent_source"] == "default"
    assert any(e.startswith("serp:") for e in data["errors"])


def test_feature_drift():
    assert feature_drift([], ["ai_overview"])["known"] is False
    r = feature_drift(["organic", "people_also_ask"], ["ai_overview", "people_also_ask"])
    assert r["gained"] == ["ai_overview"] and r["important"]
    assert feature_drift(["images"], ["images", "related_searches"])["important"] is False
