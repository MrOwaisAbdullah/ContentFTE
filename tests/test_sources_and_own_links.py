"""A published article must not name sources its writer made up, nor link to pages of the site that do not exist."""
from __future__ import annotations

import asyncio
import json

import pytest

from lib import citations, content_rules, generation, own_links, quality_gate, web_research
from lib.factcheck import extract_claims

# What a writer without research returned for a real brief (organisations and home pages kept, text shortened).
INVENTED = """TL;DR: Confirm every order before you ship it.

## Why do parcels come back?

Buyers change their mind. See [your options](https://shop.test/blog/services/) and [our guide](https://shop.test/blog/nothing-here/).

## Bottom Line

Confirm first.

## Sources

- [E-commerce in Pakistan: Challenges and Opportunities](https://www.worldbank.org) (World Bank, 2023)
- [State of E-commerce in Pakistan](https://www.sbp.org.pk) (State Bank of Pakistan, 2024)
- [Logistics in Emerging Markets](https://www.mckinsey.com/) (McKinsey & Company, 2024)
"""


def test_a_year_in_the_source_list_or_in_an_address_is_not_a_claim():
    assert extract_claims(INVENTED) == []
    assert extract_claims("Read [the report](https://a.test/2024/05/report-17) first.") == []
    assert [c["claim"] for c in extract_claims("Returns fell 40% in [2024](https://a.test/x).")] == ["40%", "2024"]


def test_figures_after_the_source_list_are_still_checked():
    text = "## Sources\n\n- [A](https://a.test/x) (2023)\n\n## Results\n\nReturns fell 40%."
    assert [c["claim"] for c in extract_claims(text)] == ["40%"]


def test_sources_that_only_open_a_home_page_block_approval_once():
    out = quality_gate.assess(content_md=INVENTED, title="Reduce returns", keyword="reduce returns", check_links=False,
                              source_excerpts=["Topic: reduce returns"], rules=content_rules.settings_for({"content_rules": {"mode": "warn"}}))
    named = [b for b in out["blocking"] if b.startswith("citations: 3 source(s) only open a home page")]
    assert len(named) == 1 and "https://www.worldbank.org" in named[0]
    assert not any("not supported by the research" in b for b in out["blocking"])
    assert not any("worldbank" in w or "2023" in w for w in out["warnings"])       # the same point is not made twice


def test_a_real_page_is_a_source_and_a_home_page_in_the_text_is_fine():
    text = "Use [Shopify](https://www.shopify.com).\n\n## Sources\n\n- [Report](https://a.test/reports/cod)\n- A printed book, 2020\n"
    assert citations.home_page_sources(text) == []
    assert citations.drop_home_page_sources(text) == (text, [])


def test_invented_sources_are_taken_out_and_an_empty_list_goes_too():
    text, dropped = citations.drop_home_page_sources(INVENTED)
    assert len(dropped) == 3 and "Sources" not in text and text.rstrip().endswith("Confirm first.")
    kept, dropped = citations.drop_home_page_sources(INVENTED + "- [Report](https://a.test/reports/cod)\n")
    assert len(dropped) == 3 and "## Sources" in kept and "a.test/reports/cod" in kept and "worldbank" not in kept


def test_a_claim_already_reported_is_not_repeated_as_a_suggestion():
    out = quality_gate.assess(content_md="It costs Rs 500 and saves 40% of orders.", keyword="orders", check_links=False,
                              source_excerpts=["nothing useful"], rules={"mode": "warn"})
    assert any("'40%'" in b for b in out["blocking"])
    assert not any(w.startswith("source:") for w in out["warnings"])


# ---- links to the site's own pages
def test_own_links_are_corrected_or_unlinked():
    asked = []

    def find_missing(urls):
        asked.extend(urls)
        return [u for u in urls if "nothing-here" in u]
    text, removed = own_links.repair(INVENTED, ["https://shop.test/services/"], {"shop.test"}, "https://shop.test",
                                     find_missing=find_missing)
    assert "[your options](https://shop.test/services/)" in text       # right page, wrong folder
    assert "and our guide." in text and removed == ["https://shop.test/blog/nothing-here/"]
    assert asked == ["https://shop.test/blog/nothing-here/"]           # other people's sites are not asked


def test_relative_links_get_the_public_address_and_pictures_are_left_alone():
    text, removed = own_links.repair("![a](/x.png) [b](/about/) [c](https://other.test/x)", [], {"shop.test"},
                                     "https://shop.test", find_missing=lambda urls: [])
    assert text == "![a](/x.png) [b](https://shop.test/about/) [c](https://other.test/x)" and removed == []


def test_only_a_clear_not_found_counts_as_missing(monkeypatch):
    monkeypatch.setenv("OWN_LINK_CHECK", "1")
    answers = {"https://s.test/a": (False, 404), "https://s.test/b": (False, None), "https://s.test/c": (False, 403),
               "https://s.test/d": (True, 200)}
    monkeypatch.setattr(own_links, "_status", lambda u: answers[u])
    assert own_links.missing(answers) == ["https://s.test/a"]


def test_wordpress_links_move_to_the_address_visitors_use(monkeypatch):
    from sdk.service_publishing import _public_address
    monkeypatch.setenv("OWN_LINK_CHECK", "1")
    monkeypatch.setattr(own_links, "_status", lambda u: (u == "https://shop.test/blog/post", 200 if u == "https://shop.test/blog/post" else 404))
    links = [{"title": "P", "url": "https://cms.shop.test/post/"}, {"title": "Q", "url": "https://cms.shop.test/gone/"}]
    assert _public_address(links, "https://shop.test", "https://cms.shop.test") == [{"title": "P", "url": "https://shop.test/blog/post"}]
    assert _public_address(links, "https://cms.shop.test", "https://cms.shop.test") == links


# ---- research before writing
def test_search_results_that_cannot_be_cited_are_left_out():
    page = lambda url, text="text": {"url": url, "title": "T", "content": text}     # noqa: E731
    got = web_research.usable([page("https://a.test/report"), page("https://a.test/report"), page("https://www.b.test/"),
                               page("https://www.reddit.com/r/x/1"), page("https://shop.test/own"), page("https://c.test/x", ""), "bad"],
                              {"shop.test"})
    assert [r["url"] for r in got] == ["https://a.test/report"]


def test_no_search_key_is_a_state_and_not_an_error():
    assert asyncio.run(web_research.find("returns")) == {"state": "off", "results": []}


def test_the_writer_is_told_to_name_no_sources_when_there_are_none():
    bare = generation.render_prompt(generation.build_brief_payload(keyword="returns"))
    assert "NO `## Sources` section" in bare and "name none from memory" in bare
    brief = {**generation.build_brief_payload(keyword="returns"), "sources": [{"title": "R", "url": "https://a.test/r"}],
             "web_research": [{"title": "R", "url": "https://a.test/r", "content": "Returns fell 12%."}], "missing_pages": ["https://s.test/x"]}
    full = generation.render_prompt(brief)
    assert "`## Sources` as the LAST section" in full and "<<<PAGE https://a.test/r" in full
    assert full.count("Returns fell 12%.") == 1 and "do NOT link them: https://s.test/x" in full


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
    s.add(d.Site(slug="shop", name="Shop", site_type="custom", base_url="https://shop.test", settings={}))
    s.commit()
    s.close()
    return d


def _write(monkeypatch, text, found=None):
    from sdk import service
    seen = []

    async def writer(brief):
        seen.append(brief)
        return json.dumps({"status": "success", "Title": "Reduce returns", "Generated Content": text, "Summary": "Short.",
                           "FAQs": "[]", "Quality Score": "95"})

    async def find(topic, own_hosts=()):
        return found or {"state": "off", "results": []}
    monkeypatch.setattr(service, "_default_generate", writer)
    monkeypatch.setattr(web_research, "find", find)
    aid = service.submit_article("shop", keyword="reduce returns", create_site=False,
                                 brief={"operator_brief": "Internal links:\n/services/"})["id"]
    out = asyncio.run(service.generate_content(aid))
    assert "error" not in out, out
    return aid, seen


def test_a_written_article_keeps_no_invented_source(db, monkeypatch):
    from sdk import service
    aid, _ = _write(monkeypatch, INVENTED)
    s = db.get_session()
    art = s.get(db.Article, aid)
    text, made = art.content_md, art.meta["generation"]
    s.close()
    assert "worldbank" not in text and "[your options](https://shop.test/services/)" in text
    assert made["research"] == "off" and len(made["sources_removed"]) == 3 and made["checks"]["sources"]["pass"]
    gate = service.check_article_gate(aid)
    assert not any("citations:" in b or "not supported" in b for b in gate["blocking"])
    assert any(w.startswith("research: off") for w in gate["warnings"])


def test_research_reaches_the_writer_and_backs_its_figures(db, monkeypatch):
    from sdk import service
    page = {"title": "COD report", "url": "https://a.test/cod-report", "content": "Returns of parcels fell 12% after confirmation calls."}
    text = ("TL;DR: Confirm orders.\n\n## Result\n\nReturns of parcels fell 12% ([COD report](https://a.test/cod-report)).\n\n"
            "## Sources\n\n- [COD report](https://a.test/cod-report)\n")
    aid, seen = _write(monkeypatch, text, {"state": "done", "results": [page]})
    assert seen[0]["sources"] == [{"title": "COD report", "url": page["url"]}]
    gate = service.check_article_gate(aid)
    assert not any("not supported" in b or "citations" in b for b in gate["blocking"])
    assert not any("approved domains" in w or w.startswith("research:") for w in gate["warnings"])
    # a rewrite uses what was found before
    asyncio.run(service.generate_content(aid, regenerate=True))
    assert seen[1]["web_research"] == [page]


def test_half_a_cloudflare_connection_says_which_half_is_missing(db, monkeypatch):
    from sdk import service
    from sdk.service_media import picture_service_missing
    assert "CLOUDFLARE_API_TOKEN / PEXELS_API_KEY" in picture_service_missing()
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc")
    assert picture_service_missing().endswith("(the Cloudflare account ID is saved, CLOUDFLARE_API_TOKEN is missing)")
    assert service.site_setup("shop")["pictures"] == {"ai": False, "account": True, "token": False, "stock": False}
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "tok")
    assert picture_service_missing() == "" and service.site_setup("shop")["pictures"]["ai"] is True


def test_a_refused_cloudflare_key_is_named_and_a_success_clears_it(monkeypatch):
    from tools import tools
    monkeypatch.setattr(tools, "_image_refusal", "")
    tools._note_image_refusal('HTTP 401 :: {"errors":[{"code":10000,"message":"Authentication error"}]}')
    assert "refused the saved API token" in tools._why_refused()
    tools._note_image_refusal("HTTP 429 :: daily limit")
    assert "limit is used up" in tools._why_refused()
    tools._note_image_refusal('HTTP 403 :: {"errors":[{"code":3030}]}')      # moderation, not the key
    assert tools._why_refused() == ""


def test_the_article_keeps_the_reason_of_the_last_picture_attempt(db, monkeypatch):
    from sdk import service, service_media
    s = db.get_session()
    site = s.query(db.Site).first()
    art = db.Article(site_id=site.id, title="T", slug="t", status="drafted", content_md="x", meta={
        "run": {"state": "done", "image_error": "no image provider credentials (CLOUDFLARE_API_TOKEN / PEXELS_API_KEY)"}})
    s.add(art)
    s.commit()
    aid = art.id
    s.close()
    monkeypatch.setattr(service_media, "_stage_images_for", lambda art, meta, reason="manual": {
        "featured": False, "inpost": 0, "errors": ["featured: Cloudflare refused the saved API token"]})
    service.stage_images(aid)
    s = db.get_session()
    run = s.get(db.Article, aid).meta["run"]
    s.close()
    assert run["state"] == "done" and "refused" in run["image_error"]
