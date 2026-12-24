"""Setting up a site that is not WordPress: what counts as connected, and the test message to its address."""
import pytest

from lib import custom_site


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 't.db'}")
    monkeypatch.delenv("SITE_PUBLISH_WEBHOOK", raising=False)
    for name in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PEXELS_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    import lib.db as d
    monkeypatch.setattr(d, "_engine", None)
    monkeypatch.setattr(d, "_SessionLocal", None)
    d.init_db()
    s = d.get_session()
    s.add(d.Site(slug="own", name="Own", site_type="custom", base_url="https://own.test", settings={}))
    s.commit()
    s.close()
    return d


def _settings(db, **settings):
    s = db.get_session()
    s.query(db.Site).filter_by(slug="own").one().settings = settings
    s.commit()
    s.close()


def _connected():
    from sdk import service
    return next(x["done"] for x in service.site_setup("own")["steps"] if x["key"] == "connect")


def test_an_address_alone_does_not_connect_a_custom_site(db):
    from sdk import keys
    assert _connected() is False                     # posts would go nowhere
    _settings(db, delivery={"webhook_url": "https://own.test/hook"})
    assert _connected() is True
    _settings(db)
    made = keys.create_site_key("own", label="site", scopes=["read"])
    assert _connected() is True
    keys.revoke_site_key("own", made["id"])
    assert _connected() is False


def test_a_custom_site_that_already_publishes_counts_as_connected(db):
    s = db.get_session()
    site = s.query(db.Site).filter_by(slug="own").one()
    s.add(db.Article(site_id=site.id, title="T", slug="t", status="published", content_md="x"))
    s.commit()
    s.close()
    assert _connected() is True


def test_setup_says_which_picture_services_are_connected(db, monkeypatch):
    from sdk import service
    assert service.site_setup("own")["pictures"] == {"ai": False, "account": False, "token": False, "stock": False}
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    assert service.site_setup("own")["pictures"]["ai"] is False, "the token needs its account id"
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setenv("PEXELS_API_KEY", "p")
    assert service.site_setup("own")["pictures"] == {"ai": True, "account": True, "token": True, "stock": True}


@pytest.fixture()
def sent(monkeypatch):
    calls = []

    def post(url, data=None, headers=None, **kw):
        calls.append({"url": url, "body": data, "headers": headers})
        return type("R", (), {"status_code": post.status})()

    post.status = 200
    monkeypatch.setattr(custom_site.requests, "post", post)
    monkeypatch.setattr("sdk.service_publishing.check_url", lambda url: url)
    calls.append(post)
    return calls


def test_the_test_message_is_signed_and_marked_as_a_test(db, sent):
    from sdk import service
    out = service.test_delivery("own", "https://own.test/hook", "s3cret")
    assert out["ok"] is True
    call = sent[1]
    assert b'"event":"test"' in call["body"]
    assert custom_site.verify_signature("s3cret", call["body"], call["headers"][custom_site.SIGNATURE_HEADER])


def test_the_saved_secret_is_never_used_for_another_address(db, sent):
    from sdk import service
    _settings(db, delivery={"webhook_url": "https://own.test/hook", "secret": "saved"})
    service.test_delivery("own", "https://elsewhere.test/hook")
    assert custom_site.SIGNATURE_HEADER not in sent[1]["headers"]
    service.test_delivery("own")
    assert sent[2]["url"] == "https://own.test/hook" and custom_site.SIGNATURE_HEADER in sent[2]["headers"]


def test_problems_are_explained_in_plain_words(db, sent, monkeypatch):
    from lib.safe_fetch import UnsafeURL
    from sdk import service
    say = lambda url="https://own.test/hook": service.test_delivery("own", url)["error"]   # noqa: E731
    assert "Enter the address" in say("")
    assert "https://" in say("http://own.test/hook")
    sent[0].status = 404
    assert "no page that accepts posts" in say()
    sent[0].status = 401
    assert "same secret" in say()

    def refuse(url):
        raise UnsafeURL("private")
    monkeypatch.setattr("sdk.service_publishing.check_url", refuse)
    assert "public internet" in say("https://10.0.0.1/hook")
    assert "error" in service.test_delivery("nope", "https://own.test/hook")


def test_the_stock_photo_key_can_be_saved_in_the_console(db, monkeypatch):
    import os

    from lib import platform_settings as ps
    ps.save({"PEXELS_API_KEY": "px"}, [])
    assert os.environ.get("PEXELS_API_KEY") == "px"
    assert ps.view()["fields"]["PEXELS_API_KEY"]["set"] is True
    ps.save({}, ["PEXELS_API_KEY"])
    assert not os.environ.get("PEXELS_API_KEY")
