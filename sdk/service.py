"""§5.12 shared article service — the canonical operations behind BOTH the
REST SDK routes (`sdk/server.py`) and the MCP tools (`mcp_server/server.py`).

Order of layers (per plan): service -> API -> MCP. MCP never touches the DB
directly; it calls the same functions the API exposes, so the API contract is
the single source of truth and behavior can't drift between the two surfaces.

All functions are pure DB/HTTP except generate_content (§5.5): it is the
one op that runs a model, and only via an injectable `generate_fn` — tests
inject fakes, production lazily loads blog_agent.generation (shared
content_generator_agent through run_with_fallback). publish_article also
makes HTTP calls for site_type="wordpress" sites (the §5.11 WordPress
push: post + meta + schema + taxonomy + media, best-effort fail-open —
no model calls, never rolls back the status flip). The model router is
consumed read-only, never edited (routing refactor is the last TASKS item).
Errors are returned as dicts {"error": str, "next": str} (actionable).

ENG-22: the implementation is split into focused modules by layer — service_core (shared helpers),
service_articles, service_reports, service_sites, service_media, service_gates, service_publishing,
service_generation, service_elementor, service_submission — and re-exported here, so `sdk.service.<name>`
imports and monkeypatches keep working. The few helpers other modules call through this module at call
time (`_wp_push`, `_download_image`, `_default_generate`, `generate_content`, `stage_images`, `get_brain_notes`)
are resolved dynamically so patching them on `sdk.service` still takes effect.
"""
from __future__ import annotations

# Re-export the original module-level imports as well, so `sdk.service.<Name>` attributes (e.g. ArticleModel)
# keep working for callers and tests that reached through the service module.
from datetime import datetime, timedelta, timezone  # noqa: F401
from typing import Any  # noqa: F401

from slugify import slugify  # noqa: F401
from sqlalchemy import case, delete, func, select  # noqa: F401
from sqlalchemy.exc import IntegrityError  # noqa: F401
from sqlalchemy.orm import defer  # noqa: F401

from lib import custom_site, generation, image_settings, quality_gate, secretbox  # noqa: F401
from lib.cost_ledger import finalize, record_cost, usage_cost  # noqa: F401
from lib.db import (ApiKey, Article, Article as ArticleModel, AuditLog, BrainEntry,  # noqa: F401
                    BrandProfile, CostLedger, KeywordLedger, ReviewFeedback,
                    ShareOfVoice, Site, TavilyUsage, get_session, init_db)
from lib.ledger import INTENT_VALUE, briefable_rows, set_status, upsert_keyword  # noqa: F401
from lib.safe_fetch import safe_get  # noqa: F401
from lib.secrets_redact import merge_settings, redact_settings  # noqa: F401
from lib.store import article_scores  # noqa: F401
from lib.taxonomy import derive_taxonomy  # noqa: F401

from sdk.service_core import (  # noqa: F401
    logger,
    _err,
    _resolve_slug,
    _parse_faqs,
    _iso,
    _modified_iso,
    _schema_extra,
    _cost_map,
    _site_by_slug,
    init,
    _scope_site,
    _site_cost_filter,
    _month_start,
    site_month_spend,
    default_site_cap_usd,
    budget_status,
    usage_status,
    _article_limit_block,
    _budget_block,
    _SLUG_RE,
    valid_site_slug,
    _may_autocreate_site,
    _focus_keyphrase,
    _content_sections,
    _clamp_limit,
    _stale_year_re,
    _content_checks,
    _checks_pass,
    _merge_usage,
    _wp_config,
    _article_site_slug,
    _article_tenant,
    _META_FIELD_LIMITS,
    _featured_image_ref,
    publish_requires_content,
    _int_setting,
)
from sdk.service_articles import (  # noqa: F401
    delete_article,
    delete_keyword,
    prioritize_keyword,
    list_articles,
    article_stats,
    list_queue,
    get_brief,
    list_research,
    list_briefs,
    get_article,
    update_content,
    patch_article_meta,
)
from sdk.service_research import (  # noqa: F401
    save_keywords,
    decide_keywords,
    edit_keyword,
    save_source,
    refresh_numbers,
)
from sdk.service_manage import (  # noqa: F401
    add_topics,
    decide_articles,
    decide_topics,
    delete_articles,
    delete_topics,
    recent_reasons,
    reject_article,
    turned_down_topics,
)
from sdk.service_judge import _default_judge, judge_article  # noqa: F401
from sdk.service_ideas import topic_ideas, web_ideas  # noqa: F401
from sdk.service_after import add_links, check_site, save_author  # noqa: F401
from sdk.service_after import view as after_view  # noqa: F401
from sdk.service_material import delete_source, material_view, save_answers  # noqa: F401
from sdk.service_reviews import (  # noqa: F401
    review_state,
    save_review,
    request_revision,
    send_to_owner,
)
from sdk.service_reports import (  # noqa: F401
    list_logs,
    get_spend_summary,
    record_stage_run,
    list_stages,
)
from sdk.service_sites import (  # noqa: F401
    _site_row,
    list_sites,
    get_search_console_status,
    upsert_site,
    delete_site,
    CADENCE_INTERVALS,
    provision_site,
    get_site_settings_raw,
    get_site_cadence_status,
    site_cadence,
    _thin_archives,
    site_health,
    sitemap_xml,
    llms_txt,
)
from sdk.service_media import (  # noqa: F401
    default_staging_dir,
    _stage_copy,
    _stage_images_for,
    stage_images,
    _find_image_row,
    regenerate_article_image,
    get_images,
    preview_image,
    why_no_images,
    _IMAGE_MEDIA_TYPES,
    get_article_image,
)
from sdk.service_gates import (  # noqa: F401
    gate_enforced,
    _research_corpus,
    apply_site_content_settings,
    _sibling_articles,
    _link_structure,
    _assess_gate,
    _experience,
    check_article_gate,
    approve_article,
)
from sdk.service_publishing import (  # noqa: F401
    _enrich_brief_with_links,
    test_delivery,
    test_wp_connection,
    _str_list,
    _download_image,
    _wp_images,
    _sibling_topics,
    _article_taxonomy,
    _wp_push,
    _inflight_lock,
    _inflight,
    _claim,
    _release,
    publish_article,
    _publish_article_locked,
    _DELIVERY_KEYS,
    _delivery_target,
    _deliver_to_custom_site,
    _indexing_keys,
    _auto_index_on_publish,
    _submit_live,
    _is_live,
    _render_wp_body,
    refresh_article,
    _config_for_site,
    wp_post,
)
from sdk.service_delivery import (  # noqa: F401
    check_delivery,
    check_drafts,
    delivery_view,
)
from sdk.service_generation import (  # noqa: F401
    _default_generate,
    generate_content,
    _generate_content_locked,
)
from sdk.service_elementor import (  # noqa: F401
    _elementor_client,
    _check_post_type,
    elementor_available,
    elementor_document,
    elementor_save,
    elementor_build,
)
from sdk.service_submission import submit_article  # noqa: F401
from sdk.service_runs import (  # noqa: F401
    get_run,
    is_waiting_for,
    leave_for_engine,
    run_instant_pipeline,
    run_instant_pipeline_in_thread,
    run_view,
    site_setup,
    start_run,
    test_site_ai,
    update_brief,
)

# Brain notes + review feedback live in sdk/brain.py (ENG-22); re-exported so `service.<name>` keeps working.
from sdk.brain import (  # noqa: E402,F401
    _brain_entry_to_dict,
    list_brain_entries,
    get_brain_entry,
    create_brain_entry,
    update_brain_entry,
    delete_brain_entry,
    get_brain_notes,
    log_coverage,
    mine_feedback,
    list_review_feedback,
)
