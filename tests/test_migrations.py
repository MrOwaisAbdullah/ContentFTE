"""ENG-15 / OPS-01: Alembic is wired to the engine's models and database URL."""
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _alembic(db_url, *args):
    import os
    env = {**os.environ, "DATABASE_URL": db_url}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True,
                          timeout=120)


def _tables(path):
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    finally:
        con.close()


def test_upgrade_head_builds_every_table_on_an_empty_database(tmp_path):
    db = tmp_path / "fresh.db"
    out = _alembic(f"sqlite:///{db.as_posix()}", "upgrade", "head")
    assert out.returncode == 0, out.stderr[-500:]
    tables = _tables(db)
    assert {"sites", "articles", "api_keys", "leases", "idempotency_records", "alembic_version"} <= tables
    # 0005: console accounts live in the engine database.
    assert {"console_users", "auth_tokens", "login_events"} <= tables


def test_an_existing_database_can_be_stamped_without_touching_its_data(tmp_path):
    import os
    import lib.db as db_mod
    db = tmp_path / "existing.db"
    url = f"sqlite:///{db.as_posix()}"
    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    if db_mod._engine is not None:
        db_mod._engine.dispose()
    db_mod._engine = None
    db_mod._SessionLocal = None
    try:
        db_mod.init_db()                                           # what the engine does today
        s = db_mod.get_session()
        s.add(db_mod.Site(slug="keepme", name="K"))
        s.commit()
        s.close()
    finally:
        db_mod._engine.dispose()
        db_mod._engine = None
        db_mod._SessionLocal = None
        if old is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old
    assert _alembic(url, "stamp", "0001").returncode == 0
    assert _alembic(url, "upgrade", "head").returncode == 0        # no-op: tables already exist
    cur = _alembic(url, "current")
    assert "0007" in (cur.stdout + cur.stderr)                        # upgrade head moved it from the stamped 0001
    con = sqlite3.connect(db)
    assert con.execute("select slug from sites").fetchall() == [("keepme",)]
    con.close()


def test_console_account_tables_are_a_no_op_when_they_already_exist(tmp_path):
    """0005 only creates missing tables, so a database that `init_db()` already prepared upgrades cleanly."""
    import os
    import lib.db as db_mod

    db = tmp_path / "accounts.db"
    url = f"sqlite:///{db.as_posix()}"
    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    if db_mod._engine is not None:
        db_mod._engine.dispose()
    db_mod._engine = None
    db_mod._SessionLocal = None
    try:
        db_mod.init_db()
        s = db_mod.get_session()
        s.add(db_mod.ConsoleUser(name="someone", role="owner", password_hash="x"))
        s.commit()
        s.close()
    finally:
        db_mod._engine.dispose()
        db_mod._engine = None
        db_mod._SessionLocal = None
        if old is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old
    assert _alembic(url, "stamp", "0004").returncode == 0
    assert _alembic(url, "upgrade", "head").returncode == 0
    assert _alembic(url, "upgrade", "head").returncode == 0          # re-running 0005 changes nothing
    con = sqlite3.connect(db)
    try:
        assert {"console_users", "auth_tokens", "login_events"} <= _tables(db)
        assert con.execute("select name from console_users").fetchall() == [("someone",)]
    finally:
        con.close()


def test_the_baseline_refuses_to_downgrade(tmp_path):
    db = tmp_path / "d.db"
    url = f"sqlite:///{db.as_posix()}"
    assert _alembic(url, "upgrade", "head").returncode == 0
    assert _alembic(url, "downgrade", "base").returncode != 0
    assert "sites" in _tables(db)                                   # nothing was dropped


def test_an_old_database_gets_the_unique_article_index_and_a_database_with_duplicates_is_refused_not_edited(tmp_path):
    import os
    import lib.db as db_mod

    def old_db(name, dupes):
        path = tmp_path / name
        url = f"sqlite:///{path.as_posix()}"
        old = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = url
        db_mod._engine = None
        db_mod._SessionLocal = None
        try:
            db_mod.init_db()
            con = sqlite3.connect(path)
            con.execute("drop index if exists uq_articles_site_keyword")          # what a pre-0002 database looks like
            con.commit()
            con.close()
            s = db_mod.get_session()
            site = db_mod.Site(slug="x", name="X")
            s.add(site)
            s.commit()
            kw = db_mod.KeywordLedger(site_id=site.id, keyword="k")
            s.add(kw)
            s.commit()
            for i in range(2 if dupes else 1):
                s.add(db_mod.Article(site_id=site.id, keyword_id=kw.id, title=f"a{i}"))
            s.commit()
            s.close()
        finally:
            db_mod._engine.dispose()
            db_mod._engine = None
            db_mod._SessionLocal = None
            if old is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = old
        return url, path

    url, path = old_db("clean.db", dupes=False)
    assert _alembic(url, "stamp", "0001").returncode == 0
    assert _alembic(url, "upgrade", "head").returncode == 0
    con = sqlite3.connect(path)
    assert ("uq_articles_site_keyword",) in con.execute(
        "select name from sqlite_master where type='index' and name='uq_articles_site_keyword'").fetchall()
    con.close()

    url2, path2 = old_db("dupes.db", dupes=True)
    assert _alembic(url2, "stamp", "0001").returncode == 0
    out = _alembic(url2, "upgrade", "head")
    assert out.returncode != 0 and "more than one article" in (out.stderr + out.stdout)
    con = sqlite3.connect(path2)
    assert con.execute("select count(*) from articles").fetchone()[0] == 2            # nothing was deleted
    con.close()


def test_a_pre_baseline_database_gets_its_missing_columns_and_keeps_its_rows(tmp_path):
    """0004: a database created before the baseline lacked articles.scores/cost_usd/content_html and
    keyword_ledger.cluster_id/target_url; stamping 0001 hid that and every article query failed."""
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    assert _alembic(url, "upgrade", "head").returncode == 0
    con = sqlite3.connect(tmp_path / "old.db")
    try:
        con.execute("INSERT INTO sites (id, slug, name, site_type, base_url, api_key, settings, created_at) "
                    "VALUES (1, 's', 'S', 'custom', '', '', '{}', '2026-01-01')")
        con.execute("INSERT INTO articles (id, site_id, title, slug, status, content_md, meta, created_at, scores, "
                    "cost_usd, content_html) VALUES (1, 1, 'T', 't', 'drafted', 'body', '{}', '2026-01-01', '{}', 0, '')")
        for table, col in (("articles", "scores"), ("articles", "cost_usd"), ("articles", "content_html"),
                           ("keyword_ledger", "cluster_id"), ("keyword_ledger", "target_url")):
            con.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
        con.execute("UPDATE alembic_version SET version_num = '0003'")
        con.commit()
    finally:
        con.close()
    out = _alembic(url, "upgrade", "head")
    assert out.returncode == 0, out.stderr[-500:]
    con = sqlite3.connect(tmp_path / "old.db")
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(articles)")}
        assert {"scores", "cost_usd", "content_html"} <= cols
        assert {"cluster_id", "target_url"} <= {r[1] for r in con.execute("PRAGMA table_info(keyword_ledger)")}
        assert con.execute("SELECT title, content_md FROM articles WHERE id = 1").fetchone() == ("T", "body")
    finally:
        con.close()
    assert _alembic(url, "upgrade", "head").returncode == 0          # idempotent


def test_the_assistant_tables_come_and_go_without_touching_anything_else(tmp_path):
    """0006 up, again, down and up: the four tables only, and the columns the models expect."""
    from lib.db import Base
    db = tmp_path / "assistant.db"
    url, new = f"sqlite:///{db.as_posix()}", {"assistant_keys", "assistant_clients", "assistant_tokens", "engine_jobs"}
    assert _alembic(url, "upgrade", "0005").returncode == 0
    # The first revision builds today's models, so an older database is one without the new tables.
    con = sqlite3.connect(db)
    for name in sorted(new, key=lambda n: n != "assistant_tokens"):
        con.execute(f"drop table if exists {name}")
    con.execute("INSERT INTO sites (id, slug, name, site_type, base_url, api_key, settings, created_at) "
                "VALUES (1, 's', 'S', 'custom', '', '', '{}', '2026-01-01')")
    con.commit()
    con.close()
    before = _tables(db)
    assert not new & before
    assert _alembic(url, "upgrade", "head").returncode == 0
    assert _tables(db) - before == new
    con = sqlite3.connect(db)
    for name in new:
        assert {r[1] for r in con.execute(f"PRAGMA table_info({name})")} == {c.name for c in Base.metadata.tables[name].columns}, name
    con.close()
    assert _alembic(url, "downgrade", "0005").returncode == 0
    assert _tables(db) == before
    con = sqlite3.connect(db)
    assert con.execute("select slug from sites").fetchall() == [("s",)]
    con.close()


def test_costs_may_lose_their_article_and_no_row_is_thrown_away(tmp_path):
    """0007: an old database gets the optional link; going back never deletes a cost."""
    db = tmp_path / "costs.db"
    url = f"sqlite:///{db.as_posix()}"
    assert _alembic(url, "upgrade", "0006").returncode == 0

    def column():
        con = sqlite3.connect(db)
        try:
            return next(r for r in con.execute("PRAGMA table_info(cost_ledger)") if r[1] == "article_id")[3]
        finally:
            con.close()

    con = sqlite3.connect(db)                                          # the first revision builds today's model: make it old
    sql = con.execute("select sql from sqlite_master where name='cost_ledger'").fetchone()[0]
    con.executescript("drop table cost_ledger;" + sql.replace("article_id INTEGER,", "article_id INTEGER NOT NULL,"))
    con.execute("INSERT INTO cost_ledger (id, article_id, kind, amount_usd, detail, created_at) VALUES (1, 7, 'llm', 1.5, '{}', '2026-01-01')")
    con.commit()
    con.close()
    assert column() == 1
    assert _alembic(url, "upgrade", "head").returncode == 0 and column() == 0
    con = sqlite3.connect(db)
    con.execute("UPDATE cost_ledger SET article_id = NULL")
    con.commit()
    con.close()
    assert _alembic(url, "downgrade", "0006").returncode == 0 and column() == 0
    con = sqlite3.connect(db)
    assert con.execute("select amount_usd, article_id from cost_ledger").fetchall() == [(1.5, None)]
    con.execute("UPDATE cost_ledger SET article_id = 7")
    con.commit()
    con.close()
    assert _alembic(url, "upgrade", "head").returncode == 0 and _alembic(url, "downgrade", "0006").returncode == 0 and column() == 1
