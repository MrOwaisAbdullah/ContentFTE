"""seo-pack alignment C1-C9: engine enforcement targeted tests.

C3 programmatic unique data + publishing-rate cap
C4 honest dateModified (freshness evidence warning)
C5 listicle/comparison disclosure block
C6 title length + keyword-position warnings
C7 real author/evidence/voice in the writer prompt (no invented credentials)
C8 image alt text + dimensions (staging, publish, schema, custom site, Sanity)
C9 in-place refresh default + accurate dateModified/IndexNow wording
"""
from __future__ import annotations

import asyncio
import base64
import types

import pytest

FULL_SUBS = {k: 85 for k in ("accuracy", "depth", "seo", "voice", "originality", "citability")}
PLAIN = "A survey of developers found strong adoption of agents in production."
PLAIN_BODY = ("A useful guide to choosing tools and planning client follow ups. "
              "Teams compare options by workflow fit and support quality. ") * 8


def _meta(**kw):
    base = {"generation": {"checks": {"words": {"pass": True}, "tldr": {"pass": True}}},
            "scores": {"overall": 95, "sub_scores": dict(FULL_SUBS)}}
    base.update(kw)
    return base


def _png_header(width: int, height: int) -> bytes:
    return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR"
            + width.to_bytes(4, "big") + height.to_bytes(4, "big")
            + b"\x08\x06\x00\x00\x00")


def _jpeg_header(width: int, height: int) -> bytes:
    return (b"\xff\xd8\xff\xc0" + (17).to_bytes(2, "big") + b"\x08"
            + height.to_bytes(2, "big") + width.to_bytes(2, "big") + b"\x03" + b"\x00" * 9)


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'pack.db').as_posix()}")
    monkeypatch.delenv("QUALITY_GATE_ENFORCE", raising=False)
    monkeypatch.delenv("QUALITY_GATE_CHECK_LINKS", raising=False)
    monkeypatch.delenv("EXPERIENCE_GATE", raising=False)
    monkeypatch.delenv("REFRESH_POLICY", raising=False)
    import lib.db as db
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None
    from sdk import service
    service.init()
    yield service
    if db._engine is not None:
        db._engine.dispose()
    db._engine = None
    db._SessionLocal = None


def _drafted(svc, site_slug, *, keyword="test topic kw", content=PLAIN,
             meta_extra=None, title="Test Title"):
    from lib.db import Article, get_session
    svc.upsert_site(site_slug, name="Test Site", site_type="custom",
                    base_url="https://" + site_slug.replace("_", "-") + ".test")
    aid = svc.submit_article(site_slug, keyword=keyword)["id"]
    s = get_session()
    try:
        row = s.get(Article, aid)
        row.content_md = content
        row.title = title
        meta = dict(row.meta or {})
        meta.update(meta_extra or {})
        row.meta = meta
        row.status = "drafted"
        s.commit()
    finally:
        s.close()
    return aid


def _ready(svc, site_slug, *, keyword, content, meta_extra=None):
    aid = _drafted(svc, site_slug, keyword=keyword, content=content,
                   meta_extra=meta_extra, title=keyword.title())
    from lib.db import Article, get_session
    s = get_session()
    try:
        s.get(Article, aid).status = "approved"
        s.commit()
    finally:
        s.close()
    return aid


# --------------------------------------------------------------------------- C3
def test_c3_programmatic_gate_requires_unique_data():
    from lib import programmatic
    from lib.quality_gate import assess

    assert programmatic.is_programmatic({"page_type": "location"}) is True
    assert programmatic.is_programmatic({"brief": {"programmatic": True}}) is True
    assert programmatic.is_programmatic({"page_type": "article"}) is False

    g = assess(content_md=PLAIN, meta=_meta(page_type="location"),
               title="Crm for Agencies", keyword="crm for agencies", check_links=False)
    assert g["pass"] is False
    assert any(b.startswith("programmatic:") for b in g["blocking"])
    assert g["checks"]["programmatic"]["unique_data"] is False

    g2 = assess(content_md=PLAIN,
                meta=_meta(page_type="location",
                           unique_data="We surveyed 18 local moving companies on price and availability."),
                title="Crm for Agencies", keyword="crm for agencies", check_links=False)
    assert g2["pass"] is True and g2["checks"]["programmatic"]["unique_data"] is True
    # a non-programmatic page needs no unique_data field
    g3 = assess(content_md=PLAIN, meta=_meta(), title="Crm for Agencies",
                keyword="crm for agencies", check_links=False)
    assert g3["pass"] is True and "programmatic" not in g3["checks"]


def test_c3_publishing_rate_limits_and_violation():
    from lib import programmatic

    assert programmatic.publishing_rate_limits({}) == 0
    assert programmatic.publishing_rate_limits({"publishing_rate": {"max_per_day": 5}}) == 5
    assert programmatic.publishing_rate_limits({}, env={"PUBLISHING_MAX_PER_DAY": "7"}) == 7
    assert programmatic.publishing_rate_limits({}, programmatic=True) == 3
    assert programmatic.publishing_rate_limits(
        {"publishing_rate": {"programmatic_max_per_day": 2}}, programmatic=True) == 2

    assert programmatic.rate_violation({}, {"max_per_day": 2, "published_24h": 2})
    assert "publishing rate cap" in programmatic.rate_violation(
        {}, {"max_per_day": 2, "published_24h": 2})
    assert programmatic.rate_violation({}, {"max_per_day": 2, "published_24h": 1}) is None
    pv = programmatic.rate_violation({"page_type": "location"},
                                     {"programmatic_max_per_day": 1, "programmatic_24h": 1,
                                      "max_per_day": 0, "published_24h": 9})
    assert pv and "programmatic publishing cap" in pv


def test_c3_publish_enforces_rate_cap_and_force_overrides(svc):
    slug = "rate-site"
    svc.upsert_site(slug, name="Rate", site_type="custom", base_url="https://rate.test",
                    settings={"require_approval": False, "posting_frequency": "manual",
                              "publishing_rate": {"max_per_day": 1}})
    a1 = _ready(svc, slug, keyword="first topic", content=PLAIN_BODY + " First page details.")
    a2 = _ready(svc, slug, keyword="second topic", content=PLAIN_BODY + " Second page details.")
    assert svc.publish_article(a1, mode="draft")["status"] == "published"
    rate = svc.site_cadence(slug)["cadence"]["publishing_rate"]
    assert rate["published_24h"] == 1 and rate["max_per_day"] == 1

    blocked = svc.publish_article(a2, mode="draft")
    assert "error" in blocked and "publishing rate limit reached" in blocked["error"]
    assert svc.get_article(a2)["status"] == "approved"   # left untouched
    forced = svc.publish_article(a2, mode="draft", force=True)
    assert forced["status"] == "published"


# --------------------------------------------------------------------------- C4
def test_c4_bump_modified_only_on_substantive_change_and_gate_warns():
    from lib import freshness
    from lib.quality_gate import assess

    old = "Alpha beta gamma delta epsilon zeta eta theta iota kappa."
    assert freshness.bump_modified({}, old, old) == {}
    assert "modified_at" not in freshness.bump_modified({}, old, "Alpha  beta gamma delta epsilon zeta eta theta iota kappa.")
    new = "Completely different words about pipelines, routers, and reliability engineering."
    bumped = freshness.bump_modified({}, old, new)
    assert bumped["modified_at"] and bumped["modified_hash"] and bumped["modified_from_hash"]
    assert bumped["modified_change_ratio"] >= freshness.MIN_CHANGE_RATIO
    assert freshness.modified_evidence(bumped, new) == {"flagged": False, "reasons": []}

    bare = {"modified_at": "2026-01-01T00:00:00+00:00"}
    ev = freshness.modified_evidence(bare, new)
    assert ev["flagged"] is True and any("no content-diff evidence" in r for r in ev["reasons"])
    assert freshness.date_change_without_diff(bare, new) is True

    g = assess(content_md=PLAIN, meta=_meta(**bare), check_links=False)
    assert g["pass"] is True
    assert any(w.startswith("freshness:") for w in g["warnings"])
    assert g["checks"]["freshness"]["flagged"] is True

    g2 = assess(content_md=new, meta=_meta(**bumped), check_links=False)
    assert g2["pass"] is True
    assert not any(w.startswith("freshness:") for w in g2["warnings"])
    assert g2["checks"]["freshness"]["flagged"] is False


# --------------------------------------------------------------------------- C5
def test_c5_listicle_comparison_disclosure_blocks_then_passes():
    from lib import disclosure
    from lib.quality_gate import assess

    assert disclosure.page_kind(None, keyword="best crm for agencies") == "listicle"
    assert disclosure.page_kind(None, keyword="hubspot vs salesforce") == "comparison"
    assert disclosure.page_kind({"page_type": "comparison"}) == "comparison"
    assert disclosure.page_kind(None, keyword="crm for agencies") is None

    g = assess(content_md=PLAIN, meta=_meta(), title="Best CRM for Agencies",
               keyword="best crm for agencies", check_links=False)
    assert g["pass"] is False
    assert any(b.startswith("disclosure:") for b in g["blocking"])
    assert g["checks"]["disclosure"] == {"required": True, "pass": False, "page_kind": "listicle"}

    disclosed = PLAIN + ("\n\nDisclosure: We may earn a commission if you buy through "
                         "links on this page.")
    g2 = assess(content_md=disclosed, meta=_meta(), title="Best CRM for Agencies",
                keyword="best crm for agencies", check_links=False)
    assert g2["pass"] is True and g2["checks"]["disclosure"]["pass"] is True

    g3 = assess(content_md=PLAIN, meta=_meta(page_type="comparison"),
                title="CRM for Agencies", keyword="crm for agencies", check_links=False)
    assert g3["pass"] is False and any(b.startswith("disclosure:") for b in g3["blocking"])


def test_c5_service_approval_refuses_undisclosed_listicle_unless_forced(svc):
    slug = "disc-site"
    aid = _drafted(svc, slug, keyword="best crm for agencies", content=PLAIN,
                   title="Best CRM for Agencies")
    out = svc.approve_article(aid, True)
    assert out.get("code") == "gate_failed" and "disclosure:" in out["error"]
    assert svc.get_article(aid)["status"] == "drafted"
    forced = svc.approve_article(aid, True, force=True)
    assert forced["status"] == "approved"
    assert any(r.startswith("disclosure:") for r in forced["gate"]["overridden"])


# --------------------------------------------------------------------------- C6
def test_c6_title_length_and_keyword_position_warnings():
    from lib import aeo_lint
    from lib.quality_gate import assess

    long_title = "A Comprehensive Guide to Building a CRM Strategy for Growing Agencies"
    assert len(long_title) > 60
    ids = [f["id"] for f in aeo_lint.lint("Body text.", title=long_title, keyword="crm strategy")]
    assert "title_length" in ids and "title_keyword_position" in ids

    ok = [f["id"] for f in aeo_lint.lint("Body text.", title="CRM Guide for Agencies",
                                         keyword="CRM")]
    assert "title_length" not in ok and "title_keyword_position" not in ok

    missing = [f["id"] for f in aeo_lint.lint("Body text.", title="CRM Guide",
                                              keyword="salesforce")]
    assert "title_keyword_position" in missing

    g = assess(content_md=PLAIN, meta=_meta(), title=long_title,
               keyword="crm strategy", check_links=False)
    assert g["pass"] is True
    assert any(w.startswith("title_length:") for w in g["warnings"])
    assert any(w.startswith("title_keyword_position:") for w in g["warnings"])


# --------------------------------------------------------------------------- C7
def test_c7_payload_and_prompt_carry_only_real_author_evidence_voice():
    from lib import experience, generation

    ev_text = experience.owner_evidence_text({
        "owner_evidence": "$ gfr stats -> 412 calls, 3.1% retried, v2.4.0",
        "evidence": ["We benchmarked 12 routers over 30 days in production."],
        "first_hand": "too short",
        "original_data": {"note": "Collected 50 support tickets from real clients."},
    })
    assert any("412 calls" in t for t in ev_text)
    assert any("12 routers" in t for t in ev_text)
    assert any("50 support tickets" in t for t in ev_text)
    assert "too short" not in ev_text

    bare = generation.build_brief_payload(keyword="crm for agencies", intent="informational",
                                          brief_meta={})
    assert "author" not in bare and "owner_evidence" not in bare and "voice_notes" not in bare
    bare_prompt = generation.render_prompt(bare)
    assert "NO FIRST-HAND EVIDENCE WAS SUPPLIED" in bare_prompt and "Do NOT claim" in bare_prompt
    assert "AUTHOR / BYLINE" not in bare_prompt

    author = {"name": "Ada Lovelace", "job_title": "Research Lead",
              "url": "https://s.test/ada", "same_as": ["https://linkedin.test/ada"]}
    evidence = ["We tested 12 routers over 30 days with production traffic."]
    voice = ["Plain, direct, no hype."]
    rich = generation.build_brief_payload(keyword="crm for agencies", intent="informational",
                                          brief_meta={}, author=author,
                                          owner_evidence=evidence, voice_notes=voice)
    assert rich["author"]["name"] == "Ada Lovelace"
    assert rich["author"]["same_as"] == ["https://linkedin.test/ada"]
    assert rich["owner_evidence"] == evidence and rich["voice_notes"] == voice
    prompt = generation.render_prompt(rich)
    assert "AUTHOR / BYLINE" in prompt and "Ada Lovelace (Research Lead)" in prompt
    assert "FIRST-HAND EVIDENCE" in prompt and "We tested 12 routers" in prompt
    assert "Site voice note: Plain, direct, no hype." in prompt
    assert "NO FIRST-HAND EVIDENCE WAS SUPPLIED" not in prompt

    # an empty author name is omitted, never treated as configured
    no_name = generation.build_brief_payload(keyword="kw", brief_meta={}, author={"name": ""})
    assert "author" not in no_name and "NO FIRST-HAND EVIDENCE WAS SUPPLIED" in generation.render_prompt(no_name)


def test_c7_service_generation_wires_author_evidence_and_voice(svc, monkeypatch):
    slug = "c7-site"
    svc.upsert_site(slug, name="C7 Site", site_type="custom", base_url="https://c7.test",
                    settings={"identity": {"author": {
                        "name": "Ada Lovelace", "job_title": "Research Lead",
                        "url": "https://c7.test/ada"}}})
    aid = svc.submit_article(slug, keyword="workflow wiring kw")["id"]
    from lib.db import Article, get_session
    s = get_session()
    try:
        row = s.get(Article, aid)
        meta = dict(row.meta or {})
        meta["owner_evidence"] = "$ gfr stats -> 412 calls, 3.1% retried, v2.4.0"
        row.meta = meta
        s.commit()
    finally:
        s.close()

    seen_notes: list[dict] = []

    def fake_notes(topic="", site_slug=""):
        seen_notes.append({"topic": topic, "site_slug": site_slug})
        return {"entries": [
            {"kind": "voice", "title": "Tone note", "content": "Write plainly and cite commands."},
            {"kind": "coverage", "title": "Coverage", "content": "Must not be used as voice."},
        ]}

    monkeypatch.setattr(svc, "get_brain_notes", fake_notes)
    captured: list[dict] = []

    async def fake_generate(brief):
        captured.append(dict(brief))
        return {
            "status": "success", "Title": "Workflow Wiring",
            "Generated Content": ("> **TL;DR** - A short direct answer about workflow wiring. "
                                  + " ".join(["Answer text about workflows."] * 6)
                                  + "\n\n## How does wiring work?\n\n"
                                  + " ".join(["Steps explain the workflow clearly."] * 50)),
            "Summary": "A summary of workflow wiring.", "FAQs": "[]", "Quality Score": "93",
        }

    out = asyncio.run(svc.generate_content(aid, generate_fn=fake_generate))
    assert out["status"] == "drafted"
    brief = captured[0]
    assert brief["author"]["name"] == "Ada Lovelace" and brief["author"]["job_title"] == "Research Lead"
    assert brief["owner_evidence"] == ["$ gfr stats -> 412 calls, 3.1% retried, v2.4.0"]
    assert brief["voice_notes"] == ["Tone note: Write plainly and cite commands."]
    assert seen_notes and seen_notes[0]["site_slug"] == slug


# --------------------------------------------------------------------------- C8
def test_c8_dimensions_parse_from_headers():
    from lib import image_format

    assert image_format.dimensions_from_bytes(_png_header(1200, 630)) == {"width": 1200, "height": 630}
    assert image_format.dimensions_from_bytes(_jpeg_header(800, 450)) == {"width": 800, "height": 450}
    gif = b"GIF89a" + (320).to_bytes(2, "little") + (240).to_bytes(2, "little") + b"\x00" * 4
    assert image_format.dimensions_from_bytes(gif) == {"width": 320, "height": 240}
    webp = (b"RIFF" + (22).to_bytes(4, "little") + b"WEBP" + b"VP8X"
            + b"\x0a\x00\x00\x00" + b"\x00\x00\x00\x00"
            + (1199).to_bytes(3, "little") + (629).to_bytes(3, "little"))
    assert len(webp) == 30
    assert image_format.dimensions_from_bytes(webp) == {"width": 1200, "height": 630}
    assert image_format.dimensions_from_bytes(b"not an image") is None
    assert image_format.dimensions_from_bytes(b"") is None


def test_c8_staging_records_alt_and_image_dimensions(svc, monkeypatch, tmp_path):
    import tools.tools as tools_mod

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fake-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("IMAGE_STAGING_DIR", str(tmp_path))
    featured_src = tmp_path / "gen_featured.png"
    featured_src.write_bytes(_png_header(1200, 630))
    inpost_src = tmp_path / "gen_inpost.jpg"
    inpost_src.write_bytes(_jpeg_header(800, 450))

    monkeypatch.setattr(tools_mod, "_generate_image", lambda **kw: {
        "image_url": str(featured_src), "alt_text": "Staged alt", "cost_usd": 0.001})
    monkeypatch.setattr(tools_mod, "_select_inpost_image", lambda **kw: {
        "image_url": str(inpost_src), "alt_text": "Inline alt", "cost_usd": 0.001})

    body = ("# Image Guide\n\n## What is the first section?\n\n"
            + "Section text explaining the first step. " * 10
            + "\n\n## How do you pick the second section?\n\n"
            + "More section text with practical detail. " * 10)
    slug = "img-site"
    svc.upsert_site(slug, name="Img", site_type="custom", base_url="https://img.test")
    aid = svc.submit_article(slug, keyword="image staging kw")["id"]
    from lib.db import Article, get_session
    s = get_session()
    try:
        row = s.get(Article, aid)
        row.title = "Image Guide"
        row.content_md = body
        row.meta = {**(row.meta or {}), "keyword": "image staging kw"}
        s.commit()
    finally:
        s.close()

    out = svc.stage_images(aid)
    assert out["images"] >= 1
    s = get_session()
    try:
        rows = s.get(Article, aid).meta["images"]
    finally:
        s.close()
    feat = next(r for r in rows if r["slot"] == "featured")
    assert feat["alt"] == "Staged alt"
    assert (feat["width"], feat["height"]) == (1200, 630)
    inpost = next(r for r in rows if r["slot"] == "inpost")
    assert inpost["alt"] and (inpost["width"], inpost["height"]) == (800, 450)


def test_c8_publish_refuses_missing_alt_and_warns_missing_dimensions(svc):
    slug = "pub-alt-site"
    svc.upsert_site(slug, name="Alt", site_type="custom", base_url="https://alt.test",
                    settings={"require_approval": False, "posting_frequency": "manual"})
    aid = _ready(svc, slug, keyword="image publish kw", content=PLAIN_BODY,
                 meta_extra={"images": [{"slot": "featured", "url": "https://cdn.test/x.jpg",
                                         "width": 1200, "height": 630}]})
    refused = svc.publish_article(aid, mode="draft")
    assert "error" in refused and "missing alt text" in refused["error"]
    assert svc.get_article(aid)["status"] == "approved"

    from lib.db import Article, get_session
    s = get_session()
    try:
        row = s.get(Article, aid)
        meta = dict(row.meta or {})
        meta["images"] = [{"slot": "featured", "url": "https://cdn.test/x.jpg",
                           "alt": "Hero image alt"}]
        row.meta = meta
        s.commit()
    finally:
        s.close()

    pub = svc.publish_article(aid, mode="draft")
    assert pub["status"] == "published"
    assert any("width/height" in w or "layout shift" in w for w in pub.get("warnings", []))


def test_c8_schema_extra_prefers_featured_remote_and_records_dimensions():
    from sdk.service_core import _schema_extra

    art = types.SimpleNamespace(
        site=types.SimpleNamespace(
            settings={"identity": {"author": {"name": "Ada", "url": "https://s.test/ada"},
                                   "publisher": {"name": "Site", "url": "https://s.test"}}},
            name="Site", base_url="https://s.test"),
        content_md="one two three")
    meta = {"images": [
        {"slot": "inpost", "url": "https://cdn.test/inline.jpg", "alt": "inline"},
        {"slot": "featured", "url": "https://cdn.test/hero.jpg", "alt": "hero alt",
         "width": 1200, "height": 630},
    ]}
    out = _schema_extra(art, meta, {"keyword": "kw", "description": "A description."})
    assert out["image"] == {"url": "https://cdn.test/hero.jpg", "caption": "hero alt",
                            "width": 1200, "height": 630}
    assert out["author"]["name"] == "Ada" and out["author"]["url"] == "https://s.test/ada"
    assert out["word_count"] == 3


def test_c8_custom_site_og_carries_image_dimensions():
    from lib import custom_site

    p = custom_site.build_delivery_payload(
        title="T", markdown="x", slug="t", url="https://s.test/t",
        featured_image={"url": "https://cdn.test/h.jpg", "alt": "hero",
                        "width": 1200, "height": 630})
    assert p["og"]["image"] == "https://cdn.test/h.jpg"
    assert p["og"]["image_width"] == 1200 and p["og"]["image_height"] == 630
    p2 = custom_site.build_delivery_payload(
        title="T", markdown="x", slug="t", url="https://s.test/t",
        featured_image={"url": "https://cdn.test/h.jpg", "alt": "hero"})
    assert "image_width" not in p2["og"] and "image_height" not in p2["og"]


def test_c8_sanity_upload_image_returns_dimensions_and_alt(monkeypatch, tmp_path):
    import lib.sanity_adapter as sa

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
        "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
    path = tmp_path / "pixel.png"
    path.write_bytes(png)

    class Resp:
        status_code = 200
        text = ""
        headers = {}

        def json(self):
            return {"document": {"_id": "image-1", "url": "https://cdn.test/pixel.png",
                                 "originalFilename": "pixel.png"}}

    monkeypatch.setattr(sa.requests, "post", lambda *a, **k: Resp())
    ad = sa.SanityAdapter(project_id="proj", dataset="production", token="tok")
    out = ad.upload_image(str(path), alt_text="A single pixel")
    assert out["success"] is True and out["asset_id"] == "image-1"
    assert (out["width"], out["height"]) == (1, 1)
    assert out["alt_text"] == "A single pixel"
    assert out["metadata"] == {"dimensions": {"width": 1, "height": 1},
                               "alt_text": "A single pixel"}


def test_c8_sanity_post_blog_uses_and_preserves_main_image_alt(monkeypatch, tmp_path):
    import lib.sanity_adapter as sa

    path = tmp_path / "featured.png"
    path.write_bytes(_png_header(1200, 630))
    ad = sa.SanityAdapter(project_id="proj", dataset="production", token="tok")
    ad.ensure_document_exists = lambda *a, **k: True
    ad.resolve_categories_to_refs = lambda cats: []
    ad._markdown_to_processed_blocks = lambda content: [{"_type": "block", "_key": "b1"}]
    uploads: list[dict] = []

    def fake_upload(image_path, max_retries=3, alt_text=None):
        uploads.append({"path": image_path, "alt_text": alt_text})
        return {"success": True, "asset_id": "image-9", "url": "https://cdn.test/f.png",
                "metadata": {"dimensions": {"width": 1200, "height": 630},
                             "alt_text": alt_text}}

    ad.upload_image = fake_upload
    captured: list[dict] = []
    ad.upsert_post_document = lambda doc: (captured.append(doc)
                                           or {"success": True, "document_id": doc["_id"]})
    ad._existing_main_alt = lambda slug: "Preserved Studio alt"

    out = ad.post_blog(title="Post Title", summary="Summary", content="Body",
                       categories=[], local_image_path=str(path), slug="post-title",
                       alt_text="", faqs=[])
    assert out["status"] == "success"
    assert uploads[0]["alt_text"] == ""
    assert captured[0]["mainImage"]["alt"] == "Preserved Studio alt"
    assert out["image_metadata"]["dimensions"] == {"width": 1200, "height": 630}

    captured.clear()
    out2 = ad.post_blog(title="Post Title", summary="Summary", content="Body",
                        categories=[], local_image_path=str(path), slug="post-title",
                        alt_text="Descriptive alt", faqs=[])
    assert out2["status"] == "success"
    assert uploads[1]["alt_text"] == "Descriptive alt"
    assert captured[0]["mainImage"]["alt"] == "Descriptive alt"


# --------------------------------------------------------------------------- C9
def test_c9_in_place_refresh_default_and_honest_date_wording(monkeypatch):
    from lib import decay

    monkeypatch.delenv("REFRESH_POLICY", raising=False)
    assert decay.refresh_policy() == "in_place"
    assert decay.classify_refresh(0.60) == decay.MINOR
    assert decay.classify_refresh(0.10, intent_shift=True) == decay.MAJOR
    monkeypatch.setenv("REFRESH_POLICY", "escalate")
    assert decay.classify_refresh(0.60) == decay.MAJOR

    minor_actions = decay.REFRESH_ACTIONS[decay.MINOR]
    assert all("301" not in a and "NEW URL" not in a for a in minor_actions)
    assert any("only after a substantive change" in a for a in minor_actions)
    assert any("not Google" in a for a in minor_actions)
    major_actions = decay.REFRESH_ACTIONS[decay.MAJOR]
    assert any("301" in a for a in major_actions)
    assert any("only for a structural intent shift" in a for a in major_actions)
    assert any("not Google" in a for a in major_actions)
    assert any("only after a substantive change" in a or "After a substantive content change" in a
               for a in major_actions)

    minor = decay.build_refresh_brief("/blog/x", "X", "kw", 0.35, decay.MINOR)
    assert any("Keep the same URL" in r for r in minor["required_changes"])
    assert all("301" not in a for a in minor["actions"])
    major = decay.build_refresh_brief("/blog/x", "X", "kw", 0.6, decay.MAJOR)
    assert any("301" in r and "intent shift" in r for r in major["required_changes"])
    assert any("not Google" in a for a in major["actions"])
