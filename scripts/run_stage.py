"""
CLI entrypoint for running a single ContentSpark pipeline stage.

Invoked by .github/workflows/pipeline.yml (on a schedule, or via
workflow_dispatch triggered from the Discord bot's slash commands) instead of
the old FastAPI endpoints in main.py. Reuses the exact same agent-invocation
logic as main.py's /research, /generate_brief, /generate_content,
/post_content routes -- this script just runs it as a one-shot process instead
of behind an HTTP server, so a scheduler doesn't need to hold an HTTP
connection open for however long a stage takes.

Unlike the old endpoints (which always return 200 with a status field), this
script exits non-zero on genuine failures so a failed stage shows red in the
GitHub Actions UI. "Nothing to do" (empty queue) is treated as success, same
as the old endpoints.
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Dict, Optional

from slugify import slugify

# When Python runs a script by path (`python scripts/run_stage.py`), it puts
# the script's own directory on sys.path[0], not the repo root -- so sibling
# top-level packages (blog_agent, tools, lib) aren't importable otherwise.
# This must happen before any project imports below.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

import requests

from agents import set_tracing_disabled
from agents.run import set_default_agent_runner

from blog_agent.blog_agents import brief_agent, content_generator_agent, post_editor_agent, freshness_check_agent, repurposing_agent, repurpose_angle_agent, feedback_pattern_agent
from blog_agent.custom_runner import FallbackAgentRunner
from lib.run_result_utils import loads_lenient
from lib.site_env import site_host, site_prefix
from lib.site_notifications import discord_webhook_url, notification_enabled
from blog_agent.posting_agent import run_posting_workflow
from blog_agent.research_agent import combined_research_workflow, run_topic_discovery_workflow
from tools.sheet_tool import manage_sheet_data, ensure_worksheet_exists
from tools.tools import BRAIN_DIR, reset_internal_links_counter
# Jev helper — freshness gate (F3) + general logging. Reuses lib/jev.py Decisions API.
from lib.jev import call_jev, JevError
from lib.link_validator import validate_links, strip_invalid_links

MAX_TURNS = 30

# "Queue is empty today" is a normal, successful outcome -- don't fail the
# Action run for it, same as the old endpoints treated it as a 200.
BENIGN_EMPTY_MARKERS = (
    "no ungenerated rows found",
    "no ungenerated briefs found",
    "no available keywords",
    "no_posts_found",
    "no approved, unpublished posts found",
    # The brief agent reports an empty queue as status "error" (see its prompt in blog_agents.py).
    "no briefable keywords",
)

custom_runner = FallbackAgentRunner.shared()
# All inference goes through Gemini/OpenRouter/Cohere via custom clients,
# never OpenAI's API, so tracing export is disabled (same as main.py).
set_tracing_disabled(True)
set_default_agent_runner(custom_runner)


def _is_benign_empty(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in BENIGN_EMPTY_MARKERS)


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


def _parse_agent_json(output: str):
    """Parses a brief/content agent's JSON response, stripping a ```json
    fence if present. Returns None if the output isn't a valid JSON object.
    Uses loads_lenient so a fallback model that emitted raw newlines inside
    a string value (e.g. multi-line Markdown in "Generated Content") is
    parsed instead of discarded -- confirmed live: strict json.loads threw
    on exactly that shape and the stage raised despite the post being
    complete and correct."""
    fence_match = _JSON_FENCE_RE.search(output)
    json_text = fence_match.group(1) if fence_match else output.strip()
    parsed = loads_lenient(json_text)
    return parsed if isinstance(parsed, dict) else None


def _normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _get_field(d: dict, name: str, default=""):
    """The prompt examples show exact key casing/spacing (e.g.
    "Keyword/Topic", "Brief Content"), but fallback models don't reliably
    match it -- confirmed live: Cohere returned "keyword/topic" and
    "brief_content" for the same fields in one run, then the properly-cased
    keys in another. Match keys after stripping case and non-alphanumeric
    characters instead of requiring an exact string match.

    Also confirmed live: a different Cohere run nested the actual fields
    under a "data" wrapper instead of returning them flat
    ({"status": ..., "message": ..., "data": {"Keyword/Topic": ...}}), even
    though the prompt's example shows a flat structure. If the field isn't
    found at the top level, check one level into any dict-valued top-level
    field too -- covers "data"/"result"/"brief"-style wrappers without
    needing to special-case a specific wrapper key name."""
    target = _normalize_key(name)
    for key, value in d.items():
        if _normalize_key(key) == target:
            return value
    for value in d.values():
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                if _normalize_key(nested_key) == target:
                    return nested_value
    return default


def _agent_output_indicates_error(output: str) -> bool:
    """Every brief/content agent is instructed to return JSON with an
    explicit "status" field, always including an "errors": [] key even on
    success. Naively checking `"error" in output.lower()` false-positives on
    that field's own name -- parse the JSON and trust its actual status
    instead. If the output isn't valid JSON at all, that's itself treated as
    a failure worth surfacing rather than silently guessed at with more
    substring heuristics.
    """
    parsed = _parse_agent_json(output)
    if parsed is None:
        return True
    return _get_field(parsed, "status") == "error"


# Discord's hard cap is 2000 chars per message; leave headroom for the
# "(n/total)" prefix we add to each chunk.
DISCORD_MESSAGE_LIMIT = 1900


def _chunk_for_discord(text: str, limit: int = DISCORD_MESSAGE_LIMIT) -> list:
    """Splits text into <=limit-char chunks on paragraph/line boundaries so
    Markdown (headings, lists, links) doesn't get cut mid-token."""
    if not text:
        return []
    chunks = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n\n", 0, limit)
        if split_at == -1:
            split_at = remaining.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip("\n")
    if remaining:
        chunks.append(remaining)
    return chunks


def _post_discord_message(webhook_url: str, content: str) -> None:
    response = requests.post(webhook_url, json={"content": content}, timeout=10)
    response.raise_for_status()


def _notify_discord(title: str, summary: str, content: str = "", faqs: str = "") -> None:
    """Posts a draft-ready-for-review message, then the full post body (and
    FAQs) as follow-up messages so a reviewer can read the whole thing,
    correctly rendered, without opening the sheet. The Discord bot listens
    for reactions on the FIRST message only (the one with the embedded
    Title) and matches them back to the sheet row by Title, so that
    message's format must stay exactly as-is."""
    if not (notification_enabled("notify_on_draft")
            or notification_enabled("notify_on_approval_needed")):
        print("Draft/approval notifications are off for this site; skipping.")
        return
    webhook_url = discord_webhook_url()
    if not webhook_url:
        print("DISCORD_WEBHOOK_URL not set; skipping approval notification.")
        return

    header = (
        "**New Draft Ready for Review**\n\n"
        f"**Title:** {title}\n"
        f"**Summary:** {summary}\n\n"
        "React with ✅ to approve or ❌ to reject."
    )
    try:
        _post_discord_message(webhook_url, header)
    except Exception as e:
        # A failed notification shouldn't fail the whole stage -- the post
        # was already generated and saved; it just needs manual approval via
        # the sheet if Discord notification didn't go through.
        print(f"Failed to send Discord notification: {e}")
        return

    body_chunks = _chunk_for_discord(content)
    for i, chunk in enumerate(body_chunks, start=1):
        prefix = f"**Post ({i}/{len(body_chunks)})**\n\n" if len(body_chunks) > 1 else "**Post**\n\n"
        try:
            _post_discord_message(webhook_url, prefix + chunk)
        except Exception as e:
            print(f"Failed to send Discord post-content chunk {i}/{len(body_chunks)}: {e}")

    if not faqs:
        return
    try:
        parsed_faqs = json.loads(faqs)
        faq_text = "\n\n".join(
            f"**Q: {item.get('question', '')}**\nA: {item.get('answer', '')}" for item in parsed_faqs
        )
    except (json.JSONDecodeError, TypeError, AttributeError):
        faq_text = faqs
    faq_chunks = _chunk_for_discord(faq_text)
    for i, chunk in enumerate(faq_chunks, start=1):
        prefix = f"**FAQs ({i}/{len(faq_chunks)})**\n\n" if len(faq_chunks) > 1 else "**FAQs**\n\n"
        try:
            _post_discord_message(webhook_url, prefix + chunk)
        except Exception as e:
            print(f"Failed to send Discord FAQ chunk {i}/{len(faq_chunks)}: {e}")


def _notify_discord_status(stage: str, success: bool, detail: str = "",
                           skipped: bool = False) -> None:
    """Posts a one-line status update for every stage run so failures show
    up in Discord instead of only in the Actions log. `skipped` is for a run
    that deliberately did nothing (e.g. a feature switched off) -- reporting
    that as "completed" misleads whoever reads the channel."""
    webhook_url = discord_webhook_url()
    if not webhook_url:
        return
    if skipped:
        content = f"⏭️ Stage `{stage}` skipped."
    else:
        icon = "✅" if success else "❌"
        content = f"{icon} Stage `{stage}` {'completed' if success else 'failed'}."
    if detail:
        content += f"\n```{detail[:1800]}```"
    try:
        _post_discord_message(webhook_url, content)
    except Exception as e:
        print(f"Failed to send Discord status notification: {e}")


def _notify_discord_stage_subject(verb: str, icon: str, subject: str) -> None:
    """One-line notification naming what a stage actually worked on, instead
    of the content-free generic "Stage X completed." ping -- so the Discord
    history itself shows which topic got researched or which brief was
    written without needing to open the sheet. Used by research/brief;
    content/post already post their own richer notifications."""
    webhook_url = discord_webhook_url()
    if not webhook_url:
        return
    try:
        _post_discord_message(webhook_url, f"{icon} {verb} **{subject}**")
    except Exception as e:
        print(f"Failed to send Discord '{verb}' notification: {e}")


def _notify_discord_topic_candidates(candidates: list) -> None:
    """Posts each trending-topic candidate as its OWN message so it can carry
    its own ✅/❌ reaction, same granular approval pattern as draft posts. The
    bot matches a reaction back to a candidate by the "**Candidate Topic:**"
    line (parallel to how draft approvals match on "**Title:**"), so that
    line's format must stay exactly as-is."""
    webhook_url = discord_webhook_url()
    if not webhook_url:
        print("DISCORD_WEBHOOK_URL not set; skipping topic candidate notification.")
        return
    for candidate in candidates:
        topic = str(candidate.get("topic", "")).strip()
        rationale = str(candidate.get("rationale", "")).strip()
        if not topic:
            continue
        content = (
            "**New Topic Candidate**\n\n"
            f"**Candidate Topic:** {topic}\n"
            f"**Why now:** {rationale}\n\n"
            "React with ✅ to add this to the research queue, or ❌ to skip it."
        )
        try:
            _post_discord_message(webhook_url, content)
        except Exception as e:
            print(f"Failed to send Discord topic candidate notification for '{topic}': {e}")


async def run_research() -> None:
    result = await combined_research_workflow(
        LLM_MODELS=custom_runner.LLM_MODELS,
        is_model_available=custom_runner.is_model_available,
        get_model_by_name=custom_runner.get_model_by_name,
        increment_usage=custom_runner.increment_usage,
        MAX_TURNS=15,
    )
    print(f"[research] result: {result}")
    if isinstance(result, dict) and "error" in result:
        raise RuntimeError(f"Research stage failed: {result['error']}")

    if isinstance(result, dict) and result.get("status") == "no_available_keywords":
        # Nothing queued in ContentSpark_Keywords -- rather than just doing
        # nothing until someone manually adds a topic, look for what's
        # actually being discussed right now and propose it for approval.
        print("[research] No available keywords; running topic discovery instead.")
        await run_discover_topics()
        return

    if isinstance(result, dict) and result.get("status") == "success" and result.get("keyword"):
        _notify_discord_stage_subject("Researched", "🔎", result["keyword"])


async def run_discover_topics() -> None:
    result = await run_topic_discovery_workflow()
    print(f"[discover_topics] result: {result}")
    if result.get("status") == "error":
        raise RuntimeError(f"Topic discovery failed: {result.get('error')}")
    if result.get("status") == "no_candidates_found" or not result.get("candidates"):
        print("[discover_topics] No current topic candidates found.")
        return
    _notify_discord_topic_candidates(result["candidates"])


def _ensure_column_header(worksheet_name: str, column_name: str) -> Optional[int]:
    """Adds column_name as a new header cell (appended after the existing
    header row, never inserted in the middle -- that would shift every
    existing row's column mapping) if it doesn't already exist in
    worksheet_name, and returns its 1-based column index either way.
    Self-healing schema instead of requiring a manual one-time edit to the
    live Google Sheet before this feature works."""
    headers_result = manage_sheet_data(worksheet_name=worksheet_name, action="get_range", cell_range="1:1")
    header_row = (headers_result.get("data") or [[]])[0] if headers_result.get("status") == "success" else []
    if column_name in header_row:
        return header_row.index(column_name) + 1
    new_index = len(header_row) + 1
    update_result = manage_sheet_data(
        worksheet_name=worksheet_name, action="update_cell",
        row_index=1, col_index=new_index, data=column_name,
    )
    if update_result.get("status") != "success":
        print(f"Warning: failed to add '{column_name}' header to {worksheet_name}: {update_result}")
        return None
    print(f"Added '{column_name}' header column to {worksheet_name} at index {new_index}.")
    return new_index


_CREATED_AT_FORMAT = "%Y-%m-%d %H:%M:%S UTC"


def _timestamp_now() -> str:
    return datetime.now(timezone.utc).strftime(_CREATED_AT_FORMAT)


def _stamp_created_at(worksheet_name: str, key_column: str, key_value: str) -> None:
    """Records when a row was created in a 'Created At' column (adding that
    column to the sheet the first time it's needed). Requested so "which
    post is latest" has an actual answer instead of an inferred one from row
    position -- row order happens to be a reliable recency proxy today since
    rows are only ever appended, but an explicit timestamp is unambiguous
    and lets the bot/user ask "when was this written" directly. Best-effort
    and idempotent (skips a row that's already stamped) -- a missing
    timestamp is not worth failing an otherwise-successful stage over."""
    try:
        col_index = _ensure_column_header(worksheet_name, "Created At")
        if col_index is None:
            return
        lookup = manage_sheet_data(worksheet_name=worksheet_name, action="find_row_by_key", key_column=key_column, key_value=key_value)
        if not (lookup.get("status") == "success" and lookup.get("found")):
            return
        if str((lookup.get("data") or {}).get("Created At", "")).strip():
            return
        manage_sheet_data(worksheet_name=worksheet_name, action="update_cell", row_index=lookup["row_index"], col_index=col_index, data=_timestamp_now())
    except Exception as e:
        print(f"Warning: failed to stamp Created At on {worksheet_name} for '{key_value}': {e}")


def _stamp_image_source(title_value: str, image_source: str) -> None:
    """Records which image actually shipped with a published post -- the AI
    model id (e.g. Cloudflare Workers AI (@cf/black-forest-labs/flux-2-dev))
    or the stock provider (Pexels) -- in an 'Image Source' column on
    generated_posts.

    Added because the pipeline had no answer at all to "did this post get an
    AI image or a stock photo, and from which model": post_to_sanity_tool
    derived its image_source from the shape of the path, so every
    Cloudflare-generated local file collapsed to "Local" and nothing was ever
    written to the sheet. Like Created At, the column is added on demand by
    _ensure_column_header, which appends it after the existing headers so no
    existing row's column mapping shifts (generated_posts is positionally
    appended elsewhere, so a column inserted mid-row would corrupt every
    later row).

    Best-effort and idempotent -- the publish already succeeded by the time
    this runs, so a sheet hiccup must not fail the stage."""
    try:
        title_value = str(title_value or "").strip()
        image_source = str(image_source or "").strip()
        if not title_value or not image_source:
            return
        col_index = _ensure_column_header("generated_posts", "Image Source")
        if col_index is None:
            return
        lookup = manage_sheet_data(
            worksheet_name="generated_posts", action="find_row_by_key",
            key_column="Title", key_value=title_value,
        )
        if not (lookup.get("status") == "success" and lookup.get("found")):
            print(f"[post] No generated_posts row for '{title_value}'; Image Source not recorded.")
            return
        if str((lookup.get("data") or {}).get("Image Source", "")).strip():
            return
        manage_sheet_data(
            worksheet_name="generated_posts", action="update_cell",
            row_index=lookup["row_index"], col_index=col_index, data=image_source,
        )
        print(f"[post] Recorded Image Source '{image_source}' for '{title_value}'.")
    except Exception as e:
        print(f"Warning: failed to record Image Source on generated_posts for '{title_value}': {e}")


def _stamp_check_column(worksheet_name: str, key_column: str, key_value: str, check_column_name: str) -> None:
    """Records when a row was last reviewed by a given review stage
    (freshness sweep / search performance review), adding that column if it
    doesn't exist yet. Unlike _stamp_created_at, this ALWAYS overwrites the
    existing value on every call -- the whole point is tracking the most
    recent check for rotation, not a one-time stamp. Without this, a review
    stage would just keep re-picking the exact same "oldest eligible" post
    forever, since nothing ever advanced past it."""
    try:
        col_index = _ensure_column_header(worksheet_name, check_column_name)
        if col_index is None:
            return
        lookup = manage_sheet_data(worksheet_name=worksheet_name, action="find_row_by_key", key_column=key_column, key_value=key_value)
        target_row_index = None
        if lookup.get("status") == "success" and lookup.get("found"):
            target_row_index = lookup["row_index"]
        else:
            # Fallback to normalized title match
            all_records = manage_sheet_data(worksheet_name=worksheet_name, action="get_all_records")
            if all_records.get("status") == "success":
                norm_target = _normalize_title(key_value)
                for idx, r in enumerate(all_records.get("data", []), start=2):
                    if _normalize_title(str(r.get(key_column, ""))) == norm_target:
                        target_row_index = idx
                        break

        if target_row_index is not None:
            manage_sheet_data(worksheet_name=worksheet_name, action="update_cell", row_index=target_row_index, col_index=col_index, data=_timestamp_now())
    except Exception as e:
        print(f"Warning: failed to stamp {check_column_name} on {worksheet_name} for '{key_value}': {e}")


def _get_sanity_post_index() -> Dict[str, dict]:
    """Maps post Title -> {"slug", "summary", "created_at"} using Sanity's
    own SanityAdapter.list_posts() (real, universal for every published
    post regardless of sheet tracking -- see that method's docstring).
    Best-effort: an empty/partial result just means age-based eligibility
    falls back to "unknown" (treated as eligible, not blocked) and
    summary-dependent features (e.g. repurpose's angle suggestion) just
    skip whichever titles are missing, rather than failing the whole stage
    over a Sanity hiccup."""
    from lib.sanity_adapter import SanityAdapter
    try:
        sanity = SanityAdapter(
            project_id=os.environ["SANITY_PROJECT_ID"],
            dataset=os.environ.get("SANITY_DATASET") or "production",
            token=os.environ["SANITY_API_TOKEN"],
        )
    except Exception as e:
        print(f"Warning: failed to init SanityAdapter for post index: {e}")
        return {}
    index: Dict[str, dict] = {}
    for doc in sanity.list_posts():
        title = str(doc.get("title", "")).strip()
        if not title:
            continue
        created_at = None
        raw = doc.get("_createdAt")
        if raw:
            try:
                created_at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            except ValueError:
                created_at = None
        index[title] = {
            "slug": doc.get("slug"),
            "summary": str(doc.get("summary", "")).strip(),
            "created_at": created_at,
        }
    return index


_PERFORMANCE_HEADERS = [
    "Timestamp", "Title", "URL", "Impressions", "Clicks", "CTR", "Average Position", "Finding", "Suggested Edit", "Status"
]

_FRESHNESS_SWEEP_HEADERS = [
    "Timestamp", "Title", "Status", "Reason", "Suggested Edit"
]


def _normalize_title(t: str) -> str:
    """Normalize a title for robust matching across sheets, Sanity, and logs."""
    return re.sub(r"\s+", " ", (t or "").strip().lower())


def _parse_history_datetime(ts_str: str) -> Optional[datetime]:
    """Robustly parse timestamps from sheets / logs."""
    if not ts_str:
        return None
    try:
        import dateutil.parser
        dt = dateutil.parser.parse(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S UTC",
        "%Y-%m-%d %H:%M UTC",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            clean_ts = ts_str.replace("UTC", "").strip()
            clean_fmt = fmt.replace(" UTC", "").strip()
            return datetime.strptime(clean_ts, clean_fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _get_check_history_from_sheet(worksheet_name: str) -> Dict[str, datetime]:
    """Reads a review log worksheet (e.g. 'performance' or 'freshness sweep')
    and returns a mapping of Title -> latest checked datetime."""
    history: Dict[str, datetime] = {}
    res = manage_sheet_data(worksheet_name=worksheet_name, action="get_all_records")
    if res.get("status") == "success":
        for r in res.get("data", []):
            t = str(r.get("Title", "")).strip()
            ts_str = str(r.get("Timestamp", "")).strip()
            if not t or not ts_str:
                continue
            dt = _parse_history_datetime(ts_str)
            if dt:
                norm_t = _normalize_title(t)
                if t not in history or dt > history[t]:
                    history[t] = dt
                if norm_t not in history or dt > history[norm_t]:
                    history[norm_t] = dt
    return history


def _log_performance_review(
    title: str,
    url: str,
    impressions: float,
    clicks: float,
    ctr: float,
    position: float,
    finding: str,
    suggested_edit: str,
    status: str,
) -> None:
    try:
        ensure_worksheet_exists("performance", _PERFORMANCE_HEADERS)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        manage_sheet_data(
            worksheet_name="performance",
            action="append_row",
            row_values=[
                ts,
                title,
                url,
                f"{impressions:.0f}",
                f"{clicks:.0f}",
                f"{ctr * 100:.2f}%",
                f"{position:.1f}",
                finding,
                suggested_edit,
                status,
            ],
        )
        print(f"[search_performance_review] Logged performance review to sheet for '{title}' (status={status}).")
    except Exception as e:
        print(f"Warning: failed to log performance review for '{title}': {e}")


def _log_freshness_sweep(
    title: str,
    status: str,
    reason: str = "",
    suggested_edit: str = "",
) -> None:
    try:
        ensure_worksheet_exists("freshness sweep", _FRESHNESS_SWEEP_HEADERS)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        manage_sheet_data(
            worksheet_name="freshness sweep",
            action="append_row",
            row_values=[ts, title, status, reason, suggested_edit],
        )
        print(f"[freshness_sweep] Logged freshness check to sheet for '{title}' (status={status}).")
    except Exception as e:
        print(f"Warning: failed to log freshness sweep for '{title}': {e}")


def _select_review_candidate(
    rows: list, sanity_index: Dict[str, dict], check_column: str, min_age_days: Optional[int] = None,
) -> Optional[dict]:
    """Picks the published post most overdue for a review of the given kind,
    rotating through the whole catalog over time via check_column and the
    dedicated review log worksheet (freshness sweep). Age comes from Sanity's real
    _createdAt (sanity_index)."""
    history_sheet = "freshness sweep" if check_column == "Last Freshness Check" else None
    sheet_history = _get_check_history_from_sheet(history_sheet) if history_sheet else {}

    now = datetime.now(timezone.utc)
    never_checked = []
    previously_checked = []
    for row in rows:
        if str(row.get("Published", "")).strip().lower() != "yes":
            continue
        title = str(row.get("Title", "")).strip()
        if not title:
            continue

        sanity_info = sanity_index.get(title) or {}
        created_at = sanity_info.get("created_at")
        if min_age_days is not None and created_at is not None and (now - created_at).days < min_age_days:
            continue

        check_raw = str(row.get(check_column, "")).strip()
        sort_key = created_at or datetime.min.replace(tzinfo=timezone.utc)
        checked_at = _parse_history_datetime(check_raw)
        norm_t = _normalize_title(title)
        sheet_checked_at = sheet_history.get(title) or sheet_history.get(norm_t)
        if sheet_checked_at and (checked_at is None or sheet_checked_at > checked_at):
            checked_at = sheet_checked_at

        if checked_at is None:
            never_checked.append((sort_key, row))
            continue
        previously_checked.append((checked_at, row))

    if never_checked:
        never_checked.sort(key=lambda pair: pair[0])
        return never_checked[0][1]
    if previously_checked:
        previously_checked.sort(key=lambda pair: pair[0])
        return previously_checked[0][1]
    return None


def _select_review_candidate_from_sanity(
    sanity_index: Dict[str, dict], sheet_rows_by_title: Dict[str, dict], check_column: str, min_age_days: Optional[int] = None,
    already_checked: Optional[set] = None,
) -> Optional[str]:
    """Candidates come directly from live Sanity posts. Rotation is tracked
    via both generated_posts check_column AND the persistent 'performance'
    log worksheet, ensuring that posts without a generated_posts row rotate
    properly across independent GitHub Actions runs."""
    perf_history = _get_check_history_from_sheet("performance")

    now = datetime.now(timezone.utc)
    never_checked = []
    previously_checked = []
    for title, info in sanity_index.items():
        if not title:
            continue
        if already_checked and title in already_checked:
            continue
        created_at = info.get("created_at")
        if min_age_days is not None and created_at is not None and (now - created_at).days < min_age_days:
            continue

        norm_title = _normalize_title(title)
        sheet_row = sheet_rows_by_title.get(title) or {}
        if not sheet_row:
            for st, sr in sheet_rows_by_title.items():
                if _normalize_title(st) == norm_title:
                    sheet_row = sr
                    break

        check_raw = str(sheet_row.get(check_column, "")).strip()
        sort_key = created_at or datetime.min.replace(tzinfo=timezone.utc)

        checked_at = _parse_history_datetime(check_raw)
        perf_checked_at = perf_history.get(title) or perf_history.get(norm_title)
        if perf_checked_at and (checked_at is None or perf_checked_at > checked_at):
            checked_at = perf_checked_at

        if checked_at is None:
            never_checked.append((sort_key, title))
            continue
        previously_checked.append((checked_at, title))

    if never_checked:
        never_checked.sort(key=lambda pair: pair[0])
        return never_checked[0][1]
    if previously_checked:
        previously_checked.sort(key=lambda pair: pair[0])
        return previously_checked[0][1]
    return None


def _ensure_brief_persisted(brief: dict) -> None:
    """The Brief Agent is instructed to save its own output via
    manage_sheet_data_tool, but a fallback model can generate a fully
    correct JSON answer and then simply stop instead of actually calling the
    tool -- confirmed live (Cohere, after a Gemini 429): the stage reported
    "success" with a complete brief in its output, but content_briefs never
    got the row. Verify the row actually exists here and write it
    deterministically if not, so a stage can't report success without
    actually persisting its output -- the same class of fix already applied
    to the posting chain's marker round-tripping."""
    keyword = str(_get_field(brief, "Keyword/Topic")).strip()
    if not keyword:
        raise RuntimeError(f"Brief output missing Keyword/Topic; cannot persist or verify. Keys seen: {list(brief.keys())}")

    existing = manage_sheet_data(worksheet_name="content_briefs", action="get_all_records")
    already_saved = existing.get("status") == "success" and any(
        str(_get_field(row, "Keyword/Topic")).strip() == keyword for row in existing.get("data", [])
    )

    if already_saved:
        print(f"[brief] content_briefs already has a row for '{keyword}'; not writing it again.")
    else:
        faqs = _get_field(brief, "FAQs", [])
        faqs_str = faqs if isinstance(faqs, str) else json.dumps(faqs)
        # The operator's keyword targets must survive this write: the agent's JSON first, else the research row
        # (read BEFORE _graduate_research_row deletes it). Dropping them made the content stage's keyword gate
        # fail open for every brief this code path saved.
        secondary = str(_get_field(brief, "Secondary Keywords") or "").strip() or _research_secondary_keywords(keyword)
        fields = {
            "Keyword/Topic": keyword,
            "Brief Content": str(_get_field(brief, "Brief Content")),
            "FAQs": faqs_str,
            "External Source Links": str(_get_field(brief, "External Source Links")),
            "Content Summary": str(_get_field(brief, "Content Summary")),
            "Generated": "No",
            "Secondary Keywords": secondary,
        }
        append_result = manage_sheet_data(
            worksheet_name="content_briefs", action="append_row",
            row_values=_row_for_header("content_briefs", fields),
        )
        if append_result.get("status") != "success":
            raise RuntimeError(f"Failed to persist brief to content_briefs: {append_result}")
        print(f"[brief] Saved the brief for '{keyword}' to content_briefs (once, after the run - PIPE-11).")

    _stamp_created_at("content_briefs", "Keyword/Topic", keyword)
    _graduate_research_row(keyword)
    # Close the ledger loop (5.16) in code, now that the brief is saved: approved/queued -> briefed.
    try:
        from tools.ledger_tool import mark_brief_saved
        mark_brief_saved(keyword)
    except Exception as e:  # noqa: BLE001 - the ledger is a mirror; the sheet row is the source of truth here
        print(f"[brief] Warning: could not mark '{keyword}' briefed in the ledger: {e}")


def _research_secondary_keywords(keyword: str) -> str:
    look = manage_sheet_data(worksheet_name="research_data", action="find_row_by_key",
                             key_column="Keyword/Topic", key_value=keyword)
    if look.get("status") == "success" and look.get("found"):
        return str(_get_field(look.get("data") or {}, "Secondary Keywords") or "").strip()
    return ""


_CONTENT_BRIEFS_ORDER = ["Keyword/Topic", "Brief Content", "FAQs", "External Source Links", "Content Summary",
                         "Generated", "Secondary Keywords"]


def _row_for_header(worksheet_name: str, fields: dict) -> list:
    """Values in the worksheet's ACTUAL header order (a header the sheet lacks is added at the end first), so a
    reordered or older sheet never gets a value in the wrong column. Falls back to the documented order."""
    if fields.get("Secondary Keywords"):
        _ensure_column_header(worksheet_name, "Secondary Keywords")
    header_res = manage_sheet_data(worksheet_name=worksheet_name, action="get_row", row_index=1)
    header = header_res.get("data") if header_res.get("status") == "success" else None
    if isinstance(header, list) and header and isinstance(header[0], list):
        header = header[0]
    if not isinstance(header, list) or not [h for h in header if str(h).strip()]:
        return [fields.get(h, "") for h in _CONTENT_BRIEFS_ORDER]
    return [str(fields.get(str(h).strip(), "")) for h in header]


def _graduate_research_row(keyword: str) -> None:
    """Kanban-style graduation: once a brief exists in content_briefs for
    this keyword, the research_data row has done its job. Deletes it
    outright (rather than just marking Generated=Yes, the previous
    behavior) per explicit request -- research_data should only ever show
    what's genuinely still waiting on a brief. This never touches
    ContentSpark_Keywords (the reusable keyword queue) or generated_posts/
    published_posts (actual output), only this intermediate working row."""
    lookup = manage_sheet_data(
        worksheet_name="research_data",
        action="find_row_by_key",
        key_column="Keyword/Topic",
        key_value=keyword,
    )
    if not (lookup.get("status") == "success" and lookup.get("found")):
        print(f"[brief] Warning: could not find research_data row for '{keyword}' to remove.")
        return
    delete_result = manage_sheet_data(
        worksheet_name="research_data",
        action="delete_row",
        row_index=lookup["row_index"],
    )
    if delete_result.get("status") != "success":
        print(f"[brief] Warning: failed to remove research_data row {lookup['row_index']} for '{keyword}': {delete_result}")
    else:
        print(f"[brief] Removed research_data row {lookup['row_index']} for '{keyword}' (brief created).")


def _tool_call_succeeded(run_result, expect_in_message: str) -> bool:
    """Scans a RunResult's actual tool_call_output items for a
    manage_sheet_data-shaped success whose message contains
    expect_in_message. Confirmed live: a fallback model can execute every
    required tool call correctly (append_row to content_briefs, update_cell
    on research_data) and then summarize the result as plain narrative text
    instead of the documented JSON envelope -- treating "not JSON" as an
    automatic failure in that case would raise on a run that had already
    fully succeeded. Check what actually happened via the tool outputs
    instead of requiring the final answer to be in any particular format."""
    new_items = getattr(run_result, "new_items", None) or []
    for item in new_items:
        if getattr(item, "type", None) != "tool_call_output_item":
            continue
        output = getattr(item, "output", None)
        if isinstance(output, dict) and output.get("status") == "success" and expect_in_message in str(output.get("message", "")):
            return True
    return False


async def run_brief() -> None:
    result = await custom_runner.run_with_fallback(
        brief_agent,
        "Generate content brief based on the first available research findings that is not generated yet from the research_data worksheet.",
        max_turns=MAX_TURNS,
    )
    output = str(getattr(result, "final_output", result))
    print(f"[brief] result: {output}")

    if _is_benign_empty(output):
        return

    parsed = _parse_agent_json(output)
    if parsed is not None:
        if _get_field(parsed, "status") == "error":
            raise RuntimeError(f"Brief stage failed: {output}")
        _ensure_brief_persisted(parsed)
        keyword = str(_get_field(parsed, "Keyword/Topic")).strip()
        if keyword:
            _notify_discord_stage_subject("Brief created for", "📝", keyword)
        return

    # Not JSON. Before treating this as a failure, check whether the
    # agent's own tool calls already saved everything correctly.
    if _tool_call_succeeded(result, "Row appended to content_briefs"):
        print("[brief] Final answer wasn't JSON, but content_briefs was already updated via a real tool call -- treating as success.")
        records = manage_sheet_data(worksheet_name="content_briefs", action="get_all_records")
        if records.get("status") == "success" and records.get("data"):
            last_row = records["data"][-1]
            keyword = str(_get_field(last_row, "Keyword/Topic")).strip()
            if keyword:
                _stamp_created_at("content_briefs", "Keyword/Topic", keyword)
                _graduate_research_row(keyword)
                _notify_discord_stage_subject("Brief created for", "📝", keyword)
        return
    if _looks_like_unexecuted_tool_call(output):
        raise RuntimeError(
            "Brief stage failed: model returned an unexecuted tool call instead of a brief "
            f"(no content to salvage) -- retry the stage. Raw: {output}"
        )
    raise RuntimeError(f"Brief stage reported success but produced unparseable output: {output[:300]}")


_TITLE_HEADING_RE = re.compile(r"^#{1,3}\s+(.+?)\s*\n", re.MULTILINE)
_FAQ_JSON_RE = re.compile(r"\[\s*\{.*?\"question\".*?\}\s*\]", re.DOTALL)
_FAQ_LABEL_RE = re.compile(r"^(?:#{2,3}\s*FAQs?|\*\*FAQs?\*\*)\s*$", re.MULTILINE | re.IGNORECASE)
_SECTION_BREAK_RE = re.compile(r"^(?:#{2,3}\s+.+|\*\*[A-Z][a-zA-Z ]*\*\*:?)\s*$", re.MULTILINE)
_FAQ_PAIR_RE = re.compile(r"\*\*(.+?)\*\*\s*\n(.+?)(?=\n\*\*|\Z)", re.DOTALL)
_SUMMARY_LABEL_RE = re.compile(r"^\*\*(?:Meta Description|Summary)\*\*:?\s*(.+)$", re.MULTILINE | re.IGNORECASE)
_TRAILING_RULE_RE = re.compile(r"\n-{3,}\s*\n")


def _extract_content_from_markdown(output: str) -> Optional[dict]:
    """Salvage a full blog post when a fallback model skips the required
    JSON envelope entirely and just returns raw Markdown instead -- confirmed
    live across multiple runs, each in a different shape (title as "#" vs
    "##", FAQs as a "## FAQs" heading with **Q**/A pairs vs a "**FAQs**"
    label followed by a raw JSON array, an optional "**Summary**: ..."
    line). Discarding a fully-written, well-researched post and forcing a
    full regeneration would waste more of an already-scarce fallback-provider
    quota for nothing, so this tries to recover the same fields the JSON
    envelope would have contained regardless of which shape came back.
    Output that isn't actually a real post (too short, no title) still falls
    through to a genuine failure."""
    text = output.strip()
    if not text.startswith("#"):
        return None

    title_match = _TITLE_HEADING_RE.match(text)
    if not title_match:
        return None
    title = title_match.group(1).strip()
    body = text[title_match.end():]

    summary = ""
    summary_match = _SUMMARY_LABEL_RE.search(body)
    if summary_match:
        summary = summary_match.group(1).strip()
        body = body[:summary_match.start()] + body[summary_match.end():]

    # FAQs: prefer a raw JSON array embedded directly in the text (more
    # reliable to parse than Markdown Q&A pairs) if present; fall back to a
    # "## FAQs"/"**FAQs**" label followed by **Question** / answer pairs.
    faqs = []
    json_match = _FAQ_JSON_RE.search(body)
    if json_match:
        try:
            candidate = json.loads(json_match.group(0))
            if isinstance(candidate, list) and all(
                isinstance(item, dict) and "question" in item and "answer" in item for item in candidate
            ):
                faqs = candidate
                body = body[:json_match.start()] + body[json_match.end():]
        except (json.JSONDecodeError, TypeError):
            pass

    faq_label_match = _FAQ_LABEL_RE.search(body)
    if faq_label_match:
        if faqs:
            # JSON array already extracted -- just drop the leftover label line.
            body = body[:faq_label_match.start()] + body[faq_label_match.end():]
        else:
            section_start = faq_label_match.end()
            next_section_match = _SECTION_BREAK_RE.search(body, section_start)
            section_end = next_section_match.start() if next_section_match else len(body)
            for question, answer in _FAQ_PAIR_RE.findall(body[section_start:section_end]):
                question = question.strip().strip("*").strip()
                answer = " ".join(answer.strip().splitlines()).strip()
                if question and answer:
                    faqs.append({"question": question, "answer": answer})
            body = body[:faq_label_match.start()] + body[section_end:]

    body = _TRAILING_RULE_RE.sub("\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    if not title or len(body) < 200:
        return None

    if not summary:
        # No separate meta description in this shape -- derive a plausible
        # one from the opening paragraph rather than leaving it empty.
        plain_intro = re.sub(r"^#{2,3}\s+.+$", "", body, count=1, flags=re.MULTILINE)
        plain_intro = re.sub(r"[#*_`\[\]()]", "", plain_intro).strip()
        plain_intro = re.sub(r"\s+", " ", plain_intro)
        summary = plain_intro[:160].rsplit(" ", 1)[0] if len(plain_intro) > 160 else plain_intro

    return {
        "status": "success",
        "Title": title,
        "Generated Content": body,
        "FAQs": faqs,
        "Summary": summary,
        "Quality Score": "",
        "Approve/Disapprove": "Pending",
        "Published": "No",
    }


def _looks_like_unexecuted_tool_call(output: str) -> bool:
    """Detects a fallback model's OpenAI-compatibility layer leaking a tool
    call it never actually executed as plain-text JSON (e.g. a list of
    {"tool_call_id", "tool_name", "parameters"} objects) instead of running
    tavily_search_tool/etc. through the SDK's real function-calling
    protocol (confirmed live, previously via Cohere before it was removed
    as a provider -- kept as a general check since any OpenAI-compatibility
    shim could in principle do the same). There's no content to salvage
    here -- unlike a missing JSON envelope, this genuinely has no post in
    it -- but flagging the pattern explicitly makes the failure instantly
    recognizable instead of just dumping the raw JSON as an opaque error."""
    try:
        parsed = json.loads(output.strip())
    except (json.JSONDecodeError, TypeError):
        return False
    return isinstance(parsed, list) and bool(parsed) and all(
        isinstance(item, dict) and "tool_name" in item for item in parsed
    )


_GENERATED_POSTS_FIELDS = ["Title", "Generated Content", "FAQs", "Quality Score", "Summary", "Approve/Disapprove", "Published", "Repurpose Bundle", "Video Script Seed", "Secondary Keywords"]


def _content_row_values(content: dict, title: str,
                        secondary_keywords: str = "") -> dict:
    faqs = _get_field(content, "FAQs", [])
    faqs_str = faqs if isinstance(faqs, str) else json.dumps(faqs)

    def _jsonish(field: str) -> str:
        value = _get_field(content, field, "")
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False) if value else ""

    return {
        "Title": title,
        "Generated Content": str(_get_field(content, "Generated Content")),
        "FAQs": faqs_str,
        "Quality Score": str(_get_field(content, "Quality Score")),
        "Summary": str(_get_field(content, "Summary")),
        "Approve/Disapprove": str(_get_field(content, "Approve/Disapprove", "Pending")),
        "Published": str(_get_field(content, "Published", "No")),
        "Repurpose Bundle": _jsonish("Repurpose Bundle"),
        "Video Script Seed": _jsonish("Video Script Seed"),
        # The operator's keyword targets, carried forward: content_briefs is
        # deleted the moment the brief graduates, so without this column the
        # publish step has no sheet source for them.
        "Secondary Keywords": secondary_keywords,
    }


def _row_looks_malformed(existing_row: dict) -> bool:
    """Detects a shifted-columns row: confirmed live, a generated_posts row
    had "Yes" sitting in the Summary column with Published itself empty --
    the Content Generator Agent's own append_row tool call passed too few
    values (skipping Summary and/or Approve/Disapprove), and since
    append_row just writes whatever list it's given positionally, gspread
    mapped everything after the gap one or more columns to the left. A
    meta-description-shaped Summary should never literally be "yes"/"no",
    and Published should never be empty once a row exists."""
    summary_value = str(_get_field(existing_row, "Summary", "")).strip().lower()
    published_value = str(_get_field(existing_row, "Published", "")).strip()
    return summary_value in ("yes", "no") or not published_value


def _clean_hallucinated_links(content: dict) -> dict:
    md = str(_get_field(content, "Generated Content", "") or "")
    if not md or "[" not in md:
        return content
    try:
        v = validate_links(md, check_external_head=True)
    except Exception as e:
        print(f"[content] link validation skipped: {e}")
        return content
    if not v.get("has_invalid"):
        return content
    cleaned = strip_invalid_links(md, v)
    out = dict(content)
    out["Generated Content"] = cleaned
    for bad in v.get("invalid_internal", []):
        print(f"[content] stripped hallucinated internal link {bad.get('raw')} -> slug '{bad.get('slug')}' not in Sanity")
    for bad in v.get("invalid_external", []):
        print(f"[content] stripped hallucinated external link {bad.get('raw')} -> status {bad.get('status')}")
    print(f"[content] link guard: {len(v['invalid_internal'])} internal + {len(v['invalid_external'])} external stripped (kept anchor text)")
    return out


def _brief_secondary_keywords(source_brief: dict) -> str:
    """The operator's keyword targets for the brief the content stage is
    working on, unwrapped from the find_row_by_key payload (a stubbed/mock
    payload may have no "data" wrapper at all). Both the keyword gate and
    the persist step read this exact field from this exact shape, so the
    unwrapping lives here once."""
    return str(_get_field(source_brief.get("data") or {}, "Secondary Keywords")).strip()


def _enforce_keyword_gate(content: dict, source_brief: dict) -> None:
    """Hard gate on the operator-supplied keyword targets (keyword sheet).

    The content stage previously had NO deterministic quality gate: the only
    keyword rule lived in the eval agent's prose score, which never blocks a
    save. A draft that ignored a supplied keyword therefore shipped silently.

    This runs against the draft before anything is persisted. It fails OPEN
    when the brief carried no targets (legacy rows, rows the operator never
    targeted) -- an absent column must never become a blocker, which is
    exactly how the 2026-10-08 featured-image incident deadlocked a post.

    On failure it raises with the per-keyword report: which keyword, how many
    uses, and in which slots, so the operator knows what to fix."""
    from lib.seo_keywords import check_keywords, parse_keywords

    secondary = _brief_secondary_keywords(source_brief)
    keywords, warnings = parse_keywords(secondary)
    for warning in warnings:
        print(f"[content] keyword sheet: {warning}")
    if not keywords:
        return

    body = str(_get_field(content, "Generated Content"))
    report = check_keywords(body, primary="", secondary=keywords)
    print(f"[content] keyword gate: {[(c['keyword'][:28], c['total'], c['min_uses']) for c in report['counts']]}")
    if report["pass"]:
        return

    detail = " | ".join(report["guidance"]) or "no detail"
    raise RuntimeError(
        f"keyword gate failed -- the draft does not use the operator's "
        f"keywords. {detail} Re-run the content stage once the keywords are "
        f"integrated into a heading and the body."
    )


def _content_factcheck_corpus(source_brief: dict, run_result=None) -> list:
    """What a draft's numeric/date claims may be grounded in: the brief row itself, the keyword's research snapshot
    in the ledger (the research_data row is deleted once the brief exists, but its mirror keeps the research), and
    the outputs of the tools this run actually called (search/extract results) - never the model's own prose."""
    import json as _json
    parts: list = []
    data = (source_brief or {}).get("data") if isinstance(source_brief, dict) else None
    if isinstance(data, dict) and data:
        parts.append(_json.dumps(data, ensure_ascii=False, default=str))
    keyword = str(_get_field(data or {}, "Keyword/Topic") or "").strip()
    if keyword:
        try:
            from sqlalchemy import func as _func, select as _select

            from lib.db import KeywordLedger, get_session, init_db
            from lib.store import get_or_create_site
            init_db()
            s = get_session()
            try:
                site = get_or_create_site(s, "", create=False)
                if site is not None:
                    row = s.execute(_select(KeywordLedger).where(
                        KeywordLedger.site_id == site.id,
                        _func.lower(KeywordLedger.keyword) == keyword.lower())).scalars().first()
                    if row is not None and row.research_snapshot:
                        parts.append(_json.dumps(row.research_snapshot, ensure_ascii=False, default=str))
            finally:
                s.close()
        except Exception as e:  # noqa: BLE001 - a missing mirror only weakens the corpus
            print(f"[content] fact-check: research snapshot unavailable ({e})")
    for item in (getattr(run_result, "new_items", None) or []):
        if getattr(item, "type", None) != "tool_call_output_item":
            continue
        out = getattr(item, "output", None)
        text = out if isinstance(out, str) else _json.dumps(out, ensure_ascii=False, default=str)
        # sheet writes echo the draft back; only external evidence counts
        if text and "generated_posts" not in text and "Row appended" not in text:
            parts.append(text[:20000])
    return [p for p in parts if str(p).strip()]


def _enforce_factcheck_gate(content: dict, source_brief: dict, run_result=None) -> dict:
    """PIPE-01: the fact-check gate, in CODE, on the Sheets content path (it used to be only an instruction to the
    model). Every numeric/date claim in the draft must be supported by the corpus above. Unsupported claims raise
    before anything is persisted - the brief stays ungenerated, so a re-run is clean and repeated failures are
    quarantined by the attempts counter. With no research at all the gate warns instead of blocking (nothing to
    check against), matching the SDK approval gate. CONTENT_FACTCHECK=warn reports without blocking; =off skips."""
    from lib.factcheck import gate_factcheck

    mode = (os.environ.get("CONTENT_FACTCHECK") or "block").strip().lower()
    if mode in ("off", "0", "false", "no"):
        return {"skipped": "disabled"}
    body = str(_get_field(content, "Generated Content") or "")
    corpus = _content_factcheck_corpus(source_brief, run_result)
    result = gate_factcheck(body, corpus) if corpus else {"pass": True, "claim_count": 0, "skipped": "no research"}
    if not corpus:
        print("[content] fact-check: no research on file for this brief; claims could not be checked.")
        return result
    print(f"[content] fact-check gate: {result['claim_count']} claim(s), {result['unverified_count']} unsupported")
    if result["pass"] or mode == "warn":
        return result
    shown = "; ".join(f"'{c['claim']}'" for c in result["unverified"][:5])
    more = f" (+{result['unverified_count'] - 5} more)" if result["unverified_count"] > 5 else ""
    raise RuntimeError(
        f"fact-check gate failed -- {result['unverified_count']} claim(s) are not supported by the research on "
        f"file: {shown}{more}. Re-run the content stage; the draft must only state figures the research backs.")


def _ensure_content_persisted(content: dict, source_brief: dict) -> dict:
    """Same fix as _ensure_brief_persisted, for the Content Generator Agent
     -> generated_posts. Returns the persisted row (existing, repaired, or
     freshly appended) so the caller can use it directly for the Discord
     notification instead of blindly trusting "last row = the one just
     generated", which would silently notify about a stale row if the agent
     hadn't actually saved anything.

    Takes the source brief explicitly (it only exists as a local in
    run_content): the append path used to reference `source_brief` with no
    such name in scope here, so whenever the agent generated a full post but
    didn't append the row itself, this deterministic save died with
    `name 'source_brief' is not defined` AFTER paying for the whole
    generation -- found live on the 2026-10-15 content run. The brief's
    keyword targets go into Secondary Keywords on both the append and the
    malformed-row repair path (the repair path previously wrote an empty
    value there)."""
    content = _clean_hallucinated_links(content)
    title = str(_get_field(content, "Title")).strip()
    if not title:
        raise RuntimeError(f"Content output missing Title; cannot persist or verify. Keys seen: {list(content.keys())}")
    secondary_keywords = _brief_secondary_keywords(source_brief)

    existing = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
    existing_row = None
    existing_row_index = None
    if existing.get("status") == "success":
        for i, row in enumerate(existing.get("data", []), start=2):  # row 1 is the header
            if str(_get_field(row, "Title")).strip() == title:
                existing_row = row
                existing_row_index = i

    if existing_row:
        if not _row_looks_malformed(existing_row):
            print(f"[content] generated_posts already has a row for '{title}'; agent saved it correctly.")
            _stamp_created_at("generated_posts", "Title", title)
            return existing_row

        # The agent's own append_row call shipped the wrong shape (too few
        # values, columns shifted). manage_sheet_data_tool can't validate
        # the semantic correctness of a list an agent hands it -- it just
        # writes what it's given. Repair the row by column *name* instead
        # of appending a duplicate.
        print(f"[content] generated_posts row for '{title}' looks malformed (Summary={_get_field(existing_row, 'Summary', '')!r}, Published={_get_field(existing_row, 'Published', '')!r}) -- repairing by column name.")
        correct_values = _content_row_values(content, title, secondary_keywords=secondary_keywords)
        headers_result = manage_sheet_data(worksheet_name="generated_posts", action="get_range", cell_range="1:1")
        header_row = (headers_result.get("data") or [[]])[0] if headers_result.get("status") == "success" else _GENERATED_POSTS_FIELDS
        for field_name, value in correct_values.items():
            if field_name not in header_row:
                continue
            col_index = header_row.index(field_name) + 1
            update_result = manage_sheet_data(
                worksheet_name="generated_posts", action="update_cell",
                row_index=existing_row_index, col_index=col_index, data=value,
            )
            if update_result.get("status") != "success":
                print(f"[content] Warning: failed to repair '{field_name}' for '{title}': {update_result}")
        print(f"[content] Repaired generated_posts row {existing_row_index} for '{title}'.")
        _stamp_created_at("generated_posts", "Title", title)
        return correct_values

    # Self-heal the trailing headers (tactics pack + keyword targets) before
    # the positional append - no-op when they already exist, never shifts
    # existing columns.
    _ensure_column_header("generated_posts", "Repurpose Bundle")
    _ensure_column_header("generated_posts", "Video Script Seed")
    _ensure_column_header("generated_posts", "Secondary Keywords")
    row_values = _content_row_values(
        content, title,
        secondary_keywords=secondary_keywords,
    )
    append_result = manage_sheet_data(
        worksheet_name="generated_posts",
        action="append_row",
        row_values=list(row_values.values()),
    )
    if append_result.get("status") != "success":
        raise RuntimeError(f"Failed to persist content to generated_posts: {append_result}")
    print(f"[content] Appended row to generated_posts for '{title}'.")
    _stamp_created_at("generated_posts", "Title", title)
    return row_values


def _persist_claims_audit(content: dict, title: str, keyword: str) -> None:
    """Appends the claims ledger content_generator_agent returned (its
    Claims Notes field, sourced from get_evaluation_feedback's Notes) to the
    claims_audit worksheet -- in plain code, exactly once, after the agent's
    retry loop has fully exited. Deliberately NOT called from inside the
    agent's own tool-calling loop (see Step 6/6.5 in content_generator_agent's
    instructions and docs/incident_ledger.md E2): a write inside an agent's
    turn can get replayed if run_with_fallback restarts the agent after a
    transient error, which is exactly the bug this structure avoids. A
    missing/empty Claims Notes (evaluation was skipped, or salvaged from raw
    Markdown with no envelope) is expected, not an error -- skip silently
    rather than record a fabricated row."""
    claims_notes = str(_get_field(content, "Claims Notes", "")).strip()
    if not claims_notes:
        return
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    append_result = manage_sheet_data(
        worksheet_name="claims_audit",
        action="append_row",
        row_values=[
            title,
            keyword,
            str(_get_field(content, "Quality Score", "")).strip(),
            claims_notes,
            timestamp,
        ],
    )
    if append_result.get("status") != "success":
        print(f"[content] Warning: failed to save claims_audit row for '{title}': {append_result}")
    else:
        print(f"[content] Saved claims_audit row for '{title}'.")


def _graduate_content_brief(row_index: int, keyword: str) -> None:
    """Kanban-style graduation, symmetric to _graduate_research_row: once
    content exists in generated_posts, the content_briefs row that fed it
    has done its job -- delete it outright. row_index is captured BEFORE
    the agent runs (content_generator_agent's own JSON output doesn't
    reliably echo back Keyword/Topic, only Title, which isn't guaranteed
    identical) by pre-fetching the same row the agent's own
    find_row_by_key(Generated="No") lookup will pick -- safe as long as
    only one run touches content_briefs at a time, which the workflow's
    concurrency group now guarantees."""
    delete_result = manage_sheet_data(
        worksheet_name="content_briefs", action="delete_row", row_index=row_index,
    )
    if delete_result.get("status") != "success":
        print(f"[content] Warning: failed to remove content_briefs row {row_index} for '{keyword}': {delete_result}")
    else:
        print(f"[content] Removed content_briefs row {row_index} for '{keyword}' (content generated).")


_CLAIMS_AUDIT_HEADERS = ["Title", "Keyword/Topic", "Quality Score", "Claims Notes", "Timestamp"]


def _quarantine_content_brief(row_index: int, keyword: str) -> bool:
    """Mark a poison brief so the next run takes the next one: its `Generated` cell becomes "Quarantined", which the
    generator's own find_row_by_key(Generated="No") lookup then skips (PIPE-05). The row is kept, not deleted, so the
    operator can read it, fix it and set the cell back to "No"."""
    headers = manage_sheet_data(worksheet_name="content_briefs", action="get_row", row_index=1)
    cols = headers.get("data") if headers.get("status") == "success" else None
    if not cols or "Generated" not in cols:
        return False
    res = manage_sheet_data(worksheet_name="content_briefs", action="update_cell",
                            row_index=row_index, col_index=cols.index("Generated") + 1, data="Quarantined")
    return res.get("status") == "success"


async def run_content() -> None:
    """Content stage with attempt counting: a brief that fails MAX times is quarantined instead of blocking the queue
    (and costing a generation) every day."""
    from lib import attempts

    peek = manage_sheet_data(worksheet_name="content_briefs", action="find_row_by_key",
                             key_column="Generated", key_value="No")
    row_index, keyword = None, ""
    if peek.get("status") == "success" and peek.get("found"):
        row_index = peek.get("row_index")
        keyword = str(_get_field(peek.get("data") or {}, "Keyword/Topic")).strip()
    try:
        await _run_content_inner()
    except Exception as exc:
        if keyword:
            count = attempts.record_failure("content", keyword, str(exc))
            if count >= attempts.max_failures() and row_index is not None:
                done = _quarantine_content_brief(row_index, keyword)
                _notify_discord_status(
                    "content", success=False,
                    detail=f"Brief '{keyword}' failed {count} times and was "
                           f"{'quarantined (Generated=Quarantined)' if done else 'NOT quarantined (sheet update failed)'}; "
                           "the next run will take the next brief. Fix or delete it, then set Generated back to No.")
        raise
    else:
        if keyword:
            attempts.clear("content", keyword)


async def _run_content_inner() -> None:
    # Reset internal links counter so this stage gets its own budget
    reset_internal_links_counter()

    # _persist_claims_audit (below, called after content_generator_agent
    # returns) needs this worksheet to exist -- manage_sheet_data has no
    # auto-create (see ensure_worksheet_exists's docstring). Same
    # self-healing-schema pattern already used for repurposed_content below.
    if not ensure_worksheet_exists("claims_audit", _CLAIMS_AUDIT_HEADERS):
        print("[content] Warning: failed to ensure claims_audit worksheet exists; the claims ledger step may fail non-fatally.")

    source_brief = manage_sheet_data(
        worksheet_name="content_briefs", action="find_row_by_key",
        key_column="Generated", key_value="No",
    )
    source_row_index = None
    source_keyword = ""
    if source_brief.get("status") == "success" and source_brief.get("found"):
        source_row_index = source_brief.get("row_index")
        source_keyword = str(_get_field(source_brief.get("data") or {}, "Keyword/Topic")).strip()

    result = await custom_runner.run_with_fallback(
        content_generator_agent,
        "Generate content based on the first available brief that is not generated yet from the content_briefs worksheet and add it to the generated_posts worksheet.",
        max_turns=MAX_TURNS,
    )
    output = str(getattr(result, "final_output", result))
    print(f"[content] result: {output}")

    if _is_benign_empty(output):
        return

    parsed = _parse_agent_json(output)
    if parsed is not None:
        if _get_field(parsed, "status") == "error":
            raise RuntimeError(f"Content stage failed: {output}")
    else:
        # Not JSON at all -- try to salvage a raw Markdown post before
        # treating this as a genuine failure. Confirmed live: a fallback
        # model sometimes skips the documented JSON envelope entirely and
        # just returns the finished post as plain text.
        parsed = _extract_content_from_markdown(output)
        if parsed is None:
            # Still not salvageable as text -- before giving up, check
            # whether the agent's own tool calls already saved everything
            # correctly (confirmed live for the brief stage: a model can
            # execute append_row successfully and then just summarize the
            # result as a plain sentence with nothing to parse at all).
            if _tool_call_succeeded(result, "Row appended to generated_posts"):
                print("[content] Final answer wasn't JSON/Markdown, but generated_posts was already updated via a real tool call -- reading back the saved row.")
                records = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
                if records.get("status") == "success" and records.get("data"):
                    last_row = records["data"][-1]
                    _stamp_created_at("generated_posts", "Title", str(last_row.get("Title", "")).strip())
                    # The row is already saved, so the fact-check cannot block it here; it must not pass silently.
                    try:
                        _enforce_factcheck_gate(last_row, source_brief, result)
                    except RuntimeError as gate_exc:
                        _notify_discord_status("content", success=False,
                                               detail=f"Saved by the agent, but {gate_exc} Review before approving.")
                    _notify_discord(
                        title=last_row.get("Title", "Untitled"),
                        summary=last_row.get("Summary", ""),
                        content=last_row.get("Generated Content", ""),
                        faqs=last_row.get("FAQs", ""),
                    )
                if source_row_index is not None:
                    _graduate_content_brief(source_row_index, source_keyword)
                return
            if _looks_like_unexecuted_tool_call(output):
                raise RuntimeError(
                    "Content stage failed: model returned an unexecuted tool call instead of "
                    f"content (no post to salvage) -- retry the stage. Raw: {output}"
                )
            raise RuntimeError(f"Content stage failed: {output}")
        print("[content] Agent returned raw Markdown instead of the JSON envelope; salvaged it instead of discarding a completed post.")

    # HARD GATE (keyword targets). This stage had no deterministic quality
    # gate at all until now -- the only keyword rule lives in the eval agent's
    # opinion. Operator-supplied keywords are checked here BEFORE anything is
    # persisted, so a draft that misses a target never reaches
    # generated_posts. The row stays ungenerated and ungraduated, which makes
    # a re-run clean.
    _enforce_keyword_gate(parsed, source_brief)
    _enforce_factcheck_gate(parsed, source_brief, result)

    persisted_row = _ensure_content_persisted(parsed, source_brief)
    _persist_claims_audit(parsed, str(persisted_row.get("Title", "")).strip(), source_keyword)
    if source_row_index is not None:
        _graduate_content_brief(source_row_index, source_keyword)
    _notify_discord(
        title=persisted_row.get("Title", "Untitled"),
        summary=persisted_row.get("Summary", ""),
        content=persisted_row.get("Generated Content", ""),
        faqs=persisted_row.get("FAQs", ""),
    )


async def run_post() -> None:
    reset_internal_links_counter()
    result = await run_posting_workflow()
    print(f"[post] result: {result}")
    item = str((result or {}).get("source_keyword_topic") or "").strip() if isinstance(result, dict) else ""
    if isinstance(result, dict) and result.get("status") == "error":
        # PIPE-05: count the failure against the post; at QUEUE_MAX_FAILURES the next run skips it.
        if item:
            from lib import attempts
            try:
                count = attempts.record_failure("post", item, str(result.get("error") or ""))
                if count >= attempts.max_failures():
                    _notify_discord_status(
                        "post", success=False,
                        detail=f"'{item}' failed {count} times and is now skipped by the post stage "
                               f"(quarantined) - fix it, then clear it by publishing it manually.")
            except Exception as exc:  # noqa: BLE001
                print(f"[post] could not record the failure: {exc}")
        raise RuntimeError(f"Posting stage failed: {result.get('error')}")
    if item and isinstance(result, dict) and result.get("status") == "completed":
        try:
            from lib import attempts
            attempts.clear("post", item)
        except Exception:  # noqa: BLE001
            pass

    if isinstance(result, dict) and result.get("image_source"):
        _stamp_image_source(
            str(result.get("source_keyword_topic") or "").strip() or str(result.get("title") or "").strip(),
            str(result.get("image_source") or ""),
        )

    if isinstance(result, dict) and result.get("post_url") and notification_enabled("notify_on_publish"):
        webhook_url = discord_webhook_url()
        if webhook_url:
            title = result.get("title") or "Untitled"
            if result.get("needs_image"):
                # A Sanity post without mainImage/alt cannot leave Draft --
                # the schema marks both required, so calling this "Published"
                # would be a lie that hides the post that needs fixing.
                content = (
                    f"⚠️ **{title}** was created in Sanity **without a featured "
                    f"image** -- Studio blocks publishing it (mainImage + alt "
                    f"are required).\n{result['post_url']}\n"
                    f"Add an image in Studio (or rerun the post stage once the "
                    f"featured-image provider recovers) to publish."
                )
            else:
                content = f"🌐 Published **{title}**\n{result['post_url']}"
            try:
                _post_discord_message(webhook_url, content)
            except Exception as e:
                print(f"Failed to send Discord publish notification: {e}")


_EDIT_CONTENT_FENCE_RE = re.compile(r"^```(?:markdown)?\s*\n?|\n?```\s*$")
_TITLE_NORMALIZE_RE = re.compile(r"[^a-z0-9 ]")


def _normalize_title(title: str) -> str:
    return _TITLE_NORMALIZE_RE.sub("", str(title).lower()).strip()


def _find_sanity_post_fuzzy(title: str, sanity_posts: list) -> Optional[dict]:
    """Finds the live Sanity doc matching a title we only know approximately
    -- e.g. from generated_posts, whose Title can diverge from what actually
    got published (the Preparation Agent can rephrase/optimize the title at
    publish time). An exact GROQ match (find_post_by_title) silently returns
    nothing whenever that happens; this scores every live post's title
    against ours (substring match, else normalized similarity ratio) and
    returns the best match above a confidence floor, same rotation/index
    input as _get_sanity_post_index."""
    import difflib

    needle = _normalize_title(title)
    if not needle:
        return None
    best, best_ratio = None, 0.0
    for post in sanity_posts:
        candidate = _normalize_title(post.get("title", ""))
        if not candidate:
            continue
        ratio = 1.0 if (needle in candidate or candidate in needle) else difflib.SequenceMatcher(None, needle, candidate).ratio()
        if ratio > best_ratio:
            best, best_ratio = post, ratio
    return best if best_ratio >= 0.6 else None


async def run_edit_post() -> None:
    """Applies a single, targeted edit to an existing post's content instead
    of the blunt approve/disapprove-only workflow -- requested so a specific
    wording/fact fix doesn't require regenerating (and re-reviewing) the
    whole post. Triggered by the Discord bot's edit_post_content_tool via
    workflow_dispatch with EDIT_TITLE/EDIT_INSTRUCTION inputs; runs here
    (rather than in the bot itself) so it can reuse the same SanityAdapter/
    markdown-to-Portable-Text conversion the pipeline already has, instead of
    the bot duplicating that non-trivial conversion logic."""
    title_reference = os.environ.get("EDIT_TITLE", "").strip()
    edit_instruction = os.environ.get("EDIT_INSTRUCTION", "").strip()
    if not title_reference or not edit_instruction:
        raise RuntimeError("edit_post stage requires EDIT_TITLE and EDIT_INSTRUCTION to both be set.")

    records = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
    if records.get("status") != "success":
        raise RuntimeError(f"Failed to read generated_posts: {records}")

    needle = title_reference.strip().lower()
    match_index = None
    match_row = None
    for i, row in enumerate(records.get("data", []), start=2):  # row 1 is the header
        if needle in str(row.get("Title", "")).strip().lower():
            match_index = i
            match_row = row
            break

    # Sanity fallback: posts published before this pipeline tracked a
    # Generated Content column (or edited directly in Studio) have no
    # generated_posts row at all -- confirmed live, this repeatedly blocked
    # editing the exact post search_performance_review flagged, with a
    # confusing "not found" error and no indication why. Sanity is the only
    # universal source of truth for "what actually exists" (see list_posts'
    # docstring for the same lesson learned earlier this session), so fall
    # back to it instead of just failing.
    sanity_fallback_doc_id = None
    if match_row is None:
        from lib.sanity_adapter import SanityAdapter
        sanity = SanityAdapter(
            project_id=os.environ["SANITY_PROJECT_ID"],
            dataset=os.environ.get("SANITY_DATASET") or "production",
            token=os.environ["SANITY_API_TOKEN"],
        )
        sanity_doc = _find_sanity_post_fuzzy(title_reference, sanity.list_posts())
        if not sanity_doc or not sanity_doc.get("_id"):
            raise RuntimeError(
                f"No post matching '{title_reference}' found in generated_posts, and no live "
                f"Sanity post matched it either. If you're sure of the title, try the exact "
                f"published title (as shown in Sanity/Search Console), not a paraphrase."
            )
        full_doc = sanity.get_post_content_markdown(sanity_doc["_id"])
        if not full_doc or not full_doc.get("content_markdown", "").strip():
            raise RuntimeError(
                f"Found live Sanity post '{sanity_doc.get('title')}' but couldn't read its "
                f"content back out to edit it (empty or unparseable)."
            )
        sanity_fallback_doc_id = sanity_doc["_id"]
        title = full_doc["title"]
        current_content = full_doc["content_markdown"]
        summary = full_doc.get("summary", "")
        faqs = json.dumps(full_doc.get("faqs", []))
        print(f"[edit_post] No generated_posts row for '{title_reference}' -- editing live Sanity doc {sanity_fallback_doc_id} directly instead.")
    else:
        title = str(match_row.get("Title", "")).strip()
        current_content = str(match_row.get("Generated Content", ""))
        summary = str(match_row.get("Summary", "")).strip()
        faqs = str(match_row.get("FAQs", "")).strip()
        if not current_content.strip():
            raise RuntimeError(f"Post '{title}' has no content to edit.")

    edit_result = await custom_runner.run_with_fallback(
        post_editor_agent,
        (
            f"Title: {title}\n"
            f"Summary: {summary}\n"
            f"FAQs: {faqs}\n\n"
            f"Here is the current blog post content (Markdown):\n\n{current_content}\n\n"
            f"Apply ONLY this specific edit, and nothing else: {edit_instruction}\n\n"
            "Preserve everything else exactly as-is -- structure, headings, all links, tone, "
            "and overall length. Follow the same writing-quality bar and self-evaluation process "
            "described in your instructions for whatever new/changed text you write. Return ONLY "
            "the complete revised Markdown content, with no preamble, no explanation, no code fence."
        ),
        # More tool calls now (author context, evaluation, possibly internal-link
        # lookup, plus up to 3 evaluation rounds) than the old tools=[] version needed.
        max_turns=12,
    )
    new_content = str(getattr(edit_result, "final_output", edit_result)).strip()
    new_content = _EDIT_CONTENT_FENCE_RE.sub("", new_content).strip()
    # A drastically shorter response is much more likely a refusal/summary
    # than a genuine edit -- refuse to overwrite good content with it.
    if len(new_content) < 0.5 * len(current_content):
        raise RuntimeError(
            f"Post Editor Agent's output ({len(new_content)} chars) is suspiciously short "
            f"next to the original ({len(current_content)} chars); aborting rather than risk "
            f"corrupting '{title}'. Raw: {new_content[:300]}"
        )

    if sanity_fallback_doc_id is None:
        headers_result = manage_sheet_data(worksheet_name="generated_posts", action="get_range", cell_range="1:1")
        header_row = (headers_result.get("data") or [[]])[0] if headers_result.get("status") == "success" else _GENERATED_POSTS_FIELDS
        if "Generated Content" not in header_row:
            raise RuntimeError("'Generated Content' column not found in generated_posts headers.")
        update_result = manage_sheet_data(
            worksheet_name="generated_posts", action="update_cell",
            row_index=match_index, col_index=header_row.index("Generated Content") + 1,
            data=new_content,
        )
        if update_result.get("status") != "success":
            raise RuntimeError(f"Failed to save edited content to generated_posts: {update_result}")
        print(f"[edit_post] Updated Generated Content for '{title}' in generated_posts (row {match_index}).")

    sanity_note = ""
    # sanity_fallback_doc_id means we read this post FROM Sanity in the
    # first place -- it's definitionally published, so always patch it back,
    # same as the sheet path does when Published == "Yes".
    if sanity_fallback_doc_id or str((match_row or {}).get("Published", "")).strip().lower() == "yes":
        from lib.sanity_adapter import SanityAdapter
        try:
            sanity = SanityAdapter(
                project_id=os.environ["SANITY_PROJECT_ID"],
                dataset=os.environ.get("SANITY_DATASET") or "production",
                token=os.environ["SANITY_API_TOKEN"],
            )
            if sanity_fallback_doc_id:
                doc = {"_id": sanity_fallback_doc_id, "title": title}
            else:
                doc = sanity.find_post_by_title(title)
                if not doc or not doc.get("_id"):
                    # Exact match missed -- fall back to fuzzy matching against
                    # every live post's title, since the sheet's Title can
                    # diverge from what actually got published (see
                    # _find_sanity_post_fuzzy docstring).
                    doc = _find_sanity_post_fuzzy(title, sanity.list_posts())
            if doc and doc.get("_id"):
                patch_result = sanity.update_post_content(doc["_id"], new_content)
                if patch_result.get("success"):
                    sanity_note = " Live Sanity document updated too."
                    print(f"[edit_post] Patched live Sanity doc {doc['_id']} (matched title '{doc.get('title', title)}').")
                else:
                    sanity_note = f" WARNING: the live Sanity patch failed: {patch_result.get('error')}"
                    print(f"[edit_post] Warning: Sanity patch failed: {patch_result.get('error')}")
            else:
                sanity_note = " WARNING: post is marked Published but no matching live Sanity document was found by title -- the live site was NOT updated."
                print(f"[edit_post] Warning: could not find a live Sanity doc titled '{title}' (exact or fuzzy).")
        except Exception as e:
            sanity_note = f" WARNING: updating the live Sanity document failed: {e}"
            print(f"[edit_post] Warning: Sanity update raised an exception: {e}")

    webhook_url = discord_webhook_url()
    if webhook_url:
        try:
            _post_discord_message(webhook_url, f"✏️ Edited **{title}**: {edit_instruction}{sanity_note}")
        except Exception as e:
            print(f"Failed to send Discord edit notification: {e}")


FRESHNESS_SWEEP_MIN_AGE_DAYS = 90


async def run_freshness_sweep() -> None:
    """Finds the published post most overdue for a freshness check (never
    checked before, or checked longest ago -- see _select_review_candidate)
    and fact-checks a few time-sensitive claims against the live web --
    confirmed directly necessary by this session's own research work, where
    pricing/availability figures for AI models drifted meaningfully within
    weeks. Detection only: does NOT auto-apply an edit. edit_post only ever
    runs on an explicit human-specified title+instruction, and every other
    publish-affecting action in this pipeline (draft approval, topic
    approval, publish itself) goes through a human first -- an LLM
    fact-check that's wrong would silently corrupt an already-live post if
    this auto-applied, so a finding is posted to Discord as a suggestion
    instead, for the reviewer to apply via /edit (or chat) if they agree.

    Age comes from Sanity's real _createdAt (via _get_sanity_post_index),
    not a sheet timestamp -- includes posts published long before this
    pipeline tracked anything itself, not just ones with a sheet-side
    "Created At" stamp. Rotates through the whole catalog over multiple
    runs via a "Last Freshness Check" column instead of re-picking the same
    post every time."""
    records = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
    if records.get("status") != "success":
        raise RuntimeError(f"Failed to read generated_posts: {records}")

    webhook_url = discord_webhook_url()

    def _notify(text: str) -> None:
        if not webhook_url:
            return
        try:
            _post_discord_message(webhook_url, text)
        except Exception as e:
            print(f"Failed to send Discord freshness-sweep notification: {e}")

    sanity_index = _get_sanity_post_index()
    candidate = _select_review_candidate(
        records.get("data", []), sanity_index, "Last Freshness Check", min_age_days=FRESHNESS_SWEEP_MIN_AGE_DAYS,
    )
    if candidate is None:
        msg = f"No published posts eligible right now (needs to be {FRESHNESS_SWEEP_MIN_AGE_DAYS}+ days old)."
        print(f"[freshness_sweep] {msg}")
        _notify(f"🕰️ Freshness sweep: {msg}")
        return

    title = str(candidate.get("Title", "")).strip()
    content = str(candidate.get("Generated Content", ""))
    # Stamp before the actual check, not after -- so a genuine crash mid-run
    # doesn't leave this exact post stuck being re-selected forever; the
    # next scheduled run naturally rotates to a different one instead.
    _stamp_check_column("generated_posts", "Title", title, "Last Freshness Check")

    if not content:
        from lib.sanity_adapter import SanityAdapter
        try:
            sanity = SanityAdapter(
                project_id=os.environ["SANITY_PROJECT_ID"],
                dataset=os.environ.get("SANITY_DATASET") or "production",
                token=os.environ["SANITY_API_TOKEN"],
            )
            doc = _find_sanity_post_fuzzy(title, sanity.list_posts())
            if doc and doc.get("_id"):
                full_doc = sanity.get_post_content_markdown(doc["_id"])
                if full_doc and full_doc.get("content_markdown", "").strip():
                    content = full_doc["content_markdown"].strip()
                    print(f"[freshness_sweep] Fetched content for '{title}' directly from live Sanity doc.")
        except Exception as e:
            print(f"[freshness_sweep] Failed to fetch content from Sanity for '{title}': {e}")

    if not content:
        msg = f"Picked '{title}' but it has no saved content; skipped."
        print(f"[freshness_sweep] {msg}")
        _notify(f"🕰️ Freshness sweep: {msg}")
        _log_freshness_sweep(title, "skipped", "No saved content available")
        return

    print(f"[freshness_sweep] Checking '{title}' for stale claims.")
    # --- Jev freshness gate (F3, 70-500ms, saves LLM call on current posts) ---
    # Score staleness + Noul needs_update in one batched call (patterns.md). If both indicate current, skip expensive freshness_check_agent LLM.
    try:
        # age from sanity_index if available; else use sheet Created At fallback
        sanity_info = sanity_index.get(title) or {}
        created_at = sanity_info.get("created_at")
        age_days = (datetime.now(timezone.utc) - created_at).days if created_at else 120  # default to eligible age if unknown
        jev_state = {"title": title, "content": content[:30000], "age_days": age_days}
        jev_questions = {
            "staleness": {"type": "score", "instructions": "How stale is this content?", "criteria": ["Current: accurate and fresh", "Needs refresh soon: minor updates available", "Outdated: price/version/availability changed or misleading"]},
            "needs_update": {"type": "noul", "instructions": "Does `content` need an update given `age_days`? Flag only specific outdated facts (price, version, availability), not general rewriting."},
        }
        jev_resp = await call_jev(jev_state, jev_questions)
        staleness = float(getattr(jev_resp.answers["staleness"], "score", 0))
        needs_up_noul = float(getattr(jev_resp.answers["needs_update"], "noul", 0))
        conf = float(getattr(jev_resp.answers["staleness"], "confidence", 0) or 0)
        print(f"[freshness_sweep] Jev gate: staleness={staleness:.2f} needs_update={needs_up_noul:.2f} conf={conf:.2f} usage={jev_resp.usage.model_dump()}")
        # If Jev says current (score <1.0) and low need to update (<0.65), and confident, skip LLM
        if staleness < 1.0 and needs_up_noul < 0.65 and conf >= 0.6:
            msg = f"Checked '{title}' -- Jev gate says current (staleness {staleness:.2f}, no update needed), skipped LLM check."
            print(f"[freshness_sweep] {msg}")
            _notify(f"🕰️ Freshness sweep: {msg}")
            _log_freshness_sweep(title, "current", f"Jev gate: current (staleness={staleness:.2f})")
            return
    except JevError as e:
        print(f"[freshness_sweep] Jev gate fallback (proceed to LLM): {e}")
    except Exception as e:
        print(f"[freshness_sweep] Jev gate unexpected fallback: {e}")

    result = await custom_runner.run_with_fallback(
        freshness_check_agent,
        f"Here is a published post titled '{title}':\n\n{content}",
        max_turns=10,
    )
    output = str(getattr(result, "final_output", result)).strip()
    parsed = _parse_agent_json(output)
    if parsed is None or _get_field(parsed, "status") != "needs_update":
        msg = f"Checked '{title}' -- looks current, no action needed."
        print(f"[freshness_sweep] {msg}")
        _notify(f"🕰️ Freshness sweep: {msg}")
        _log_freshness_sweep(title, "current", "Content is current, no action needed")
        return

    suggested_edit = str(_get_field(parsed, "suggested_edit", "")).strip()
    reason = str(_get_field(parsed, "reason", "")).strip()
    print(f"[freshness_sweep] Flagged '{title}': {reason}")
    _log_freshness_sweep(title, "needs_update", reason, suggested_edit)

    if suggested_edit:
        _notify(
            f"🕰️ **Freshness check flagged a possibly outdated post:** {title}\n"
            f"**Why:** {reason}\n"
            f"**Suggested edit:** {suggested_edit}\n\n"
            "Use `/edit` (or ask me in chat) with this title to apply it if you agree."
        )


_REPURPOSED_CONTENT_HEADERS = ["Keyword/Topic", "Title", "Post URL", "LinkedIn Post", "Reddit Summary", "Image Prompt", "Created At"]


def _get_successful_published_posts() -> list:
    # Postgres mode (spec 3b): published_posts is an unmapped worksheet, so
    # a Sheets-off instance would get an empty read back. Derive the same
    # rows from articles with status=published instead -- repurpose/review
    # gates key off Keyword/Topic + Post URL + a blank Error cell.
    try:
        from tools.sheet_tool import _pg_reads, _pg_site
    except Exception:
        _pg_reads, _pg_site = None, None
    if _pg_reads is not None and _pg_reads():
        from lib.db import Article, KeywordLedger, get_session, init_db
        from sqlalchemy import select as _select
        init_db()
        session = get_session()
        try:
            site = _pg_site(session)
            if site is None:
                return []
            articles = session.execute(
                _select(Article).where(
                    Article.site_id == site.id, Article.status == "published")
                .order_by(Article.id.asc())).scalars()
            rows = []
            for a in articles:
                meta = a.meta or {}
                keyword = ""
                if a.keyword_id:
                    kw = session.get(KeywordLedger, a.keyword_id)
                    keyword = (kw.keyword if kw is not None else "") or ""
                rows.append({
                    "Keyword/Topic": keyword or a.title,
                    "Title": a.title,
                    "Post URL": str(meta.get("wp_url") or meta.get("post_url") or ""),
                    "Error": "",
                })
            return rows
        finally:
            session.close()
    published = manage_sheet_data(worksheet_name="published_posts", action="get_all_records")
    if published.get("status") != "success":
        raise RuntimeError(f"Failed to read published_posts: {published}")
    return [r for r in published.get("data", []) if not str(r.get("Error", "")).strip()]


def _get_repurposed_topics() -> set:
    repurposed = manage_sheet_data(worksheet_name="repurposed_content", action="get_all_records")
    if repurposed.get("status") != "success":
        return set()
    return {str(r.get("Keyword/Topic", "")).strip() for r in repurposed.get("data", [])}


async def _draft_repurposed_content(topic: str, title: str, post_url: str) -> None:
    """Drafts LinkedIn + Reddit-style copy for one specific post (identified
    by the user, not auto-picked -- see run_repurpose) and posts it to
    Discord for the user to copy/use manually. This is the reduced v1 scope
    of the "Publisher and Repurposer Agent" originally planned in
    docs/overview.md/README.md but never built -- drafting only, no direct
    platform API posting (LinkedIn/Reddit API access is a meaningfully
    bigger scope increase, deliberately deferred). Writes to the
    repurposed_content worksheet."""
    posts = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
    content = ""
    if posts.get("status") == "success":
        for row in posts.get("data", []):
            if str(row.get("Title", "")).strip() == topic:
                content = str(row.get("Generated Content", ""))
                break

    if not content:
        raise RuntimeError(f"Could not find Generated Content for '{topic}' in generated_posts.")

    print(f"[repurpose] Drafting repurposed copy for '{title}'.")
    result = await custom_runner.run_with_fallback(
        repurposing_agent,
        f"Title: {title}\nURL: {post_url}\n\nContent:\n{content}",
        max_turns=8,
    )
    output = str(getattr(result, "final_output", result)).strip()
    parsed = _parse_agent_json(output)
    if parsed is None or _get_field(parsed, "status") != "success":
        raise RuntimeError(f"Repurposing Agent failed to produce usable output: {output[:300]}")

    linkedin_post = str(_get_field(parsed, "linkedin_post", "")).strip()
    reddit_summary = str(_get_field(parsed, "reddit_summary", "")).strip()
    image_prompt = str(_get_field(parsed, "image_prompt", "")).strip()
    if not linkedin_post or not reddit_summary:
        raise RuntimeError(f"Repurposing Agent output missing linkedin_post/reddit_summary: {output[:300]}")

    if not ensure_worksheet_exists("repurposed_content", _REPURPOSED_CONTENT_HEADERS):
        print("[repurpose] Warning: failed to ensure repurposed_content worksheet exists; skipping save.")
    else:
        append_result = manage_sheet_data(
            worksheet_name="repurposed_content", action="append_row",
            row_values=[topic, title, post_url, linkedin_post, reddit_summary, image_prompt, _timestamp_now()],
        )
        if append_result.get("status") != "success":
            print(f"[repurpose] Warning: failed to save to repurposed_content: {append_result}")

    webhook_url = discord_webhook_url()
    if webhook_url:
        try:
            _post_discord_message(webhook_url, f"📢 **Repurposed content ready for:** {title}\n{post_url}\n_Drafts only -- copy/paste and post manually, no auto-posting yet._")
            for label, body in (("LinkedIn", linkedin_post), ("Reddit", reddit_summary)):
                chunks = _chunk_for_discord(body)
                for i, chunk in enumerate(chunks, start=1):
                    prefix = f"**{label} ({i}/{len(chunks)})**\n\n" if len(chunks) > 1 else f"**{label}**\n\n"
                    _post_discord_message(webhook_url, prefix + chunk)
            if image_prompt:
                _post_discord_message(webhook_url, f"**🎨 Image prompt**\n\n{image_prompt}")
        except Exception as e:
            print(f"Failed to send Discord repurpose notification: {e}")
    print(f"[repurpose] Drafted and saved repurposed content for '{title}'.")


async def run_repurpose() -> None:
    """Two modes, matching how run_edit_post is parameterized:

    - REPURPOSE_TITLE not set (the normal scheduled path): RECOMMENDS
      candidates only -- lists every successfully published post that
      hasn't been repurposed yet (title + URL) in one Discord message, and
      does NOT draft anything. Per explicit request: the user decides which
      posts get repurposed, this pipeline doesn't auto-pick and draft for
      them unprompted.
    - REPURPOSE_TITLE set (dispatched by repurpose_content_tool/`/repurpose`
      with a title the user picked): drafts LinkedIn/Reddit copy for that
      ONE specific post via _draft_repurposed_content, regardless of
      whether it's already in repurposed_content -- an explicit request to
      repurpose a specific post again is honored, not silently skipped."""
    requested_title = os.environ.get("REPURPOSE_TITLE", "").strip()
    successful = _get_successful_published_posts()
    if not successful:
        print("[repurpose] No successfully published posts found.")
        return

    if requested_title:
        needle = requested_title.lower()
        match = next(
            (row for row in successful if needle in str(row.get("Keyword/Topic", "")).strip().lower()),
            None,
        )
        if match is None:
            raise RuntimeError(f"No published post matching '{requested_title}' found in published_posts.")
        topic = str(match.get("Keyword/Topic", "")).strip()
        post_url = str(match.get("Post URL", "")).strip()
        await _draft_repurposed_content(topic, topic, post_url)
        return

    already_done = _get_repurposed_topics()
    # Newest first (published_posts rows are appended in publish order) so
    # the most timely candidates are recommended first.
    candidates = [
        row for row in reversed(successful)
        if str(row.get("Keyword/Topic", "")).strip() and str(row.get("Keyword/Topic", "")).strip() not in already_done
    ]
    if not candidates:
        print("[repurpose] Every successfully published post has already been repurposed.")
        return

    print(f"[repurpose] Recommending {len(candidates)} not-yet-repurposed post(s).")

    # Summary lookup for the angle suggestions below, sourced from Sanity
    # (every published post has one) rather than the generated_posts sheet.
    # Confirmed live: the sheet-based version silently produced NO angle for
    # any post not tracked in generated_posts -- the exact same class of gap
    # as _select_review_candidate_from_sanity was built to fix -- with
    # nothing printed to explain why, since the code just quietly skipped
    # the `if summary:` block. Falls back to the sheet only if Sanity has
    # nothing for that title (belt-and-suspenders, not expected to matter).
    sanity_index_for_summaries = _get_sanity_post_index()
    summaries: Dict[str, str] = {t: info.get("summary", "") for t, info in sanity_index_for_summaries.items() if info.get("summary")}
    if len(summaries) < len(sanity_index_for_summaries):
        posts = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
        if posts.get("status") == "success":
            for row in posts.get("data", []):
                t = str(row.get("Title", "")).strip()
                if t and not summaries.get(t):
                    summaries[t] = str(row.get("Summary", "")).strip()

    webhook_url = discord_webhook_url()
    if webhook_url:
        lines = ["**📢 Posts ready to repurpose** (not yet done):"]
        for row in candidates[:10]:
            title = row.get("Keyword/Topic", "").strip()
            entry = f"• **{title}**\n  {row.get('Post URL', '').strip()}"

            # Best-effort: a cheap suggested angle per candidate, so the
            # decision of *whether* to repurpose something doesn't require
            # already reading the full drafted copy. A failure here just
            # means no angle line for that one candidate, not a stage failure.
            summary = summaries.get(title, "")
            if not summary:
                print(f"[repurpose] No summary found for '{title}' (checked Sanity and the sheet); skipping its angle suggestion.")
            else:
                try:
                    angle_result = await custom_runner.run_with_fallback(
                        repurpose_angle_agent,
                        f"Title: {title}\nSummary: {summary}",
                        max_turns=3,
                    )
                    angle = str(getattr(angle_result, "final_output", angle_result)).strip()
                    if angle:
                        entry += f"\n  💡 _{angle}_"
                except Exception as e:
                    print(f"[repurpose] Warning: failed to generate angle for '{title}': {e}")

            lines.append(entry)
        lines.append("\nAsk me (or `/repurpose`) with the title of the one you want -- I only draft the ones you pick.")
        try:
            for chunk in _chunk_for_discord("\n".join(lines)):
                _post_discord_message(webhook_url, chunk)
        except Exception as e:
            print(f"Failed to send Discord repurpose recommendation: {e}")


SEARCH_PERFORMANCE_MIN_IMPRESSIONS = 20
SEARCH_PERFORMANCE_LOW_CTR = 0.01  # 1%
SEARCH_PERFORMANCE_HIGH_POSITION = 15  # roughly "page 2 or worse"
SEARCH_PERFORMANCE_MIN_AGE_DAYS = 35  # needs a full 28-day GSC window post-publish, plus buffer

# In-memory set of titles already checked in this process run. Prevents
# re-selection when stamping no-ops (no generated_posts row exists).
_search_perf_already_checked: set = set()


async def run_search_performance_review() -> None:
    """Checks the published post most overdue for a performance review
    (never checked before, or checked longest ago -- see
    _select_review_candidate_from_sanity) against real Google Search
    Console data and flags it if the data suggests a specific, fixable
    problem: meaningful impressions but low CTR (a title/meta description
    that isn't earning clicks) or meaningful impressions but a poor average
    position (a content depth/authority gap, not a snippet problem). Same
    detect-and-suggest pattern as run_freshness_sweep -- never auto-applies,
    posts a suggested /edit for the reviewer to apply if they agree.

    Candidates come directly from Sanity's live post list, not the
    generated_posts sheet -- confirmed live, some published posts (ones
    from before this pipeline's sheet-tracking existed, or added directly
    in Sanity Studio) have no sheet row at all, and a sheet-row-driven
    selection could never see them regardless of how age was sourced. Only
    title/slug/age is needed here (no body content, unlike freshness_sweep),
    all of which Sanity's own _createdAt provides. Rotates through the whole
    catalog over multiple runs via a "Last Performance Check" sheet column
    (best-effort -- posts without a matching sheet row just can't persist a
    stamp, see _select_review_candidate_from_sanity)."""
    from lib.search_console import find_striking_distance_queries, get_page_country_device_breakdown, get_page_performance

    webhook_url = discord_webhook_url()

    def _notify(text: str) -> None:
        if not webhook_url:
            return
        try:
            _post_discord_message(webhook_url, text)
        except Exception as e:
            print(f"Failed to send Discord search-performance notification: {e}")

    sanity_index = _get_sanity_post_index()
    if not sanity_index:
        msg = "Couldn't load the live post list from Sanity this run; nothing to check."
        print(f"[search_performance_review] {msg}")
        _notify(f"📊 Search performance review: {msg}")
        return

    sheet_rows_by_title: Dict[str, dict] = {}
    records = manage_sheet_data(worksheet_name="generated_posts", action="get_all_records")
    if records.get("status") == "success":
        for row in records.get("data", []):
            t = str(row.get("Title", "")).strip()
            if t:
                sheet_rows_by_title[t] = row

    title = _select_review_candidate_from_sanity(
        sanity_index, sheet_rows_by_title, "Last Performance Check", min_age_days=SEARCH_PERFORMANCE_MIN_AGE_DAYS,
        already_checked=_search_perf_already_checked,
    )
    if title is None:
        msg = f"No published posts eligible right now (needs to be {SEARCH_PERFORMANCE_MIN_AGE_DAYS}+ days old)."
        print(f"[search_performance_review] {msg}")
        _notify(f"📊 Search performance review: {msg}")
        return

    # Track that we checked this title so it can't be re-selected if
    # stamping no-ops (no generated_posts row) later in this run.
    _search_perf_already_checked.add(title)

    # Stamp before the actual check, not after -- so a genuine crash mid-run
    # doesn't leave this exact post stuck being re-selected forever. A
    # no-op if there's no matching sheet row to stamp (see docstring above).
    _stamp_check_column("generated_posts", "Title", title, "Last Performance Check")

    slug = sanity_index[title].get("slug")
    if not slug:
        msg = f"Picked '{title}' but its live Sanity document has no slug; skipped."
        print(f"[search_performance_review] {msg}")
        _notify(f"📊 Search performance review: {msg}")
        return
    page_url = f"{site_prefix()}{slug}"

    print(f"[search_performance_review] Checking Search Console performance for '{title}' ({page_url}).")
    perf = get_page_performance(page_url, days=28)
    if perf is None:
        msg = f"No Search Console data yet for '{title}'; nothing to flag."
        print(f"[search_performance_review] {msg}")
        _notify(f"📊 Search performance review: {msg}")
        _log_performance_review(title, page_url, 0, 0, 0.0, 0.0, "No Search Console data yet", "", "no_data")
        return

    impressions = perf["impressions"]
    # ctr/position are read here, before the low-impressions early return --
    # that return logs them, and when they were assigned below it (after the
    # return), any post picked with < SEARCH_PERFORMANCE_MIN_IMPRESSIONS
    # crashed the whole stage with `name 'ctr' is not defined`.
    ctr = perf["ctr"]
    position = perf["position"]
    if impressions < SEARCH_PERFORMANCE_MIN_IMPRESSIONS:
        msg = f"'{title}' has only {impressions:.0f} impressions in 28 days -- not enough data to judge yet."
        print(f"[search_performance_review] {msg}")
        _notify(f"📊 Search performance review: {msg}")
        _log_performance_review(title, page_url, impressions, perf.get("clicks", 0), ctr, position, "Low impressions (< 50)", "", "insufficient_data")
        return

    finding = None
    suggested_edit = None

    # Striking-distance queries are checked FIRST and take priority over the
    # two blunt page-level heuristics below -- "work the phrase 'X' in more
    # prominently, it's at position 8.3 with 40 impressions/28 days" is a
    # specific, actionable finding naming an exact keyword; "your title
    # isn't compelling enough" is a vague guess. Only fall back to the
    # generic heuristics when there's no specific query-level opportunity to
    # point at.
    striking_distance = find_striking_distance_queries(page_url, days=28)
    if striking_distance:
        top = striking_distance[0]
        finding = (
            f"The query \"{top['query']}\" already gets {top['impressions']:.0f} impressions "
            f"over 28 days at position {top['position']:.1f} ({top['clicks']:.0f} clicks) -- "
            "close enough to page 1 that a targeted content tweak could plausibly push it there."
        )
        suggested_edit = (
            f"Work the phrase \"{top['query']}\" in more prominently -- a subheading, a direct "
            "answer near the top of the content, or a dedicated section addressing it -- to "
            "strengthen relevance for that specific query."
        )
    elif ctr < SEARCH_PERFORMANCE_LOW_CTR:
        finding = (
            f"Ranking well enough to get {impressions:.0f} impressions over 28 days, but only "
            f"{ctr * 100:.2f}% CTR ({perf['clicks']:.0f} clicks) -- the title/meta description "
            "likely isn't compelling enough to earn the click."
        )
        suggested_edit = "Rewrite the title and/or meta description to be more specific and compelling -- add a concrete number, angle, or promise that stands out in search results."
    elif position > SEARCH_PERFORMANCE_HIGH_POSITION:
        finding = (
            f"Getting {impressions:.0f} impressions over 28 days but only ranking at position "
            f"{position:.1f} on average -- likely a content depth/authority gap for this query, "
            "not a snippet problem."
        )
        suggested_edit = "Strengthen this post's depth on its main topic -- add more specific examples, data, or a subtopic the current content doesn't cover yet, to better match what's ranking above it."

    if finding is None:
        msg = f"Checked '{title}' -- looks healthy ({impressions:.0f} impressions, {ctr * 100:.1f}% CTR, position {position:.1f}), no action needed."
        print(f"[search_performance_review] {msg}")
        _notify(f"📊 Search performance review: {msg}")
        _log_performance_review(title, page_url, impressions, perf.get("clicks", 0), ctr, position, "Looks healthy", "", "healthy")
        return

    print(f"[search_performance_review] Flagged '{title}': {finding}")
    _log_performance_review(title, page_url, impressions, perf.get("clicks", 0), ctr, position, finding, suggested_edit, "flagged")

    # Context only -- informs the reviewer's judgment (e.g. whether a
    # region-specific example or mobile-readability pass makes sense), not
    # itself a reason to flag or not flag anything.
    geo_note = ""
    breakdown = get_page_country_device_breakdown(page_url, days=28)
    if breakdown:
        total_impr = sum(b["impressions"] for b in breakdown) or 1
        by_country: Dict[str, float] = {}
        by_device: Dict[str, float] = {}
        for b in breakdown:
            by_country[b["country"]] = by_country.get(b["country"], 0) + b["impressions"]
            by_device[b["device"]] = by_device.get(b["device"], 0) + b["impressions"]
        top_country = max(by_country.items(), key=lambda kv: kv[1])
        top_device = max(by_device.items(), key=lambda kv: kv[1])
        geo_note = (
            f"\n**Context:** {top_country[0].upper()} is {top_country[1] / total_impr * 100:.0f}% of "
            f"impressions, {top_device[0]} is {top_device[1] / total_impr * 100:.0f}%."
        )

    _notify(
        f"📊 **Search performance flagged a post:** {title}\n{page_url}\n"
        f"**Why:** {finding}\n"
        f"**Suggested edit:** {suggested_edit}"
        f"{geo_note}\n\n"
        "Use `/edit` (or ask me in chat) with this title to apply it if you agree."
    )


# Below this, mining is unlikely to find anything but a coincidence --
# matches feedback_pattern_agent's own instruction to need at least 3 rows
# pointing the same direction before proposing a pattern.
_MINE_FEEDBACK_MIN_ROWS = 5


async def run_mine_feedback() -> None:
    """Scans the review_feedback_log Google Sheet (every ✅/❌ approve/reject
    decision from Discord -- see discord_bot/bot.py::_log_review_feedback and
    brain/README.md) for a recurring pattern, and posts candidate brain/
    entries to Discord for the owner to review. Never writes to brain/
    itself -- feedback_pattern_agent proposes, the owner decides whether to
    actually author a file, same human-gate as every other write-back path
    in this system (S9 in the original design, "the owner picks"). On-demand
    only, no cron: like repurpose, this is the owner's call to make, and the
    log needs time to accumulate real signal between runs anyway."""
    webhook_url = discord_webhook_url()

    def _notify(text: str) -> None:
        if not webhook_url:
            print("DISCORD_WEBHOOK_URL not set; skipping mine_feedback notification.")
            return
        try:
            _post_discord_message(webhook_url, text)
        except Exception as e:
            print(f"Failed to send Discord mine_feedback notification: {e}")

    result = manage_sheet_data(worksheet_name="review", action="get_all_records")
    if result.get("status") != "success":
        msg = "Couldn't read review worksheet this run (it is created on first approve/reject in Discord)."
        print(f"[mine_feedback] {msg}")
        return

    rows = result.get("data") or []
    if len(rows) < _MINE_FEEDBACK_MIN_ROWS:
        msg = f"Only {len(rows)} review decision(s) logged so far -- need at least {_MINE_FEEDBACK_MIN_ROWS} before a pattern search is worth running."
        print(f"[mine_feedback] {msg}")
        # Silently return without notifying Discord to avoid noisy spam on approvals
        return

    rows_text = "\n".join(
        f"- {r.get('Timestamp', '')} | {r.get('Status', '')} | \"{r.get('Title', '')}\" "
        f"(score: {r.get('Quality Score', '')}) -- {r.get('Summary', '')}"
        + (f" | REASON GIVEN: {r.get('Reason')}" if str(r.get('Reason', '')).strip() else "")
        for r in rows
    )
    print(f"[mine_feedback] Analyzing {len(rows)} review-feedback rows.")

    result = await custom_runner.run_with_fallback(
        feedback_pattern_agent,
        f"Here are the logged review decisions:\n\n{rows_text}",
        max_turns=6,
    )
    output = str(getattr(result, "final_output", result)).strip()
    parsed = _parse_agent_json(output)
    if parsed is None or _get_field(parsed, "status") != "success":
        raise RuntimeError(f"Feedback Pattern Agent failed to produce usable output: {output[:300]}")

    candidates = parsed.get("candidates") or []
    if not candidates:
        notes = str(_get_field(parsed, "notes", "")).strip()
        msg = f"Reviewed {len(rows)} decisions, no real pattern yet." + (f" {notes}" if notes else "")
        print(f"[mine_feedback] {msg}")
        _notify(f"🧠 Feedback mining: {msg}")
        return

    _notify(f"🧠 **Feedback mining found {len(candidates)} candidate pattern(s)** (reviewed {len(rows)} decisions). These are proposals only -- nothing is saved to brain/ automatically; write the file yourself (or ask me to) if one of these actually holds up.")
    for c in candidates:
        pattern = str(c.get("pattern", "")).strip()
        if not pattern:
            continue
        _notify(
            "**Candidate brain entry**\n\n"
            f"**Pattern:** {pattern}\n"
            f"**Suggested title:** {c.get('suggested_title', '')}\n"
            f"**Suggested tags:** {c.get('suggested_tags', '')}\n"
            f"**Evidence:** {c.get('evidence', '')}\n"
            f"**Draft starting point:** {c.get('draft_starting_point', '')}"
        )
    print(f"[mine_feedback] Posted {len(candidates)} candidate(s) to Discord.")


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run_git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=_REPO_ROOT, capture_output=True, text=True)


async def run_log_coverage() -> None:
    """Auto-logs every newly-APPROVED post (never rejected) into brain/ as a
    small, clearly-labeled coverage-history file -- per explicit request:
    "if approve add in the brain". Deliberately NOT the same thing as a real
    brain/ voice entry (see brain/README.md) -- this is a factual record
    ("this topic was covered and approved"), not a fabricated opinion or
    story, and content_generator_agent is told to treat it only as
    topic-awareness context, never to quote it as personal experience.

    Why this is a scheduled stage and not something the bot does directly on
    approval: the Discord bot's own container has no filesystem access to
    this repo at all (discord_bot/Dockerfile COPYs only bot.py -- see
    discord_bot/bot.py's REVIEW_FEEDBACK_WORKSHEET comment for the same
    constraint hit earlier this session), and even if it did, a file written
    inside a running container is not the same as a file committed to this
    git repository, which is the only thing get_brain_notes_tool (running
    inside a fresh GitHub Actions checkout) ever actually reads. So the
    write has to happen where a real, committable checkout exists -- here.

    Idempotent by design: skips any approved post that already has a
    coverage file (checked by filename, derived deterministically from the
    title), so re-running this on a schedule never duplicates a record even
    if the same row is read again."""
    result = manage_sheet_data(worksheet_name="review", action="get_all_records")
    if result.get("status") != "success":
        print("[log_coverage] Couldn't read review worksheet this run (may not exist yet).")
        return

    rows = result.get("data") or []
    approved = [r for r in rows if str(r.get("Status", "")).strip().upper() == "APPROVED"]
    if not approved:
        print("[log_coverage] No approved rows to log.")
        return

    os.makedirs(BRAIN_DIR, exist_ok=True)
    new_files = []
    for row in approved:
        title = str(row.get("Title", "")).strip()
        if not title:
            continue
        slug = slugify(title)[:80] or "untitled"
        filename = f"coverage-{slug}.md"
        path = os.path.join(BRAIN_DIR, filename)
        if os.path.exists(path):
            continue  # already logged in a previous run

        score = str(row.get("Quality Score", "")).strip()
        summary = str(row.get("Summary", "")).strip()
        timestamp = str(row.get("Timestamp", "")).strip()
        tags = ", ".join(sorted(set(w.lower() for w in re.findall(r"[a-zA-Z]{4,}", title))))[:200]

        content = (
            f"# {title}\n\n"
            f"Tags: {tags}\n\n"
            f"Coverage record (auto-logged from Discord approval, NOT personal voice): "
            f"approved {timestamp or 'date unknown'}, quality score {score or 'unknown'}. "
            f"{summary}\n\n"
            "This is a factual record that this topic/angle was already covered and "
            "approved -- useful for topic awareness (avoiding a redundant angle, knowing "
            "roughly what worked before), never to be quoted or paraphrased as personal "
            "experience, opinion, or a first-person story.\n"
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        new_files.append(path)
        print(f"[log_coverage] Wrote {filename}")
        try:
            from sdk import service
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]
            service.create_brain_entry(kind="coverage", title=title, tags=tag_list,
                                      content=content, source="auto_coverage")
        except Exception as _e:
            print(f"[log_coverage] DB mirror skipped: {_e}")

    if not new_files:
        print("[log_coverage] Nothing new to log; all approved posts already have a coverage file.")
        return

    if (os.environ.get("LOG_COVERAGE_GIT") or "1").strip().lower() in ("0", "false", "off", "no"):
        # DB-only mode (PIPE-23): the coverage rows were already mirrored to the database above; do not commit
        # to a repository at all. Right for a multi-site deployment where one git repo cannot belong to every site.
        print(f"[log_coverage] LOG_COVERAGE_GIT=0 - kept {len(new_files)} coverage record(s) in the database only.")
        return

    rel_paths = [os.path.relpath(p, _REPO_ROOT) for p in new_files]
    _run_git("config", "user.name", "seo-blog-agent-pipeline")
    _run_git("config", "user.email", f"pipeline@{site_host()}")
    add_result = _run_git("add", *rel_paths)
    if add_result.returncode != 0:
        print(f"[log_coverage] git add failed: {add_result.stderr}")
        return
    commit_msg = f"Auto-log {len(new_files)} approved post(s) to brain/ coverage history"
    commit_result = _run_git("commit", "-m", commit_msg)
    if commit_result.returncode != 0:
        print(f"[log_coverage] git commit failed: {commit_result.stderr}")
        return
    # A shallow Actions checkout is behind the branch as soon as anyone else pushes between our checkout and
    # now, so a bare `git push` is rejected as non-fast-forward. Rebase onto the remote and retry (PIPE-23).
    push_result = _run_git("push")
    for _attempt in range(2):
        if push_result.returncode == 0:
            break
        _run_git("pull", "--rebase", "--autostash")
        push_result = _run_git("push")
    if push_result.returncode != 0:
        print(f"[log_coverage] git push failed: {push_result.stderr}")
        _notify_discord_status(
            "log_coverage", success=False,
            detail=f"Wrote {len(new_files)} coverage file(s) but failed to push: {push_result.stderr[:300]}",
        )
        return

    webhook_url = discord_webhook_url()
    if webhook_url:
        try:
            _post_discord_message(
                webhook_url,
                f"🧠 Logged {len(new_files)} newly-approved post(s) to brain/ coverage history: "
                + ", ".join(f'"{os.path.basename(p)}"' for p in new_files),
            )
        except Exception as e:
            print(f"[log_coverage] Failed to send Discord notification: {e}")
    print(f"[log_coverage] Committed and pushed {len(new_files)} coverage file(s).")


def _scoped_site_slug() -> str:
    """The site a `--site` run is scoped to, or "" (= the instance's first site, the jobs' old default)."""
    from lib import tenant
    return tenant.current().slug if tenant.is_scoped() else ""


async def run_decay() -> None:
    """§5.10-1 monthly GSC decay scan → auto refresh briefs (+ §5.16 `lost`
    write-back). Thin wrapper over scripts/decay_job.py's `run()`; the job
    scans the Phase 1 article store, so this is a no-op until that store is
    populated by the Sheets→Postgres cutover."""
    import importlib.util
    import pathlib

    job_path = pathlib.Path(__file__).with_name("decay_job.py")
    spec = importlib.util.spec_from_file_location("decay_job", job_path)
    job = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(job)

    res = job.run(site_slug=_scoped_site_slug())
    if res.get("status") != "ok":
        raise RuntimeError(f"decay job failed: {res.get('message')}")
    print(f"[decay] site={res['site']} scanned={res['pages_scanned']} "
          f"refresh_briefs={res['refresh_count']}")
    for b in res["refresh_briefs"]:
        print(f"[decay]   {b['mode']:5} {b['page_url']} decay={b['decay_pct']}")
    if res["refresh_count"]:
        detail = (f"{res['refresh_count']} refresh brief(s): "
                  + ", ".join(f"{b['mode']} {b['page_url']}"
                              for b in res["refresh_briefs"][:5]))
    else:
        detail = "No decaying pages this run."
    _notify_discord_status("decay", success=True, detail=detail)


async def run_serp_drift() -> None:
    """§5.16 monthly SERP drift scan — brief-time top-10 vs fresh SERP;
    drift flags the keyword for refresh (audit row + `review_at`). Thin
    wrapper over scripts/serp_drift_job.py's `run()`. Provider=off (CI
    default) skips cleanly — reported, not raised."""
    import importlib.util
    import pathlib

    job_path = pathlib.Path(__file__).with_name("serp_drift_job.py")
    spec = importlib.util.spec_from_file_location("serp_drift_job", job_path)
    job = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(job)

    res = job.run(site_slug=_scoped_site_slug())
    if res.get("status") == "skipped":
        print(f"[serp_drift] skipped: {res.get('message')}")
        _notify_discord_status("serp_drift", success=True, skipped=True,
                               detail=str(res.get("message") or "skipped"))
        return
    if res.get("status") != "ok":
        raise RuntimeError(f"serp drift job failed: {res.get('message')}")
    print(f"[serp_drift] site={res['site']} provider={res['provider']} "
          f"checked={res['checked']} drift={res['drift_count']} "
          f"fetch_errors={res['fetch_errors']}")
    for d in res["drifted"]:
        print(f"[serp_drift]   {d['keyword']}: overlap={d['overlap_score']} "
              f"dropped={len(d['dropped'])} new={len(d['new'])}")
    if res["drift_count"]:
        detail = (f"{res['drift_count']} keyword(s) drifted: "
                  + ", ".join(f"{d['keyword']} (overlap {d['overlap_score']})"
                              for d in res["drifted"][:5]))
    else:
        detail = (f"Checked {res['checked']} keyword SERP(s) — no drift "
                  f"(fetch errors: {res['fetch_errors']}).")
    _notify_discord_status("serp_drift", success=True, detail=detail)


async def run_share_of_voice() -> None:
    """SEO-18 monthly AI share-of-voice: every prompt asked SOV_SAMPLES times on each configured answer engine
    (Perplexity Sonar, Gemini with Google Search grounding); citations of the site recorded per run with the
    competitors cited instead. Thin wrapper over scripts/share_of_voice_job.py. No engine key -> skipped."""
    import importlib.util
    import pathlib

    job_path = pathlib.Path(__file__).with_name("share_of_voice_job.py")
    spec = importlib.util.spec_from_file_location("share_of_voice_job", job_path)
    job = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(job)

    res = job.run(site_slug=_scoped_site_slug())
    if res.get("status") == "skipped":
        print(f"[share_of_voice] skipped: {res.get('message')}")
        _notify_discord_status("share_of_voice", success=True, skipped=True,
                               detail=str(res.get("message") or "skipped"))
        return
    if res.get("status") != "ok":
        raise RuntimeError(f"share-of-voice job failed: {res.get('message')}")
    summ = res.get("summary") or {}
    detail = (f"{res['site']}: cited in {summ.get('overall_pct')}% of {summ.get('runs')} answers "
              f"(95% CI {summ.get('ci95')}, {summ.get('confidence')}); engine errors: {res.get('errors_count', 0)}")
    print(f"[share_of_voice] {detail}")
    _notify_discord_status("share_of_voice", success=True, detail=detail)


STAGE_HANDLERS = {
    "research": run_research,
    "brief": run_brief,
    "content": run_content,
    "post": run_post,
    "discover_topics": run_discover_topics,
    "edit_post": run_edit_post,
    "freshness_sweep": run_freshness_sweep,
    "repurpose": run_repurpose,
    "search_performance_review": run_search_performance_review,
    "mine_feedback": run_mine_feedback,
    "log_coverage": run_log_coverage,
    "decay": run_decay,
    "serp_drift": run_serp_drift,
    "share_of_voice": run_share_of_voice,
}


async def run_for_site(stage: str, site_slug: str = "") -> None:
    """Run one stage FOR one site (ENG-05 / TEN-02): everything below - site host/prefix, the spreadsheet names
    (Site.settings.sheets), the Search Console property, Brand DNA in the agents' prompts, the mirror writes and
    notifications - resolves from that site's TenantContext. An empty slug = the instance's own site (env).
    Raises lib.tenant.UnknownSite for a slug that is not in the database."""
    from lib import tenant
    with tenant.use_site(site_slug):
        await STAGE_HANDLERS[stage]()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a single ContentSpark pipeline stage.")
    parser.add_argument("--stage", required=True, choices=sorted(STAGE_HANDLERS))
    parser.add_argument("--site", default=os.environ.get("SITE_SLUG", ""),
                        help="site slug to run the stage for (default: this instance's own site)")
    args = parser.parse_args()

    try:
        custom_runner.reset_run_budget()
        # Shared keys and limits saved in the console (Engine settings) live in the database; load them here the
        # same way the engine does at start-up, so a scheduled run uses what the console shows. Best effort: with
        # no database or no SECRETS_KEY the run keeps the environment's values.
        try:
            from lib import platform_settings
            platform_settings.apply(force=True)
        except Exception as exc:  # noqa: BLE001
            print(f"note: console settings not loaded ({exc.__class__.__name__}); using the environment", file=sys.stderr)
        # Scheduled runs are what write the posts, and they never went through main.py's lifespan, so they ran
        # without the site's Brand DNA (PIPE-06). The prompts now render the current tenant's Brand DNA per run;
        # this marks the three writing agents as brand-bearing (idempotent).
        from lib.brand_dna import apply_brand_dna_for_site
        apply_brand_dna_for_site([brief_agent, content_generator_agent, post_editor_agent], args.site)
        asyncio.run(run_for_site(args.stage, args.site))
    except Exception as e:
        print(f"Stage '{args.stage}' failed: {e}", file=sys.stderr)
        _notify_discord_status(args.stage, success=False, detail=str(e))
        sys.exit(1)
    else:
        # Every stage now posts its own subject-specific notification on
        # success -- including "nothing to do" outcomes for freshness_sweep/
        # search_performance_review, which explicitly say why (e.g. "no
        # posts old enough yet") rather than staying silent -- so the bare
        # generic "Stage X completed" ping would only ever be redundant
        # noise on top of that. "discover_topics" is the only one that can
        # legitimately post nothing (no candidates found this run).
        if args.stage not in (
            "research", "brief", "content", "post", "edit_post", "repurpose",
            "freshness_sweep", "search_performance_review", "mine_feedback",
            "decay", "serp_drift",
        ):
            _notify_discord_status(args.stage, success=True)


if __name__ == "__main__":
    main()
