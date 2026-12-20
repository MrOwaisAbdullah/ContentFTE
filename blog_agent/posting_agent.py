import logging
import re
from agents import Agent, ModelSettings, handoff, trace
from lib.tenant import TenantPrompt  # per-run site host + Brand DNA (TEN-02 / PIPE-06)
from tools.tools import post_to_sanity_tool, fetch_internal_links_tool, get_existing_categories_tool, generate_image_tool # Ensure correct import paths
from tools.sheet_tool import manage_sheet_data_tool # Ensure correct import path
from blog_agent.image_agent import image_selection_agent, contextual_image_insertion_agent  # Import the new image agent tools
from blog_agent.hooks import MyAgentHooks
from typing import Dict, Any, List, Optional
import json
import asyncio
import copy
from blog_agent.custom_runner import FallbackAgentRunner
from lib.run_result_utils import run_looks_failed
from lib.geo import extract_tldr
from tools.sheet_tool import manage_sheet_data
# Jev general helpers — category taxonomy Choice + tool-call gate (general SEO pipeline)
from lib.jev_tools import jev_classify_category_tool, jev_gate_tool_call_tool


custom_runner = FallbackAgentRunner.shared()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# This module used to define its own local MyAgentHooks -- print()-free,
# logger.info()-only, no on_tool_start/on_tool_end at all -- which meant
# every tool call made by Preparation/Posting Agent (including the whole
# Freepik -> Cloudflare -> Pexels image chain, called deep inside
# get_blog_image_tool) was completely invisible in the logs. Switched to
# the shared, richer hooks class from blog_agent/hooks.py (used by
# Brief/Content/Research agents already) instead of keeping a second,
# weaker class with the same name.

# --- Helper/Preparation Agent ---
# This agent's job is to find the next post, prepare content (links, image).
# Its final output should be the structured data package needed by the Posting Agent.

preparation_agent = Agent(
    name="Preparation Agent",
    instructions=TenantPrompt("""
    # Preparation Agent Prompt

    ## Role and Objective
    You are the Preparation Agent, responsible for selecting an approved, unpublished blog post from the `approved_unpublished` Google Sheet, enhancing it with links and an image, and outputting a structured string in a specific format. after preparing the output you will handoff to the Contextual Image Insertion Agent to insert images into the content.

    ## Instructions

    1. **Select Post**
      - Use `manage_sheet_data_tool` with:
        - `action="get_row"`
        - `worksheet_name="approved_unpublished"`
        - `row_index=2`
      - This sheet is already filtered to only include approved, unpublished posts.
      - Fetch ONLY that single row. Do NOT call `get_all_records` or pull the entire sheet.
      - If the row is empty or missing, return:
        ```
        STATUS: NO_POSTS_FOUND
        MESSAGE: No approved, unpublished posts found.
        ```

      - **IMPORTANT**: Do not include the full list of records in your response to avoid exceeding context limits.

    2. **Extract Data**
      - Extract: `Keyword/Topic`, `Generated Content`, `FAQs`, `Approve/Disapprove`, `Published`.
      - Parse `FAQs` as JSON or Markdown (e.g., `* **Q: ...** **A:** ...`). Convert to JSON `[{"question": "...", "answer": "..."}]`.
            - Extract (include Summary/meta): `Keyword/Topic`, `Generated Content`, `FAQs`, `Summary`, `Approve/Disapprove`, `Published`. The `Summary` field must be a 50–160 character SEO-friendly meta description (if present in the sheet).
      - If `FAQs` is missing or empty, use a default:
        ```json
        [
          {
            "question": "What is the topic?",
            "answer": "About [Keyword/Topic]..."
          }
        ]
        ```

    3. **Do Not Add Any Content**
      - DO NOT add any "Related Posts" section to the content
      - DO NOT modify the original content in any way
      - Use only the links that are already in the content

    4. **Fetch Image**
    - Use `get_blog_image_tool` with a clearly labeled input block, e.g.:
      ```
      TITLE: Brand Consistency on Social Media
      SUMMARY: Ever scrolled through your feed and instantly recognized a brand...
      ```
      `TITLE` is the same as `Keyword/Topic` from index 0 (or the derived title if you
      have one already). `Summary` is index 4 from sheet data and should be a 50-160
      character SEO-friendly meta description; use it when available to guide image
      selection. The labels matter -- the tool reads them from this text to build the
      image prompt, so do not pass a bare keyword with no labels.
      - This tool always generates an AI image and evaluates it (VLM + Jev). The featured slot is ALWAYS AI-generated for brand control -- there is no stock fallback for it.
      - **IMPORTANT**: The tool returns a JSON response. You MUST extract the `image_url` field from this JSON response.
      - Example JSON response format:
        ```json
        {
          "image_url": "C:\\Users\\...\\temp_image.png",
          "alt_text": "Description of image",
          "source": "AI Generated",
          "evaluation_score": 8.5,
          "feedback": "Quality assessment feedback"
        }
        ```
      - **CRITICAL FALLBACK (ordered, confirmed live 2026-10-08)**: if `get_blog_image_tool` errors, returns no usable `image_url`, or reports any kind of failure, do NOT abort the publish and do NOT substitute a stock photo (featured images are always AI-generated for brand control -- stock never fills the featured slot). Instead work DOWN this ladder and stop at the first success:
        1. Call `generate_image_tool(keyword=KEYWORD_TOPIC, title=TITLE, summary=SUMMARY, slot="featured")` DIRECTLY. This is the same generator the nested agent would have used -- the house cinematic prompt is deterministic and generation + QA are Cloudflare + VLM --- NO LLM call, so it cannot 503 the way the nested Image Selection Agent did. Extract `image_url` + `alt_text` from its JSON response.
        2. Only if that also fails (quota breaker, provider outage): set `IMAGE_URL` and `ALT_TEXT` to empty strings and note "featured image failed" in your reasoning. The pipeline then publishes the post without a featured image and the sheet's Image Source records the flag.
      - Never go straight to step 2 on the first failure -- a single transient provider error must not drop the featured slot.
      - Extract the `image_url` and `alt_text` values from this JSON response for use in later steps.

    5. **Derive Fields**
      - `TITLE`: Use `Keyword/Topic` or derive a title.
    - `SUMMARY`: Ensure there is a 50–160 character SEO-friendly meta description. If the sheet includes a valid `Summary` (50–160 chars, contains primary keyword), use it. Otherwise, derive a concise meta description (50–160 chars) that includes the primary keyword, accurately summarizes the page, and is suitable for search result snippets.
      - `SLUG`: Create a URL-friendly slug from `Keyword/Topic` (e.g., `brand-consistency-in-social-media`).
      - `CATEGORIES`: Call `get_existing_categories_tool` FIRST to get existing taxonomy (up to 255 titles). Then call `jev_classify_category_tool` with `keyword_topic=Keyword/Topic` and `existing_categories_json` (JSON string of the titles you just fetched) — Jev Choice (typed, no hallucination) picks which existing category best fits, or signals `propose_new` with low confidence. Prefer `action==reuse` (use that category) over inventing a new one; only propose a genuinely new category if `action==propose_new` (confidence<0.6) and none of the existing ones fit. Keep 1-3 categories; Jev prevents the `"AI Agent Tools"` vs `"AI-Powered Agents"` drift. If Jev returns `fallback==true`, fall back to picking the closest existing by lexical match or keep the prior manual logic, never invent without Jev/tool signal.
      - `CONTENT_WITH_LINKS`: Use `Generated Content`. TITLE is rendered as the page's own H1 above the content -- if `Generated Content` starts with a heading (`#`, `##`, or `###`) that repeats the title, remove that heading line before using it here so the title doesn't appear twice on the page. The content should start directly with the introduction, not a heading that restates the title.
      - `IMAGE_URL`: Use the `image_url` extracted from the `get_blog_image_tool` response (NOT a default/example URL). If featured generation failed, leave this empty (`IMAGE_URL:` with no value).
      - `ALT_TEXT`: Use the `alt_text` extracted from the `get_blog_image_tool` response. Leave empty if there is no image.

    6. **Output Structured String**
      Output only this multi-line string, replacing placeholders with actual values:
      ```
      === POST_DATA_START ===
      KEYWORD_TOPIC: [...]
      TITLE: [...]
      SUMMARY: [...]
      CONTENT_WITH_LINKS: [...]
      CATEGORIES: [...]
      IMAGE_URL: [...]
      ALT_TEXT: [...]
      SLUG: [...]
      FAQS: [...]
      SOURCE_KEYWORD_TOPIC: [...]
      === POST_DATA_END ===
      ```
      Example:
      ```
      === POST_DATA_START ===
      KEYWORD_TOPIC: Brand consistency in social media
      TITLE: Brand Consistency on Social Media: Your Blueprint for Building Trust & Engagement
      SUMMARY: Ever scrolled through your feed and instantly recognized a brand...
      CONTENT_WITH_LINKS: # Brand Consistency on Social Media...
      CATEGORIES: ["Social Media", "Branding"]
      IMAGE_URL: C:\\Users\\KTECH~1\\AppData\\Local\\Temp\\tmpnjije_gi.png
      ALT_TEXT: Brand consistency in social media illustration
      SLUG: brand-consistency-in-social-media
      FAQS: [{"question": "What is brand consistency?", "answer": "It ensures a unified brand identity..."}]
      SOURCE_KEYWORD_TOPIC: Brand consistency in social media
      === POST_DATA_END ===
      ```

    7. **Handoff**
      - After outputting the structured string, immediately handoff to the Contextual Image Insertion Agent to insert images into the content.

    ## Tools
    - `manage_sheet_data_tool`
    - `fetch_internal_links_tool`
    - `get_existing_categories_tool` (call before deciding CATEGORIES -- see step 5)
    - `get_blog_image_tool` (primary featured-image path -- an AI image, never stock)
    - `generate_image_tool` (LLM-free direct retry for step 4's fallback ladder -- deterministic house prompt + Cloudflare + VLM/Jev QA; use it when `get_blog_image_tool` fails)

    ## Critical Requirements
    - **IMPORTANT**: You MUST extract the `image_url` from the JSON response of `get_blog_image_tool`. If it returns no usable image, leave `IMAGE_URL` empty (do not substitute stock) -- the post publishes flagged without a featured image.
    - **IMPORTANT**: Do NOT use example URLs like `https://example.com/ai-smart-glasses.jpg`.
    - **IMPORTANT**: The `IMAGE_URL` field in your output MUST contain the actual path returned by the tool.
    """),
    tools=[manage_sheet_data_tool, fetch_internal_links_tool, get_existing_categories_tool, jev_classify_category_tool, generate_image_tool, image_selection_agent.as_tool(tool_name="get_blog_image_tool", tool_description="Selects or generates a relevant image for blog posts")],
    hooks=MyAgentHooks(),
    model=custom_runner.get_model_by_name("gemini-3.1-flash-lite"),
    model_settings=ModelSettings(temperature=0.5),
)


# --- Posting Agent ---
# This agent receives the prepared data and handles Sanity publishing + sheet updates.

posting_agent = Agent(
    name="Posting Agent",
    instructions=TenantPrompt("""
    You are the Posting Agent. Your job is to publish blog posts to Sanity CMS and update Google Sheets.
    
    ## INPUT FORMAT:
    You will receive data between these markers:
    === POST_DATA_START ===
    KEYWORD_TOPIC: [value]
    TITLE: [value]
    SUMMARY: [value]
    CONTENT_WITH_LINKS: [value]
    CATEGORIES: [value]
    IMAGE_URL: [value]
    ALT_TEXT: [value]
    SLUG: [value]
    INTERNAL_LINKS_MD: [value]
    EXTERNAL_LINKS_MD: [value]
    FAQS: [value]
    SOURCE_KEYWORD_TOPIC: [value]
    TLDR: [the 40-60 word TL;DR answer, or empty]
    SEO_TITLE: [value]
    SEO_DESCRIPTION: [value]
    FOCUS_KEYWORD: [value]
    SECONDARY_KEYWORDS: [semicolon/comma separated, or empty]
    === POST_DATA_END ===
    
    ## CRITICAL STEPS:
    1. FIND the data between === markers
    2. PARSE each field (TITLE, SUMMARY, CONTENT_WITH_LINKS, etc.)
    2b. **Jev gate before risky publish (F2, 70-500ms):** Call `jev_gate_tool_call` with `tool_name="post_to_sanity_tool"`, `tool_args_json` = JSON string of `{title, slug, summary length, categories}` and `user_request="publish approved blog post to Sanity"`. Returns `{action: allow|refuse|ask_human, confidence, supported}`. If `action==refuse` and `confidence>=0.85`, do NOT call `post_to_sanity_tool` — return error JSON instead. If `ask_human` with high confidence, log warning but still publish (human already approved via Discord ✅). On `fallback==true` (JevError/timeout), proceed to publish as before — never block on Jev outage. Log `action/confidence/usage` for cost accounting.
     3. Validate SUMMARY and IMMEDIATELY call `post_to_sanity_tool` with these values (only after Jev gate above allows it):
         - Before posting: ensure `SUMMARY` is SEO-friendly and between 50 and 160 characters and includes the primary keyword. If the extracted `SUMMARY` does not meet these constraints, generate or trim a concise meta description that fits (50–160 chars) and accurately summarizes the page.
          - title: the extracted TITLE
          - summary: the validated or generated SUMMARY
          - content: the extracted CONTENT_WITH_LINKS (preserve all markdown formatting for proper rendering)
          - categories: the extracted CATEGORIES (as a JSON list)
          - image_path: the extracted IMAGE_URL
          - slug: the extracted SLUG
          - alt_text: the extracted ALT_TEXT
          - faqs: the extracted FAQS (as a JSON list)
          - focus_keyphrase: the extracted FOCUS_KEYWORD (the primary keyword this post targets -- the Yoast/RankMath focus keyword)
          - seo_title: the extracted SEO_TITLE (<=60 chars)
          - seo_description: the extracted SEO_DESCRIPTION (<=160 chars)
          - tldr: the extracted TLDR (the 40-60 word direct answer, stored as its own Sanity field)
          - secondary_keywords: the extracted SECONDARY_KEYWORDS, split into a JSON list of strings. Pass [] when the post has none -- never invent some.
      4. After successful posting, update the Google Sheet:
        - Use `manage_sheet_data_tool` with action="find_row_by_key", worksheet_name="generated_posts", key_column="Title", key_value=SOURCE_KEYWORD_TOPIC to get the row_index.
        - Use `manage_sheet_data_tool` with action="get_range", worksheet_name="generated_posts", cell_range="1:1" to get the header row, and find the 1-based index of the "Published" column within it.
        - Use `manage_sheet_data_tool` with action="update_cell", worksheet_name="generated_posts", row_index=[row_index from find_row_by_key], col_index=[Published column index], data="Yes".
        - If the `post_to_sanity_tool` result reports `needs_image: true`, the post reached Sanity but CANNOT be published (mainImage/alt are required fields). Still update the sheet, but state clearly in your final answer that the post is **pending an image in Sanity Studio** -- do NOT report it as published.
       - Do NOT use action="update_cells" or pass a sheet-qualified range like "'generated_posts'!Published" as cell_range -- that is not valid A1 notation and will fail. Use action="update_cell" with row_index/col_index as described above.
       - If this sheet update fails after retries, that is NOT a reason to report the overall task as failed -- the blog post was already published to Sanity, which is the outcome that matters. Note the sheet-update failure as a warning in your final answer, but do not use the word "error" to describe it, and clearly state that the Sanity publish itself succeeded.
    5. Record in published_posts worksheet:
       - Add a new row to "published_posts" worksheet with:
         - Keyword/Topic: SOURCE_KEYWORD_TOPIC
         - Post URL: "https://owaisabdullah.dev/blog/[SLUG]"
         - Error: empty string if successful
    
    ## MARKDOWN FORMATTING REQUIREMENTS:
    - Preserve all markdown formatting exactly as provided in CONTENT_WITH_LINKS
    - Ensure links follow format: [link text](https://example.com)
    - Ensure images follow format: ![alt text](image-url)
    - Preserve all headings, lists, bold/italic formatting
    - Do NOT modify or reformat the content - pass it exactly as received
    - All existing internal links and contextual images must be preserved
    
    ## CRITICAL:
    - Step 3 (calling post_to_sanity_tool) is REQUIRED - you MUST do this
    - After posting succeeds, do steps 4 and 5 to update sheets
    - If you skip calling post_to_sanity_tool, you have completely failed
    """),
    tools=[post_to_sanity_tool, manage_sheet_data_tool, jev_gate_tool_call_tool],
    hooks=MyAgentHooks(),
    model=custom_runner.get_model_by_name("gemini-3.1-flash-lite"),
)


# --- Deterministic marker parsing ---
# The Preparation -> Contextual Image Insertion -> Posting handoff chain used
# to rely on each LLM call echoing the entire === POST_DATA_START/END ===
# block (including a full multi-thousand-word blog post) back verbatim.
# Weaker fallback models (Cohere, OpenRouter free tier) routinely mangle,
# summarize, or drop the markers when asked to pass through that much text
# untouched, which surfaced in production as "Contextual agent did not
# return data with expected markers format" and a hard workflow failure.
# Parsing the block in Python -- and rebuilding it in Python before it's
# handed to the next agent -- removes the LLM as a lossy transport for data
# it already has no reason to be modifying.
_POST_DATA_FIELD_RE = re.compile(r"^([A-Z_]{2,}):\s?", re.MULTILINE)


def _parse_post_data_block(text: str) -> Optional[Dict[str, str]]:
    if not isinstance(text, str):
        return None
    start = text.find("=== POST_DATA_START ===")
    end = text.find("=== POST_DATA_END ===")
    if start == -1 or end == -1 or end <= start:
        return None
    body = text[start + len("=== POST_DATA_START ==="):end]

    matches = list(_POST_DATA_FIELD_RE.finditer(body))
    if not matches:
        return None
    fields = {}
    for i, m in enumerate(matches):
        key = m.group(1)
        value_start = m.end()
        value_end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        fields[key] = body[value_start:value_end].strip()
    return fields


def _build_post_data_block(fields: Dict[str, str]) -> str:
    lines = ["=== POST_DATA_START ==="]
    for key, value in fields.items():
        lines.append(f"{key}: {value}")
    lines.append("=== POST_DATA_END ===")
    return "\n".join(lines)


_LEADING_HEADING_RE = re.compile(r"^\s*#{1,3}\s+(.+?)\s*\n", re.MULTILINE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]")


def _strip_duplicate_title_heading(content: str, title: str) -> str:
    """The page template renders TITLE as its own H1 above the content, so
    content that also opens with a heading repeating the title shows the
    title twice on the live page. content_generator_agent's instructions
    already say not to do this, but that's prompt-only guidance and this
    session has repeatedly found fallback models don't follow formatting
    instructions reliably -- confirmed live: a real published post's content
    started with "## <title text>". Strip it deterministically here instead
    of trusting the prompt alone."""
    if not content or not title:
        return content
    match = _LEADING_HEADING_RE.match(content)
    if not match:
        return content
    heading_text = _NON_ALNUM_RE.sub("", match.group(1).lower())
    title_text = _NON_ALNUM_RE.sub("", title.lower())
    if not heading_text or heading_text != title_text:
        return content
    return content[match.end():].lstrip()


def ensure_published_flag(source_keyword_topic: str, sanity_output: Dict[str, Any],
                          sheet=manage_sheet_data) -> str:
    """Make sure `generated_posts.Published` is "Yes" once Sanity has CONFIRMED the post (PIPE-04).

    The prompt used to leave this to the model - and even told it a failed sheet update was not a failure - so a
    skipped or failed write left the row looking unpublished, and the next run picked row 2 again and tried to
    publish the same article. This runs in Python after the tool result is known, and only when there is a real
    `post_id`. Idempotent: a row that already says Yes is left alone. Returns one of:
    "set" | "already" | "skipped" (no confirmed post / nothing to match) | "failed"."""
    post_id = (sanity_output or {}).get("post_id")
    key = (source_keyword_topic or "").strip()
    if not post_id or not key:
        return "skipped"
    try:
        found = sheet(worksheet_name="generated_posts", action="find_row_by_key", key_column="Title", key_value=key)
        if found.get("status") != "success" or not found.get("found"):
            return "skipped"
        row_index = found.get("row_index")
        headers = sheet(worksheet_name="generated_posts", action="get_row", row_index=1)
        cols = headers.get("data") if headers.get("status") == "success" else None
        if not cols or "Published" not in cols:
            return "failed"
        col = cols.index("Published") + 1
        current = str((found.get("data") or {}).get("Published", "")).strip().lower()
        if current in ("yes", "true", "1"):
            return "already"
        res = sheet(worksheet_name="generated_posts", action="update_cell", row_index=row_index, col_index=col,
                    data="Yes")
        return "set" if res.get("status") == "success" else "failed"
    except Exception as exc:  # noqa: BLE001 - never turn a successful publish into an error
        logger.warning("ensure_published_flag failed: %s", exc)
        return "failed"


def ensure_published_posts_row(source_keyword_topic: str, title: str, post_url: str,
                             sheet=manage_sheet_data) -> str:
    """Record a successfully published post in `published_posts` from Python
    (PIPE-04).

    The Posting Agent used to append this row itself, so a skipped/failed
    write (or a model that decided a failed sheet update was "not a failure")
    left the post untracked and the next run republished it. This runs only
    after Sanity has returned a real post_url, and is idempotent: a row that
    already carries the topic (or the title) is left alone. Returns one of:
    "set" | "already" | "skipped" (no confirmed URL) | "failed"."""
    key = (source_keyword_topic or title or "").strip()
    url = (post_url or "").strip()
    if not key or not url:
        return "skipped"
    try:
        found = sheet(worksheet_name="published_posts", action="find_row_by_key",
                      key_column="Keyword/Topic", key_value=key)
        if found.get("status") == "success" and found.get("found"):
            return "already"
        # Some sheets key published_posts by Title rather than topic.
        found_title = sheet(worksheet_name="published_posts", action="find_row_by_key",
                            key_column="Title", key_value=(title or key).strip())
        if found_title.get("status") == "success" and found_title.get("found"):
            return "already"

        headers = sheet(worksheet_name="published_posts", action="get_row", row_index=1)
        cols = headers.get("data") if headers.get("status") == "success" else None
        values: list[str]
        if isinstance(cols, list) and cols:
            mapping = {
                "Keyword/Topic": key,
                "Title": (title or key).strip(),
                "Post URL": url,
                "Error": "",
            }
            values = [mapping.get(str(h).strip(), "") for h in cols]
            if not any(str(h).strip() in mapping for h in cols):
                return "failed"
        else:
            values = [key, (title or key).strip(), url, ""]
        res = sheet(worksheet_name="published_posts", action="append_row", row_values=values)
        return "set" if res.get("status") == "success" else "failed"
    except Exception as exc:  # noqa: BLE001 - never turn a successful publish into an error
        logger.warning("ensure_published_posts_row failed: %s", exc)
        return "failed"


def _extract_sanity_tool_output(run_result) -> Optional[dict]:
    """Finds post_to_sanity_tool's actual return value in a RunResult's tool
    call outputs, identified by its distinctive {"status", "post_id"} key
    pair (no other tool this agent uses returns that shape). Returns None if
    the tool was never called."""
    new_items = getattr(run_result, "new_items", None) or []
    for item in new_items:
        if getattr(item, "type", None) != "tool_call_output_item":
            continue
        output = getattr(item, "output", None)
        if isinstance(output, dict) and "post_id" in output and "status" in output:
            return output
    return None


def _run_result_final_text(run_result) -> str:
    final_output = getattr(run_result, "final_output", None)
    if final_output is not None:
        return final_output if isinstance(final_output, str) else str(final_output)
    return str(run_result)


def _prep_or_contextual_succeeded(run_result) -> bool:
    """Confirmed live: `"error" not in str(preparation_result).lower()` treated
    a fully successful Preparation Agent run as a failure, because str(RunResult)
    includes every intermediate tool_call_output_item -- not just the final
    output. A transient, self-recovered manage_sheet_data_tool validation error
    early in the run (the agent retried and got a valid POST_DATA block) still
    made the whole attempt look like a failure, so a good run got discarded and
    retried until it hit max_retries and the stage aborted. Same bug class as
    _sanity_publish_already_succeeded below -- check only the agent's actual
    final output text for the markers that indicate real success, not the
    RunResult's full repr."""
    final_text = _run_result_final_text(run_result)
    if "=== POST_DATA_START ===" in final_text and "=== POST_DATA_END ===" in final_text:
        return True
    lowered = final_text.lower()
    return "no_posts_found" in lowered or "no approved, unpublished posts found" in lowered


def _sanity_publish_already_succeeded(run_result) -> bool:
    """Confirmed live: `if "error" not in str(posting_result).lower()` treated
    a successful Sanity publish as a failure because the agent's own summary
    text mentioned an unrelated sheet-update sub-error ("...published to
    Sanity CMS. I ... encountered an error when trying to update the
    'Published' column..."). That triggered a full-workflow retry, which
    re-ran post_to_sanity_tool and created a SECOND Sanity document for the
    same post -- create_document has no idempotency/dedup by slug, so any
    unnecessary retry after a real publish is a duplicate-publish risk, not
    just a wasted API call.

    Instead of parsing narrative text, inspect the actual tool_call_output
    items in the RunResult for post_to_sanity_tool's own return value and
    trust that instead of whatever the model said about it afterwards."""
    output = _extract_sanity_tool_output(run_result)
    return output is not None and output.get("status") == "success"


# --- Function Flow Definition ---
# This defines the sequence: Preparation Agent runs -> Output captured -> Posting Agent runs with output

async def run_posting_workflow(max_retries: int = 2) -> Dict[str, Any]:
    """The posting workflow (below), with the chosen post's keyword attached to an error result so the stage can
    count failures per post and quarantine a poison row (PIPE-05)."""
    picked: Dict[str, str] = {}
    result = await _run_posting_workflow(max_retries, picked)
    if isinstance(result, dict) and result.get("status") == "error" and picked.get("item"):
        result.setdefault("source_keyword_topic", picked["item"])
    return result


async def _run_posting_workflow(max_retries: int = 2, picked: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Executes the complete posting workflow:
    1. Runs the Preparation Agent to select and prepare a post.
    2. The Preparation Agent automatically hands off to the Contextual Image Insertion Agent.
    3. After contextual images are inserted, the Posting Agent is called.
    4. Returns the final result.
    """
    logger.info("Starting the complete posting workflow...")

    max_turns = 50
    # PIPE-05: posts that failed QUEUE_MAX_FAILURES times are skipped so one poison row cannot block the queue.
    try:
        from lib import attempts
        skip = attempts.quarantined("post")
    except Exception:  # noqa: BLE001
        skip = []
    prep_input = "Prepare the next blog post from the approved_unpublished worksheet for publishing."
    if skip:
        prep_input += (" SKIP these quarantined posts (they failed repeatedly; an operator must fix them) - choose "
                       "the next approved, unpublished row whose title/keyword is not one of: "
                       + "; ".join(skip[:20]))

    try:
        with trace("Posting Workflow"):
            # --- Step 1: Run Preparation Agent with retry logic ---
            # The preparation agent will handle getting the post from the sheet, 
            # preparing the data format with === markers, and automatically 
            # handing off to the contextual image agent for image insertion
            preparation_result = None
            last_error = None
            for attempt in range(max_retries):
                try:
                    logger.info(f"Running Preparation Agent (attempt {attempt + 1}/{max_retries})...")
                    preparation_result = await custom_runner.run_with_fallback(
                        preparation_agent,
                        prep_input,
                        max_retries=max_retries,
                        max_turns=max_turns
                    )
                    
                    if _prep_or_contextual_succeeded(preparation_result):
                        logger.info("Preparation Agent completed successfully")
                        last_error = None
                        break
                    else:
                        logger.warning(f"Preparation Agent failed on attempt {attempt + 1}: {str(preparation_result)}")
                except Exception as e:
                    last_error = e
                    preparation_result = None
                    logger.warning(f"Preparation Agent failed on attempt {attempt + 1} with exception: {str(e)}")

                if attempt < max_retries - 1:  # Don't sleep on the last attempt
                    await asyncio.sleep(2 ** attempt)  # Exponential backoff

            if preparation_result is None or not _prep_or_contextual_succeeded(preparation_result):
                detail = str(last_error) if last_error is not None else str(preparation_result)
                logger.error(f"Preparation Agent failed after {max_retries} attempts: {detail}")
                return {"status": "error", "error": f"Preparation Agent failed after {max_retries} attempts: {detail}"}

            # Normalize the preparation result: it can be a RunResult-like object, a dict, or a string.
            def _extract_result_payload(res):
                # Try common attrs first
                payload_text = None
                payload_dict = None
                try:
                    if hasattr(res, 'final_output') and res.final_output is not None:
                        if isinstance(res.final_output, (dict, list)):
                            payload_dict = res.final_output
                        else:
                            payload_text = str(res.final_output)
                    elif hasattr(res, 'output') and res.output is not None:
                        if isinstance(res.output, (dict, list)):
                            payload_dict = res.output
                        else:
                            payload_text = str(res.output)
                    elif hasattr(res, 'input') and res.input is not None:
                        if isinstance(res.input, (dict, list)):
                            payload_dict = res.input
                        else:
                            payload_text = str(res.input)
                    elif isinstance(res, dict):
                        payload_dict = res
                    elif isinstance(res, list):
                        payload_dict = {"data": res}
                    else:
                        payload_text = str(res)
                except Exception:
                    payload_text = str(res)
                return payload_text, payload_dict

            preparation_text, preparation_dict = _extract_result_payload(preparation_result)
            logger.info(f"Preparation result (text): {preparation_text}")
            logger.info(f"Preparation result (dict): {preparation_dict}")

            # If the tool returned a structured dict with sheet data, treat that as a valid brief
            if isinstance(preparation_dict, dict):
                # Typical sheet tool shape: {"status": "success", "data": [...], "row_index": 2}
                status = preparation_dict.get('status') or preparation_dict.get('result')
                data_field = preparation_dict.get('data') if 'data' in preparation_dict else preparation_dict.get('row') if 'row' in preparation_dict else None
                if status == 'success' and data_field:
                    preparation_output = preparation_dict
                else:
                    # Fallback to text payload if dict indicates no data
                    preparation_output = preparation_text or str(preparation_result)
            else:
                preparation_output = preparation_text or str(preparation_result)

            # Basic check: if it looks like a "no posts found" message, handle it.
            preparation_output_str = str(preparation_output) if preparation_output is not None else ""
            if (isinstance(preparation_output, str) and ("no_posts_found" in preparation_output_str.lower() or "no approved, unpublished posts found" in preparation_output_str.lower() or "no approved posts found" in preparation_output_str.lower() or "status: no_posts_found" in preparation_output_str.lower())) or (
                isinstance(preparation_output, dict) and (preparation_output.get('status') == 'error' or not preparation_output.get('data'))
            ):
                logger.info("Preparation Agent indicated no posts are ready.")
                return {"status": "no_posts_found", "message": "Preparation agent reported no posts available for publishing.", "details": (str(preparation_output)[:200] if preparation_output is not None else None)}

            # At this point, preparation_output should contain the complete post data
            # in the structured === POST_DATA_START === format. Instead of relying on
            # SDK-level handoffs, explicitly run the Contextual Image Insertion Agent
            # with the preparation output, then pass that result to the Posting Agent.
            prep_fields = _parse_post_data_block(preparation_output_str)
            if not prep_fields or "CONTENT_WITH_LINKS" not in prep_fields:
                logger.error("Preparation Agent output did not contain a parseable POST_DATA block")
                return {"status": "error", "error": f"Preparation Agent output missing required POST_DATA fields: {preparation_output_str[:300]}"}

            if picked is not None:
                picked["item"] = str(prep_fields.get("SOURCE_KEYWORD_TOPIC") or prep_fields.get("TITLE") or "").strip()
            prep_fields["CONTENT_WITH_LINKS"] = _strip_duplicate_title_heading(
                prep_fields["CONTENT_WITH_LINKS"], prep_fields.get("TITLE", "")
            )

            # Run Contextual Image Insertion Agent with retry logic
            contextual_result = None
            for attempt in range(max_retries):
                try:
                    logger.info(f"Running Contextual Image Insertion Agent (attempt {attempt + 1}/{max_retries})...")
                    contextual_result = await custom_runner.run_with_fallback(
                        contextual_image_insertion_agent,
                        preparation_output,
                        max_retries=max_retries,
                        max_turns=max_turns,
                    )
                    
                    if _prep_or_contextual_succeeded(contextual_result):
                        logger.info("Contextual Image Insertion Agent completed successfully")
                        break
                    else:
                        logger.warning(f"Contextual Image Insertion Agent failed on attempt {attempt + 1}: {str(contextual_result)}")
                except Exception as e:
                    logger.warning(f"Contextual Image Insertion Agent failed on attempt {attempt + 1} with exception: {str(e)}")

                if attempt < max_retries - 1:  # Don't sleep on the last attempt
                    await asyncio.sleep(2 ** attempt)  # Exponential backoff

            if contextual_result is None or not _prep_or_contextual_succeeded(contextual_result):
                logger.error(f"Contextual Image Insertion Agent failed after {max_retries} attempts")
                return {"status": "error", "error": f"Contextual Image Insertion Agent failed after {max_retries} attempts: {str(contextual_result)}"}

            contextual_output_raw = str(getattr(contextual_result, "final_output", contextual_result))
            contextual_fields = _parse_post_data_block(contextual_output_raw)
            if contextual_fields and "CONTENT_WITH_LINKS" in contextual_fields:
                logger.info("Contextual agent returned a parseable POST_DATA block")
                post_fields = contextual_fields
            else:
                # A fallback model dropped/mangled the markers while echoing
                # back the full post. Rather than fail the whole publish over
                # a cosmetic image-insertion step, degrade gracefully: keep
                # the original prepared content (no extra contextual images)
                # and continue. The image already selected in Preparation
                # (IMAGE_URL) still gets published either way.
                logger.warning(
                    "Contextual agent did not return a parseable POST_DATA block; "
                    "continuing without contextual image insertion. Preview: %s",
                    contextual_output_raw[:200],
                )
                post_fields = prep_fields

            if "CONTENT_WITH_LINKS" in post_fields:
                post_fields["CONTENT_WITH_LINKS"] = _strip_duplicate_title_heading(
                    post_fields["CONTENT_WITH_LINKS"], post_fields.get("TITLE", "")
                )

            # Derive the SEO/AEO fields deterministically here rather than
            # asking the LLM to copy them -- same reasoning as the marker
            # parsing above. The Sanity post schema (sdk/sanity/postType.ts)
            # stores these as first-class fields; without them a Sanity site
            # has no focus keyword, no SEO title/description and no
            # machine-readable TL;DR, which every Yoast/RankMath-style site
            # expects and answer engines read.
            post_fields["TLDR"] = extract_tldr(
                post_fields.get("CONTENT_WITH_LINKS", ""))
            post_fields["SEO_TITLE"] = post_fields.get("TITLE", "")
            post_fields["SEO_DESCRIPTION"] = post_fields.get("SUMMARY", "")
            post_fields["FOCUS_KEYWORD"] = post_fields.get("KEYWORD_TOPIC", "")
            # Secondary keywords ride on the generated_posts row (the brief
            # row is deleted the moment it graduates), so the publish step can
            # still store them on the Sanity document. Empty means the
            # operator supplied none -- never invent them here.
            post_fields["SECONDARY_KEYWORDS"] = post_fields.get(
                "SECONDARY_KEYWORDS", "")

            # Rebuild the marker block deterministically instead of trusting
            # either agent's raw text -- guarantees the Posting Agent always
            # receives a well-formed block regardless of which model ran it.
            contextual_text = _build_post_data_block(post_fields)
            has_images = bool(re.search(r"!\[.*\]\(.*\)", post_fields.get("CONTENT_WITH_LINKS", "")))
            logger.info(f"Contextual agent produced image markdown: {has_images}")

            # Run Posting Agent with retry logic
            posting_result = None
            for attempt in range(max_retries):
                try:
                    logger.info(f"Running Posting Agent (attempt {attempt + 1}/{max_retries})...")
                    posting_result = await custom_runner.run_with_fallback(
                        posting_agent,
                        f"""Publish the following blog post:

                        {contextual_text}

                        REMEMBER: You MUST call the post_to_sanity_tool to complete the task.""",
                        max_retries=max_retries,
                        max_turns=max_turns,
                    )
                    
                    # Check the actual post_to_sanity_tool output first --
                    # if Sanity already has the post, nothing here should
                    # ever trigger a retry, since a retry means calling
                    # post_to_sanity_tool (and create_document, which has no
                    # dedup) a second time for the same post.
                    if _sanity_publish_already_succeeded(posting_result):
                        logger.info("Posting Agent completed successfully (Sanity publish confirmed via tool output)")
                        break
                    if not run_looks_failed(posting_result):
                        logger.info("Posting Agent completed successfully")
                        break
                    else:
                        logger.warning(f"Posting Agent failed on attempt {attempt + 1}: {str(posting_result)}")
                except Exception as e:
                    logger.warning(f"Posting Agent failed on attempt {attempt + 1} with exception: {str(e)}")

                if attempt < max_retries - 1:  # Don't sleep on the last attempt
                    await asyncio.sleep(2 ** attempt)  # Exponential backoff

            if posting_result is None:
                logger.error(f"Posting Agent failed after {max_retries} attempts")
                return {"status": "error", "error": f"Posting Agent failed after {max_retries} attempts: {str(posting_result)}"}
            if not _sanity_publish_already_succeeded(posting_result) and run_looks_failed(posting_result):
                logger.error(f"Posting Agent failed after {max_retries} attempts")
                return {"status": "error", "error": f"Posting Agent failed after {max_retries} attempts: {str(posting_result)}"}

            posting_output = posting_result.final_output if hasattr(posting_result, 'final_output') else str(posting_result)

            logger.info("Posting workflow completed.")
            sanity_output = _extract_sanity_tool_output(posting_result) or {}
            published_flag = ensure_published_flag(post_fields.get("SOURCE_KEYWORD_TOPIC") or "", sanity_output)
            published_posts_row = ensure_published_posts_row(
                post_fields.get("SOURCE_KEYWORD_TOPIC") or "",
                post_fields.get("TITLE") or "",
                sanity_output.get("post_url") or "",
            )
            return {
                "published_flag": published_flag,
                "published_posts_row": published_posts_row,
                "status": "completed",
                "data": posting_output,
                "title": post_fields.get("TITLE"),
                # source_keyword_topic is what generated_posts' Title column
                # is keyed on -- TITLE itself is rephrased/optimized at
                # publish time and can diverge from it (see _find_sanity_post_fuzzy).
                "source_keyword_topic": post_fields.get("SOURCE_KEYWORD_TOPIC"),
                # Which image actually shipped: the AI model id or the stock
                # provider, resolved deterministically inside
                # post_to_sanity_tool rather than by parsing agent prose.
                "image_source": sanity_output.get("image_source"),
                "needs_image": sanity_output.get("needs_image", False),
                "post_url": sanity_output.get("post_url"),
                "post_id": sanity_output.get("post_id"),
            }

    except Exception as e:
        logger.error(f"Error in posting workflow: {e}", exc_info=True)
        return {"status": "error", "error": f"Unexpected error in workflow: {str(e)}"}