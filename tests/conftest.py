"""Shared pytest fixtures.

Blocks every network/credential-dependent path for the unit suite:
CI has no Cloudflare/Pexels/WP/.env credentials, but a developer's shell
(or a stray .env) might — these env vars are cleared unless
CONTENTFTE_TEST_LIVE=1, so tests can never hit a provider.

CONTENTFTE_REVISE=0 keeps generate_content single-shot: the existing fake
envelopes (~120 words, 2 FAQs, no Sources) intentionally fail the quality
checks, and a revise loop would double-run every generation test.
Revise-loop tests re-enable it via monkeypatch.setenv("CONTENTFTE_REVISE", "1").
"""
from __future__ import annotations

import os

import pytest

_LIVE = "CONTENTFTE_TEST_LIVE"

_LIVE_ON = ("1", "on", "true", "yes")

# Provider/endpoint env vars tests must never see.
_GUARDED = (
    "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID",
    "PEXELS_API_KEY",
    # One web search runs before an article is written (lib/web_research.py).
    "TAVILY_API_KEY",
    "WP_BASE_URL", "WP_USERNAME", "WP_APP_PASSWORD",
    # §5.6 URL submission — a stray key in .env would make publish/refresh
    # tests hit IndexNow/Bing over the network.
    "INDEXNOW_KEY", "BING_WMT_API_KEY",
)


# A developer's real .env must not change what the suite sees. Modules call load_dotenv() at import time (needed for
# keys like OPENROUTER_API_KEY), which would also bring in the real SDK_MASTER_KEY, SECRETS_KEY and database URL and
# break the tests that expect unauthenticated dev mode, plaintext storage and the default scheduler interval.
# Load everything else as before, but never these three (unless CONTENTFTE_TEST_LIVE=1).
_NEVER_FROM_DOTENV = ("SDK_MASTER_KEY", "SECRETS_KEY", "DATABASE_URL")


# The operator content rules (lib/content_rules.py) block by default in production. Tests written before them approve
# thin sample articles, so the suite runs them as warnings; tests/test_content_rules.py turns blocking on explicitly.
os.environ.setdefault("CONTENT_RULES_MODE", "warn")


def _install_dotenv_guard() -> None:
    if os.environ.get(_LIVE) in _LIVE_ON:
        return
    try:
        import dotenv
    except ImportError:
        return
    real = dotenv.load_dotenv

    def guarded(dotenv_path=None, *args, override=False, **kwargs):
        from dotenv import dotenv_values, find_dotenv
        path = dotenv_path or find_dotenv(usecwd=True)
        if not path:
            return False
        loaded = False
        for key, value in dotenv_values(path).items():
            if key in _NEVER_FROM_DOTENV or value is None:
                continue
            if override or key not in os.environ:
                os.environ[key] = value
                loaded = True
        return loaded

    guarded.__wrapped__ = real
    dotenv.load_dotenv = guarded


_install_dotenv_guard()


@pytest.fixture(scope="session")
def _blank_db(tmp_path_factory):
    """One empty database with every table, copied for each test that uses `fresh_db`: making 30 tables takes over a
    second, copying the file takes a few milliseconds."""
    from sqlalchemy import create_engine

    from lib.db import Base
    path = tmp_path_factory.mktemp("blank") / "blank.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()
    return path


@pytest.fixture
def fresh_db(_blank_db, tmp_path, monkeypatch):
    """`lib.db` pointed at a database of its own, empty but complete."""
    import shutil

    import lib.db as d
    from lib import limits
    shutil.copy(_blank_db, tmp_path / "engine.db")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'engine.db').as_posix()}")
    if d._engine is not None:
        d._engine.dispose()
    d._engine = d._SessionLocal = None
    limits.reset()
    yield d
    if d._engine is not None:
        d._engine.dispose()
    d._engine = d._SessionLocal = None


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    monkeypatch.setenv("CONTENTFTE_REVISE", "0")
    monkeypatch.setenv("CONTENTFTE_JUDGE", "0")      # the judge is a second model call; its own tests switch it on
    monkeypatch.setenv("OWN_LINK_CHECK", "off")      # lib/own_links.py asks the site which pages exist
    # The engine now fails closed when SDK_MASTER_KEY is unset (plan SEC-02);
    # the suite's keyless TestClients opt in the same way a developer would.
    # tests/test_engine_auth.py clears this to prove the closed default.
    monkeypatch.setenv("SDK_ALLOW_UNAUTHENTICATED", "1")
    # No background scheduler passes inside app lifespans during tests (lib/scheduler_loop.py).
    monkeypatch.setenv("SCHEDULER_INTERVAL_MINUTES", "0")
    if os.environ.get(_LIVE) not in _LIVE_ON:
        for key in _GUARDED:
            monkeypatch.delenv(key, raising=False)
        # Keep the JEV category judge offline: make the Decision API call
        # raise, so the REAL jev_classify_category falls back to
        # action=propose_new (-> _jev_judge returns None -> the deterministic
        # propose-new lane). Stubbing at the call_jev_sync layer (not the
        # tool) keeps the tool's own logic — choice criteria, the
        # none-of-these escape, action mapping — fully exercised. Tests that
        # need specific JEV responses override call_jev_sync themselves.
        # OPENROUTER_API_KEY itself must stay untouched — the agent modules
        # read it at import time (tools/tools.py load_dotenv).
        try:
            import lib.jev_tools as _jev_tools

            def _offline_jev(*a, **k):
                raise RuntimeError("offline test guard: no Decision API calls")

            monkeypatch.setattr(_jev_tools, "call_jev_sync", _offline_jev)
        except Exception:  # noqa: BLE001 — import fails -> tool falls back
            pass
    yield
