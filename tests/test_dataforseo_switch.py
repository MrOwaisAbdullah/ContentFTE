"""Adding the DataForSEO login is all it takes; a wrong one is refused and nothing is saved."""
import requests

from lib import key_check


def test_the_login_is_tried_before_it_is_saved(monkeypatch):
    monkeypatch.delenv("DATAFORSEO_LOGIN", raising=False)
    refused, _ = key_check.check({"DATAFORSEO_PASSWORD": "pw"})
    assert "login" in refused["DATAFORSEO_PASSWORD"]
    seen = {}

    class Answer:
        status_code = 401

    def get(url, headers=None, **kw):
        seen["url"], seen["auth"] = url, headers["Authorization"]
        return Answer()

    monkeypatch.setattr(requests, "get", get)
    refused, _ = key_check.check({"DATAFORSEO_LOGIN": "me@example.com", "DATAFORSEO_PASSWORD": "pw"})
    assert "DATAFORSEO_PASSWORD" in refused and seen["url"].endswith("/appendix/user_data") and seen["auth"].startswith("Basic ")
    Answer.status_code = 200
    assert key_check.check({"DATAFORSEO_LOGIN": "me@example.com", "DATAFORSEO_PASSWORD": "pw"}) == ({}, {})
