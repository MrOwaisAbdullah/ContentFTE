"""SEO-18: multi-sample share-of-voice fan-out."""
import importlib.util
import pathlib

import pytest

from lib import sov_fanout as sf


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    """lib.db caches its engine in module globals for the whole pytest process, so a DATABASE_URL set inside a
    test is ignored unless those globals are reset. Without this the job test wrote into whatever database an
    earlier module left behind and collided on sites.slug='acme' (it passed alone, failed in a full run)."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'sov.db'}")
    import lib.db as db

    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    yield
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None


def test_parse_engines():
    p = sf.parse_perplexity({"choices": [{"message": {"content": "Use Acme."}}],
                             "search_results": [{"url": "https://www.acme.example/a"}, {"url": "https://rival.io/x"}]})
    assert p["answer"] == "Use Acme." and [s["domain"] for s in p["sources"]] == ["acme.example", "rival.io"]
    g = sf.parse_gemini({"candidates": [{"content": {"parts": [{"text": "hi"}]}, "groundingMetadata": {
        "groundingChunks": [{"web": {"uri": "https://vertexaisearch.cloud.google.com/x", "title": "rival.io"}}]}}]})
    assert g["sources"][0]["domain"] == "rival.io"


def test_judge_and_fan_out_counts_samples_and_errors():
    calls = {"n": 0}

    def good(prompt):
        calls["n"] += 1
        return {"answer": "", "sources": [{"url": "https://rival.io"}, {"url": "https://blog.acme.example/p"}]}

    def broken(prompt):
        raise RuntimeError("down")

    results, errors = sf.fan_out(["q1", "q2"], {"perplexity": good, "gemini": broken},
                                 ["https://acme.example"], ["Acme"], samples=3)
    assert calls["n"] == 6 and len(results) == 6 and len(errors) == 6
    assert all(r["cited"] and r["position"] == 2 and r["competitors"] == ["rival.io"] for r in results)
    assert sf.judge({"answer": "Try Acme today", "sources": []}, ["acme.example"], ["Acme"])["cited"]
    assert not sf.judge({"answer": "nothing", "sources": [{"url": "https://acme.example.evil.com"}]},
                        ["acme.example"])["cited"]


def test_available_engines_need_keys(monkeypatch):
    monkeypatch.delenv("PERPLEXITY_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("SOV_ENGINES", "perplexity,gemini")
    assert list(sf.available_engines()) == ["gemini"]


def test_job_records_runs(tmp_path, monkeypatch):
    from lib.db import Site, get_session, init_db
    from lib.share_of_voice import load_summary
    init_db()
    s = get_session()
    s.add(Site(slug="acme", name="Acme", base_url="https://acme.example", settings={}))
    s.commit()
    spec = importlib.util.spec_from_file_location(
        "sov_job", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "share_of_voice_job.py")
    job = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(job)
    eng = {"perplexity": lambda p: {"answer": "", "sources": [{"url": "https://acme.example/x"}]}}
    res = job.run(site_slug="acme", samples=3, prompt_limit=2, engines=eng,
                  queries_fn=lambda site: ["how to pick a crm", "crm pricing"], session=s)
    assert res["status"] == "ok" and res["recorded"] == 6 and res["prompt_source"] == "search_console"
    site_id = s.query(Site).filter_by(slug="acme").one().id
    assert load_summary(s, site_id)["runs"] == 6
    assert job.run(engines={}, session=s)["status"] == "skipped"
    s.close()
