# sanity_adapter.py
import os
import requests
from lib.redact import redact_headers
from lib.safe_fetch import safe_get
import time
from datetime import datetime, timezone
import hashlib
import logging
import json
import uuid

from lib.site_env import site_prefix
import re
import urllib.parse
from lib import image_format
from typing import Dict, Any, Optional, List, Union
from lib.markdown_parser import markdown_to_sanity_blocks
# Configure logging for this module
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def _truthy(value: Optional[str]) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


# Fields that define "the content of this post" for change detection. Publishing metadata (timestamps, the hash
# itself) is excluded, so re-sending identical content with a new publishedAt is still "unchanged".
_FINGERPRINT_FIELDS = ("title", "summary", "slug", "categories", "content", "faqs", "focusKeyword",
                       "secondaryKeywords", "seoTitle", "seoDescription", "tldr", "mainImage", "author")


def content_fingerprint(document: Dict[str, Any]) -> str:
    """Stable hash of a post document's content fields (key order and Portable Text `_key`s ignored)."""
    def scrub(v):
        if isinstance(v, dict):
            return {k: scrub(x) for k, x in sorted(v.items()) if k != "_key"}
        if isinstance(v, list):
            return [scrub(x) for x in v]
        return v
    payload = {k: scrub(document.get(k)) for k in _FINGERPRINT_FIELDS if k in document}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


class SanityAdapter:
    """A reusable adapter for posting content to Sanity.io, handling schema correctly."""

    def __init__(self, project_id: str, dataset: str, token: str):
        if not all([project_id, dataset, token]):
            raise ValueError("project_id, dataset, and token must be provided.")

        self.project_id = project_id
        self.dataset = dataset
        self.token = token
        # Pinned HTTP API version (Sanity Content Lake versioning). The old
        # v2021-03-25 pin predates current Sanity (Studio v6 era) and is on
        # the deprecation track; keep it configurable so a single env var can
        # re-pin without a code change. Sanity's docs recommend a static UTC
        # date (e.g. 2026-07-28); the HTTP API form is `v` + that date.
        api_version = os.environ.get("SANITY_API_VERSION", "v2026-07-28").strip() or "v2026-07-28"
        if not api_version.startswith("v"):
            api_version = f"v{api_version}"
        self.api_version = api_version
        self.base_url = f"https://{self.project_id}.api.sanity.io/{self.api_version}"
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }

    def _build_query_endpoint(self, query: str, params: Optional[Dict[str, Any]] = None,
                              perspective: Optional[str] = "raw") -> str:
        """
        Builds a /data/query endpoint URL for the given GROQ query.

        GROQ parameter values (topic keywords, slugs, doc ids, etc. — which
        may originate from agent/LLM output) are passed as $-prefixed,
        JSON-encoded URL parameters rather than interpolated into the query
        text. Sanity's HTTP query API supports this natively and it's the
        documented way to avoid GROQ injection from untrusted query values.

        `perspective` mirrors Sanity's query perspective param. Default
        "raw" (drafts + published, exactly as stored) because the pinned
        apiVersion v2026-07-28 no longer exposes drafts to id lookups
        without it — probe-confirmed: create a `drafts.*` doc, query it by
        _id, result is null until `&perspective=raw` is added, while
        mutate/delete still see it. Callers serving live-site data
        (fetch_internal_links, list_posts, link-hygiene scans, link
        validation) pass perspective="published" so in-flight drafts never
        leak into related-link pools. Pass perspective=None to omit the
        param entirely (API default).
        """
        encoded_query = urllib.parse.quote(query, safe='')
        endpoint = f"/data/query/{self.dataset}?query={encoded_query}"
        for key, value in (params or {}).items():
            encoded_value = urllib.parse.quote(json.dumps(value), safe='')
            endpoint += f"&${key}={encoded_value}"
        if perspective:
            endpoint += f"&perspective={urllib.parse.quote(str(perspective), safe='')}"
        return endpoint

    def fetch_internal_links(self, topic: str, max_results: int = 3, exclude_slug: str = None, max_retries: int = 2) -> List[Dict[str, str]]:
        """
        Fetches related posts from Sanity CMS for a given topic, extracting keywords from sentence-based topics to match against category titles.
        Args:
            topic: Topic for the topic cluster (e.g., "What is AI agents").
            max_results: Maximum number of posts to return (default: 3).
            exclude_slug: Slug of the current post to exclude.
            max_retries: Number of retry attempts.
        Returns:
            List of dictionaries with title and slug (e.g., [{"title": "AI Tips", "slug": "/blog/ai-tips"}]).
        """
        from slugify import slugify

        # Preprocess topic to extract keywords
        stop_words = {"what", "is", "are", "the", "a", "an", "in", "to", "for", "and", "of"}
        topic_words = [word.lower() for word in topic.lower().split() if word not in stop_words]
        if not topic_words:
            topic_words = [topic.lower()]  # Fallback to full topic
        logger.info(f"Extracted keywords from topic '{topic}': {topic_words}")

        # Build query for exact or partial match on category titles. Each
        # keyword is passed as a named $param (see _build_query_endpoint)
        # instead of being interpolated into the query text.
        params: Dict[str, Any] = {f"word{i}": f"*{word}*" for i, word in enumerate(topic_words)}
        query_conditions = ' || '.join([f'categories[]->title match $word{i}' for i in range(len(topic_words))])
        query = f'*[_type == "post" && ({query_conditions})]'
        if exclude_slug:
            query += ' && slug.current != $excludeSlug'
            params["excludeSlug"] = exclude_slug
        # Order by newest first so the same old posts don't dominate every
        # internal link set; fetch 3x and slice to max_results for variety.
        fetch_limit = max_results * 3
        query += f' | order(_createdAt desc)[0...{fetch_limit}]{{title, "slug": slug.current, summary}}'

        endpoint = self._build_query_endpoint(query, params, perspective="published")
        attempt = 0
        results = []

        while attempt < max_retries:
            try:
                response = self._make_request("GET", endpoint)
                response.raise_for_status()
                results = response.json().get("result", [])
                if results:
                    logger.info(f"Fetched {len(results)} internal links for keywords {topic_words}.")
                else:
                    logger.info(f"No matches for keywords {topic_words} on a successful query -- falling through to the broader query, not retrying an identical request.")
                # A successful request (whether or not it found matches) is a
                # definitive answer, not a transient failure -- break either
                # way. Confirmed live: this used to only break when `results`
                # was truthy, so a legitimately-empty-but-successful response
                # (200 OK, zero matching posts) never incremented `attempt`
                # either (that only happens in the except branch below), and
                # the loop condition `attempt < max_retries` stayed true
                # forever -- an actual infinite loop hammering the same
                # identical Sanity query with no delay, for 15+ minutes
                # straight until the GitHub Actions job's own timeout killed
                # it. Only genuine request failures (caught below) should
                # consume a retry attempt.
                break
            except Exception as e:
                logger.warning(f"Query failed for keywords {topic_words} (attempt {attempt + 1}): {e}")
                attempt += 1
                if attempt < max_retries:
                    time.sleep(2 ** attempt)

        # Fallback: broader query using first keyword
        if not results:
            logger.info(f"No matches for keywords {topic_words}. Trying broader query.")
            broad_params: Dict[str, Any] = {"word0": f"*{topic_words[0]}*"}
            broad_query = '*[_type == "post" && categories[]->title match $word0'
            if exclude_slug:
                broad_query += ' && slug.current != $excludeSlug'
                broad_params["excludeSlug"] = exclude_slug
            broad_query += f' | order(_createdAt desc)[0...{fetch_limit}]{{title, "slug": slug.current, summary}}'
            broad_endpoint = self._build_query_endpoint(broad_query, broad_params, perspective="published")
            attempt = 0
            while attempt < max_retries:
                try:
                    response = self._make_request("GET", broad_endpoint)
                    response.raise_for_status()
                    results = response.json().get("result", [])
                    logger.info(f"Fetched {len(results)} internal links from broader query for '{topic_words[0]}'.")
                    break
                except Exception as e:
                    logger.warning(f"Broad query failed (attempt {attempt + 1}): {e}")
                    attempt += 1
                    if attempt < max_retries:
                        time.sleep(2 ** attempt)
                    else:
                        logger.error(f"Failed to fetch internal links after {max_retries} attempts.")
                        return []

        # Validate relevance - but be less strict if we have results
        # Limit to max_results
        results = results[:max_results]
        validated_links = []
        for post in results:
            title = post.get("title", "").lower()
            slug = post.get("slug", "").lower()
            summary = post.get("summary", "")
            
            # Check if the post is relevant to any of the topic keywords
            is_relevant = any(word in title or word in slug for word in topic_words)
            
            # Include the post regardless of relevance (better to have some links than none)
            validated_links.append({"title": post["title"], "slug": f"{site_prefix()}{post['slug']}", "summary": summary})
            if not is_relevant:
                logger.info(f"Including potentially less relevant post: title='{post['title']}', slug='{post['slug']}'")
        
        logger.info(f"Validated {len(validated_links)} internal links for topic '{topic}'.")
        return validated_links



    def _make_request(self, method: str, endpoint: str, data: Optional[Dict[str, Any]] = None, max_retries: int = 3) -> requests.Response:
        """Makes an HTTP request with retry logic."""
        url = f"{self.base_url}{endpoint}"
        attempt = 0
        while attempt < max_retries:
            try:
                # Log the shape of the call, never the body: it is the whole article, and this
                # output lands in public CI logs (plan SEC-11).
                print(f"Making {method} request to {url} (Attempt {attempt + 1})")
                if data:
                    print(f"Request body: {len(json.dumps(data, default=str))} bytes")
                response = requests.request(method, url, headers=self.headers, json=data, timeout=30)
                print(f"Response Status: {response.status_code}")
                # Surface Sanity's API-version deprecation notices: deprecated
                # pins answer with X-Sanity-Warning / X-Sanity-Deprecated and a
                # removed pin returns 410 -- log loudly before that happens.
                warning = response.headers.get("X-Sanity-Warning")
                deprecated = response.headers.get("X-Sanity-Deprecated")
                if warning or deprecated:
                    logger.warning(
                        "Sanity API version notice for %s: deprecated=%s warning=%s",
                        self.api_version, deprecated, warning,
                    )
                # 429 and transient 5xx used to be handed straight back as a failure: only connection
                # exceptions were retried, so a rate-limited publish just failed (plan ADP-06).
                if response.status_code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                    attempt += 1
                    try:
                        delay = min(float(response.headers.get("Retry-After", "")), 30.0)
                    except ValueError:
                        delay = float(2 ** attempt)
                    logger.warning("Sanity returned %s; retrying in %.0fs (attempt %d/%d)",
                                   response.status_code, delay, attempt + 1, max_retries)
                    time.sleep(delay)
                    continue
                return response
            except requests.exceptions.RequestException as e:
                attempt += 1
                logger.warning(f"Request failed (attempt {attempt}/{max_retries}): {e}")
                if attempt < max_retries:
                    time.sleep(2 ** attempt) # Exponential backoff
                else:
                    logger.error(f"Request failed after {max_retries} attempts.")
                    raise e

    def ensure_document_exists(self, doc_type: str, doc_id: str, fields: Optional[Dict[str, Any]] = None, max_retries: int = 3) -> bool:
        """
        Checks if a document exists, and creates it with default fields if it doesn't.
        """
        query = '*[_type == $docType && _id == $docId]'
        query_url_with_params = self._build_query_endpoint(query, {"docType": doc_type, "docId": doc_id})

        try:
            # Use the corrected URL
            response = self._make_request("GET", query_url_with_params, data=None, max_retries=max_retries)
            response.raise_for_status()
            result = response.json()
            if result.get("result"):
                logger.info(f"Document {doc_type} with ID {doc_id} already exists.")
                return True
        except Exception as e:
            logger.warning(f"Error checking if {doc_type} {doc_id} exists: {e}. Proceeding to create.")

        # Document doesn't exist or check failed, try to create
        mutate_url = f"{self.base_url}/data/mutate/{self.dataset}"
        default_doc = {"_type": doc_type, "_id": doc_id}
        if fields:
            default_doc.update(fields)
        payload = {"mutations": [{"createIfNotExists": default_doc}]}

        try:
            response = self._make_request("POST", f"/data/mutate/{self.dataset}", data=payload, max_retries=max_retries)
            response.raise_for_status()
            logger.info(f"Ensured document {doc_type} with ID {doc_id} exists.")
            return True
        except Exception as e:
             logger.error(f"Failed to ensure document {doc_type} {doc_id} exists: {e}")
             return False # Indicate failure


    def list_categories(self, max_retries: int = 2) -> List[str]:
        """Returns the title of every existing category document. Used to
        give the Preparation Agent (posting_agent.py, the actual place
        CATEGORIES gets invented per-post at publish time) visibility into
        what already exists before it names a new category, so it can reuse
        "AI Agents" instead of independently inventing "AI Agent Tools" on
        one run and "AI-Powered Agents" on the next -- each publish run has
        no memory of prior runs' naming choices otherwise."""
        query = '*[_type == "category" && defined(title)].title'
        query_url = self._build_query_endpoint(query)
        try:
            response = self._make_request("GET", query_url, data=None, max_retries=max_retries)
            response.raise_for_status()
            result = response.json().get("result", [])
            return sorted({str(t).strip() for t in result if str(t).strip()})
        except Exception as e:
            logger.warning(f"[SanityAdapter.list_categories] Failed to list categories: {e}")
            return []

    def resolve_categories_to_refs(self, category_names: List[str], max_retries: int = 3) -> List[Dict[str, str]]:
        """
        Resolves a list of category names/slugs to Sanity references,
        creating the category document if one doesn't already exist for
        that slug.

        Confirmed live: the Preparation Agent (posting_agent.py) invents a
        fresh, freeform CATEGORIES list per post at publish time (no fixed
        taxonomy shared across posts, and no memory of prior runs' naming
        choices -- e.g. one post got ["AI", "Automation", "Digital FTE"] on
        one attempt and ["AI Agents", "Automation", "Digital FTE"] on a
        retry). Requiring the category to already exist meant almost every post's
        categories were silently dropped the first time a given name was
        used -- logged as a warning and skipped, never surfaced anywhere a
        human would see it -- resulting in posts showing as
        "Uncategorized" on the live site. Auto-creates missing categories
        instead, using the same createIfNotExists idempotent pattern
        already used for authors (ensure_document_exists) and posts
        (create_document), keyed on a deterministic slug-derived _id so
        reusing a category name across posts reuses the same document
        rather than creating duplicates.
        """
        category_refs = []
        if not category_names:
            return category_refs

        from slugify import slugify # Ensure slugify is available

        # Build query for multiple slugs
        slug_params: Dict[str, Any] = {f"slug{i}": slugify(name) for i, name in enumerate(category_names)}
        slug_conditions = ' || '.join([f'slug.current == $slug{i}' for i in range(len(category_names))])
        query = f'*[_type == "category" && ({slug_conditions})][0...{len(category_names)}]{{_id, slug}}'
        query_url_with_params = self._build_query_endpoint(query, slug_params)

        found_slugs: Dict[str, str] = {}
        try:
            response = self._make_request("GET", query_url_with_params, data=None, max_retries=max_retries)
            response.raise_for_status()
            results = response.json().get("result", [])
            for cat_doc in results:
                if 'slug' in cat_doc and 'current' in cat_doc['slug']:
                    found_slugs[cat_doc['slug']['current']] = cat_doc['_id']
        except Exception as e:
            logger.error(f"Error querying existing categories: {e}")
            # Fall through -- still try to create/reference each category
            # below via its deterministic _id instead of giving up entirely.

        for name in category_names:
            slug = slugify(name)
            if not slug:
                continue
            cat_id = found_slugs.get(slug)
            if not cat_id:
                cat_id = f"category-{slug}"
                created = self.ensure_document_exists(
                    "category", cat_id, {"title": name, "slug": {"_type": "slug", "current": slug}}
                )
                if not created:
                    logger.warning(f"Failed to create category '{name}' (slug '{slug}'); skipping reference.")
                    continue
                logger.info(f"Created new category document for '{name}' (slug '{slug}').")
            category_refs.append({
                "_key": str(uuid.uuid4()),
                "_type": "reference",
                "_ref": cat_id
            })
        return category_refs


    # Inside your SanityAdapter class

    def upload_image(self, image_path: str, max_retries: int = 3,
                     alt_text: Optional[str] = None) -> Dict[str, Any]:
        """
        Uploads an image to Sanity's asset store using the v1 API endpoint.
        Based on the confirmed working snippet.

        `alt_text` is optional descriptive text carried in the return metadata;
        `metadata.dimensions` (width/height) comes from the real image header so
        the caller can record dimensions without a second decode (seo-pack C8).
        """
        # Normalize the path to handle different path separators
        normalized_path = os.path.normpath(image_path) if image_path else None
        logger.info(f"[SanityAdapter.upload_image] Attempting to upload image from path: {normalized_path}")
        logger.info(f"[SanityAdapter.upload_image] Current working directory: {os.getcwd()}")
        logger.info(f"[SanityAdapter.upload_image] File exists check: {os.path.exists(normalized_path) if normalized_path else False}")
        
        # Check if file exists
        if not os.path.exists(normalized_path):
            error_msg = f"Image file not found at path: {normalized_path}. Current working directory: {os.getcwd()}"
            logger.error(f"[SanityAdapter.upload_image] {error_msg}")
            return {"success": False, "error": error_msg}
        
        try:
            # Basic validation (from working snippet)
            from PIL import Image
            img = Image.open(normalized_path)
            img.verify() # Verifies it's a valid image file
            img_size = os.path.getsize(normalized_path)
            logger.info(f"[SanityAdapter.upload_image] Validated image file: {normalized_path}, Size: {img_size} bytes")
        except Exception as e:
            error_msg = f"Invalid image file '{normalized_path}': {str(e)}"
            logger.error(f"[SanityAdapter.upload_image] {error_msg}")
            return {"success": False, "error": error_msg}
        
        # Update the path to use the normalized version
        image_path = normalized_path
        alt_clean = " ".join(str(alt_text or "").split()).strip()[:125] or None
        dims = image_format.dimensions_from_path(normalized_path)

        # Construct URL with filename. Use the same dated API version as the
        # rest of this adapter (self.base_url) instead of the old unversioned
        # "v1" alias, so mutate/query/upload all target one consistent,
        # documented API version.
        filename_encoded = urllib.parse.quote(os.path.basename(image_path))
        upload_url = f"{self.base_url}/assets/images/{self.dataset}?filename={filename_encoded}"

        # Sniff the actual bytes rather than trusting the file extension --
        # flux-2 hands back JPEG even for images written to a `.png` path,
        # and a lying Content-Type makes Sanity store the asset under the
        # wrong format.
        with open(image_path, "rb") as fh:
            mime_type = image_format.sniff_mime(fh.read(16), fallback="image/jpeg")
        logger.debug(f"[SanityAdapter.upload_image] Sniffed MIME type: {mime_type}")

        # Prepare headers (from working snippet)
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": mime_type # Explicitly set Content-Type
        }

        attempt = 0
        while attempt < max_retries:
            try:
                # Read image data (implicitly done in working snippet by reading file for requests.post 'data' param)
                with open(image_path, 'rb') as f:
                    image_data = f.read() # Read raw bytes

                logger.debug(f"[SanityAdapter.upload_image] Attempt {attempt + 1} - Upload URL: {upload_url}")
                logger.debug(f"[SanityAdapter.upload_image] Attempt {attempt + 1} - Headers: {redact_headers(headers)}")
                logger.debug(f"[SanityAdapter.upload_image] Attempt {attempt + 1} - Data size: {len(image_data)} bytes")
                # Log first few bytes to verify
                logger.debug(f"[SanityAdapter.upload_image] Attempt {attempt + 1} - First 20 bytes (hex): {image_data[:20].hex()}")

                # Make request (from working snippet logic)
                logger.info(f"[SanityAdapter.upload_image] Uploading image (raw data): {image_path} (Attempt {attempt + 1})")
                response = requests.post(upload_url, headers=headers, data=image_data, timeout=60)

                logger.info(f"[SanityAdapter.upload_image] Upload response status: {response.status_code}")

                if response.status_code in [200, 201]:
                    try:
                        result = response.json()
                        asset_document = result.get('document')
                        if asset_document and '_id' in asset_document:
                            asset_id = asset_document['_id']
                            logger.info(f"[SanityAdapter.upload_image] Image uploaded successfully. Asset ID: {asset_id}")
                            out_upload: Dict[str, Any] = {
                                "success": True,
                                "asset_id": asset_id,
                                "url": asset_document.get('url'),
                                "original_filename": asset_document.get('originalFilename')
                            }
                            meta: Dict[str, Any] = {}
                            if dims:
                                out_upload["dimensions"] = dict(dims)
                                out_upload["width"] = int(dims["width"])
                                out_upload["height"] = int(dims["height"])
                                meta["dimensions"] = dict(dims)
                            if alt_clean:
                                out_upload["alt_text"] = alt_clean
                                meta["alt_text"] = alt_clean
                            if meta:
                                out_upload["metadata"] = meta
                            return out_upload
                        else:
                            error_msg = f"Upload successful but unexpected response structure: {result}"
                            logger.error(f"[SanityAdapter.upload_image] {error_msg}")
                            return {"success": False, "error": error_msg}
                    except ValueError as ve: # JSON decode error
                        error_msg = f"Failed to decode JSON response: {ve}. Response text: {response.text[:200]}..."
                        logger.error(f"[SanityAdapter.upload_image] {error_msg}")
                        return {"success": False, "error": error_msg}
                else:
                    # Handle non-2xx status codes
                    error_text = response.text
                    try:
                        error_json = response.json()
                        error_text = error_json.get('message', error_text)
                    except:
                        pass # Use raw response text if JSON parsing fails
                    error_msg = f"Image upload failed (Status {response.status_code}): {error_text}"
                    logger.error(f"[SanityAdapter.upload_image] {error_msg}")
                    # Don't retry on client errors (4xx)
                    if 400 <= response.status_code < 500:
                        return {"success": False, "error": error_msg}

            except FileNotFoundError:
                error_msg = f"Image file not found: {image_path}"
                logger.error(f"[SanityAdapter.upload_image] {error_msg}")
                return {"success": False, "error": error_msg}
            except requests.exceptions.RequestException as e:
                # Network errors, timeouts, etc.
                error_msg = f"Network error during image upload (Attempt {attempt + 1}): {e}"
                logger.warning(f"[SanityAdapter.upload_image] {error_msg}")
            except Exception as e:
                # Catch other unexpected errors during upload attempt
                error_msg = f"Unexpected error during image upload (Attempt {attempt + 1}): {e}"
                logger.error(f"[SanityAdapter.upload_image] {error_msg}", exc_info=True)

            # If we reach here, the attempt failed
            attempt += 1
            if attempt < max_retries:
                wait_time = 2 ** attempt # Exponential backoff
                logger.info(f"[SanityAdapter.upload_image] Retrying in {wait_time} seconds...")
                time.sleep(wait_time)
            else:
                final_error_msg = f"Image upload failed after {max_retries} attempts."
                logger.error(f"[SanityAdapter.upload_image] {final_error_msg}")
                return {"success": False, "error": final_error_msg}

        # This line should not be reached due to the return in the loop, but added for safety
        return {"success": False, "error": "Max retries exceeded in upload_image (Unexpected flow)"}


    # Inside your SanityAdapter class

    def _find_existing_post(self, doc_id: str, slug: str) -> Optional[Dict[str, Any]]:
        """The document that already owns this id, or - for a Studio-authored post with a random id - this
        slug. Returns {_id, _rev, contentHash, engineArticleId, publishedAt} or None."""
        query = ('*[_type == "post" && (_id == $id || slug.current == $slug)][0]'
                 '{_id, _rev, contentHash, engineArticleId, publishedAt}')
        url = self._build_query_endpoint(query, {"id": doc_id, "slug": slug})
        resp = self._make_request("GET", url, data=None, max_retries=2)
        resp.raise_for_status()
        return resp.json().get("result") or None

    def upsert_post_document(self, document: Dict[str, Any]) -> Dict[str, Any]:
        """Create the post, or bring an existing one up to date - never silently do nothing.

        `createIfNotExists` alone (what this used to be) reports success when the id already exists and writes
        NOTHING: a retry carrying corrected content, or a different article that slugifies to the same slug,
        looked published and was not (ADP-01). Now:
          * nothing there            -> createIfNotExists
          * same content hash        -> success, `unchanged: True` (the idempotent retry case)
          * same engine article id   -> patch the changed fields, guarded by ifRevisionID
          * a DIFFERENT article, or a Studio-authored post, owns the slug -> an explicit `slug_conflict` error
        """
        doc_id = document.get("_id") or ""
        slug = (document.get("slug") or {}).get("current", "")
        base_id = doc_id[len("drafts."):] if doc_id.startswith("drafts.") else doc_id
        try:
            existing = self._find_existing_post(doc_id, slug)
        except Exception as e:  # noqa: BLE001 - if we cannot look, fall back to the safe create-if-missing
            logger.warning(f"[SanityAdapter.upsert_post_document] existence check failed ({e}); using createIfNotExists")
            return self.create_document(document)
        if existing is None:
            return self.create_document(document)

        ours = str(document.get("engineArticleId") or "")
        theirs = str(existing.get("engineArticleId") or "")
        same_doc = existing.get("_id") in (doc_id, base_id, f"drafts.{base_id}")
        if existing.get("contentHash") and existing.get("contentHash") == document.get("contentHash") and same_doc:
            return {"success": True, "document_id": existing["_id"], "unchanged": True}
        owned = same_doc and (not ours or not theirs or ours == theirs)
        if not owned:
            return {"success": False, "slug_conflict": True, "existing_id": existing.get("_id"),
                    "error": (f"slug '{slug}' is already used by another post ({existing.get('_id')}"
                              f"{', engine article ' + theirs if theirs else ', authored in Studio'}). "
                              "Choose a different slug or update that post deliberately.")}
        patch_fields = {k: v for k, v in document.items()
                        if k not in ("_id", "_type", "publishedAt")}      # keep the original first-published date
        patch: Dict[str, Any] = {"id": existing["_id"], "set": patch_fields}
        if existing.get("_rev"):
            patch["ifRevisionID"] = existing["_rev"]
        try:
            resp = self._make_request("POST", f"/data/mutate/{self.dataset}",
                                      data={"mutations": [{"patch": patch}]}, max_retries=3)
            resp.raise_for_status()
            return {"success": True, "document_id": existing["_id"], "updated": True}
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 409:
                return {"success": False, "conflict": True,
                        "error": "The post changed in Sanity while it was being updated; nothing was overwritten. Retry."}
            return {"success": False, "error": f"Update failed: {e}"}
        except Exception as e:  # noqa: BLE001
            return {"success": False, "error": f"Update failed: {e}"}

    def create_document(self, document: Dict[str, Any], max_retries: int = 3) -> Dict[str, Any]:
        """
        Creates a document in Sanity using the Mutations API's createIfNotExists,
        keyed on the caller-supplied document["_id"]. This makes the call
        idempotent: retrying it (network retry, agent-level retry, or a second
        pipeline run racing on the same slug) after a first call already
        succeeded is a safe no-op instead of a second live document with a
        fresh random ID. Previously used plain `create` with no client _id and
        tried to guess the resulting ID out of the response body -- since we
        now choose the _id ourselves, there's nothing left to guess.
        """
        if not document.get("_id"):
            return {"success": False, "error": "create_document requires document['_id'] to be set for idempotency."}

        document_id = document["_id"]
        endpoint = f"/data/mutate/{self.dataset}"
        payload = {
            "mutations": [
                {
                    "createIfNotExists": document
                }
            ]
        }

        attempt = 0
        while attempt < max_retries:
            try:
                full_url = f"{self.base_url}{endpoint}"
                logger.debug(f"[SanityAdapter.create_document] Using Mutations API (createIfNotExists)")
                logger.debug(f"[SanityAdapter.create_document] Constructed full URL: {full_url}")
                logger.info(f"[SanityAdapter.create_document] Attempt {attempt + 1}: Making POST request for _id={document_id}")
                logger.debug(f"[SanityAdapter.create_document] URL: {full_url}")
                logger.debug(f"[SanityAdapter.create_document] Headers: {redact_headers(self.headers)}")
                logger.debug(f"[SanityAdapter.create_document] Payload: {len(json.dumps(payload, default=str))} bytes")

                response = self._make_request("POST", endpoint, data=payload, max_retries=3)
                response.raise_for_status()

                result_data = response.json()
                logger.debug(f"[SanityAdapter.create_document] Response JSON: {json.dumps(result_data, indent=2)}")

                if "error" in result_data:
                    error_details = result_data["error"]
                    logger.error(f"[SanityAdapter.create_document] API returned 200 but body contains error: {error_details}")
                    return {"success": False, "error": f"API error in response body: {error_details}"}

                logger.info(f"[SanityAdapter.create_document] Document ensured with ID: {document_id}")
                return {
                    "success": True,
                    "document_id": document_id,
                    "results": result_data
                }


            except requests.exceptions.HTTPError as e:
                error_msg = f"HTTP error during document creation: {e}"
                try:
                    error_details = e.response.json()
                    error_msg = f"Document creation failed (HTTP {e.response.status_code}): {error_details.get('message', str(error_details))}"
                except:
                    pass
                logger.error(f"[SanityAdapter.create_document] {error_msg}")
                return {"success": False, "error": error_msg}
            except Exception as e:
                error_msg = f"Unexpected error during document creation (Attempt {attempt + 1}): {e}"
                logger.error(f"[SanityAdapter.create_document] {error_msg}", exc_info=True)

            attempt += 1
            if attempt < max_retries:
                wait_time = 2 ** attempt
                logger.info(f"[SanityAdapter.create_document] Retrying in {wait_time} seconds...")
                time.sleep(wait_time)
            else:
                final_error_msg = f"Document creation failed after {max_retries} attempts."
                logger.error(f"[SanityAdapter.create_document] {final_error_msg}")
                return {"success": False, "error": final_error_msg}

        return {"success": False, "error": "Max retries exceeded in create_document (Unexpected flow)"}



    def _markdown_to_processed_blocks(self, content: str) -> List[Dict[str, Any]]:
        """Converts Markdown to Sanity Portable Text blocks and uploads any
        embedded images (contextual images inserted mid-content) as real
        Sanity assets, replacing their raw URLs with asset references --
        Sanity's `image` block type requires an uploaded asset, it can't
        just link an external URL the way mainImage/Pexel handling allows
        elsewhere. Extracted out of post_blog so update_post_content (partial,
        post-publish content edits) gets the exact same image handling
        instead of a cheaper reimplementation that would silently break any
        post that has contextual images."""
        try:
            # NOTE: no per-line lstrip here anymore -- that erased relative
            # indentation and flattened nested lists before the parser ever
            # saw them. markdown_to_sanity_blocks does its own uniform-dedent.
            cleaned_content = content.strip() if content else ""
            logger.debug(f"Original content first 100 chars: {content[:100] if content else 'empty'}")
            logger.debug(f"Cleaned content first 100 chars: {cleaned_content[:100] if cleaned_content else 'empty'}")

            content_blocks = markdown_to_sanity_blocks(cleaned_content, debug=True)

            if not content_blocks:
                logger.warning("Markdown parser returned no blocks for content.")
                content_blocks = [{
                    "_key": str(uuid.uuid4()),
                    "_type": "block",
                    "children": [{
                        "_key": str(uuid.uuid4()),
                        "_type": "span",
                        "text": "No content generated or parsing resulted in empty blocks"
                    }],
                    "markDefs": [],
                    "style": "normal"
                }]

        except Exception as parse_error:
            error_msg = f"Error converting Markdown to Sanity blocks: {parse_error}"
            logger.error(error_msg, exc_info=True)
            fallback_content = content.strip() if content else ""
            content_blocks = [
                {
                    "_key": str(uuid.uuid4()),
                    "_type": "block",
                    "children": [
                        {
                            "_key": str(uuid.uuid4()),
                            "_type": "span",
                            "text": f"[Content Conversion Error: {str(parse_error)}]",
                            "marks": ["strong"]
                        }
                    ],
                    "markDefs": [],
                    "style": "normal"
                },
                {
                    "_key": str(uuid.uuid4()),
                    "_type": "block",
                    "children": [
                        {
                            "_key": str(uuid.uuid4()),
                            "_type": "span",
                            "text": fallback_content
                        }
                    ],
                    "markDefs": [],
                    "style": "normal"
                }
            ]

        # Process content blocks - upload images and replace URLs with asset references
        processed_blocks = []
        for block in content_blocks:
            if block.get("_type") == "image":
                # Handle embedded images in content
                image_url = block.get("asset", {}).get("url")
                if image_url:
                    logger.info(f"[SanityAdapter] Processing embedded image: {image_url}")
                    try:
                        # Download and upload the image to Sanity
                        if image_url.startswith("http"):
                            # Remote image - download first
                            # Clean the image URL by removing query parameters to avoid file system issues
                            clean_image_url = image_url.split('?')[0]
                            import tempfile
                            import requests
                            response = safe_get(clean_image_url, timeout=30)
                            response.raise_for_status()

                            # Get file extension from cleaned URL or content type
                            ext = os.path.splitext(clean_image_url)[1] or ".jpg"
                            with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
                                tmp.write(response.content)
                                temp_image_path = tmp.name

                            logger.info(f"[SanityAdapter] Downloaded image from {clean_image_url} to: {temp_image_path}")

                            # Upload to Sanity
                            upload_result = self.upload_image(temp_image_path,
                                                              alt_text=block.get("alt"))
                            os.unlink(temp_image_path)  # Clean up temp file

                            if upload_result.get("success"):
                                logger.info(f"[SanityAdapter] Successfully uploaded image: {upload_result}")
                                # Replace the image block with a proper Sanity image reference
                                new_block = {
                                    "_key": block.get("_key", str(uuid.uuid4())),
                                    "_type": "image",
                                    "asset": {
                                        "_type": "reference",
                                        "_ref": upload_result["asset_id"]
                                    }
                                }
                                # Preserve alt text and title if they exist
                                if "alt" in block:
                                    new_block["alt"] = block["alt"]
                                if "title" in block:
                                    new_block["title"] = block["title"]
                                processed_blocks.append(new_block)
                            else:
                                # If upload fails, keep the original block or create a placeholder
                                logger.warning(f"[SanityAdapter] Failed to upload embedded image: {upload_result.get('error')}")
                                # Create a text block as fallback with more descriptive error
                                alt_text = block.get("alt", "Embedded image")
                                fallback_block = {
                                    "_key": str(uuid.uuid4()),
                                    "_type": "block",
                                    "children": [
                                        {
                                            "_key": str(uuid.uuid4()),
                                            "_type": "span",
                                            "text": f"[Image: {alt_text} - Upload failed: {upload_result.get('error', 'Unknown error')}]"
                                        }
                                    ],
                                    "markDefs": [],
                                    "style": "normal"
                                }
                                processed_blocks.append(fallback_block)
                        else:
                            # Local image - upload directly
                            # Check if the file exists first
                            if os.path.exists(image_url):
                                upload_result = self.upload_image(image_url,
                                                                  alt_text=block.get("alt"))
                                if upload_result.get("success"):
                                    # Replace the image block with a proper Sanity image reference
                                    new_block = {
                                        "_key": block.get("_key", str(uuid.uuid4())),
                                        "_type": "image",
                                        "asset": {
                                            "_type": "reference",
                                            "_ref": upload_result["asset_id"]
                                        }
                                    }
                                    # Preserve alt text and title if they exist
                                    if "alt" in block:
                                        new_block["alt"] = block["alt"]
                                    if "title" in block:
                                        new_block["title"] = block["title"]
                                    processed_blocks.append(new_block)
                                else:
                                    # If upload fails, keep the original block or create a placeholder
                                    logger.warning(f"Failed to upload embedded image: {upload_result.get('error')}")
                                    # Create a text block as fallback
                                    alt_text = block.get("alt", "Embedded image")
                                    fallback_block = {
                                        "_key": str(uuid.uuid4()),
                                        "_type": "block",
                                        "children": [
                                            {
                                                "_key": str(uuid.uuid4()),
                                                "_type": "span",
                                                "text": f"[Image: {alt_text} - Upload failed: {upload_result.get('error', 'Unknown error')}]"
                                            }
                                        ],
                                        "markDefs": [],
                                        "style": "normal"
                                    }
                                    processed_blocks.append(fallback_block)
                            else:
                                logger.warning(f"Local image file does not exist: {image_url}")
                                # Create a text block as fallback
                                alt_text = block.get("alt", "Embedded image")
                                fallback_block = {
                                    "_key": str(uuid.uuid4()),
                                    "_type": "block",
                                    "children": [
                                        {
                                            "_key": str(uuid.uuid4()),
                                            "_type": "span",
                                            "text": f"[Image: {alt_text} - File not found: {image_url}]"
                                        }
                                    ],
                                    "markDefs": [],
                                    "style": "normal"
                                }
                                processed_blocks.append(fallback_block)
                    except Exception as e:
                        logger.error(f"Error processing embedded image: {e}", exc_info=True)
                        # Create a text block as fallback
                        alt_text = block.get("alt", "Embedded image")
                        fallback_block = {
                            "_key": str(uuid.uuid4()),
                            "_type": "block",
                            "children": [
                                {
                                    "_key": str(uuid.uuid4()),
                                    "_type": "span",
                                    "text": f"[Image: {alt_text} - Processing error: {str(e)}]"
                                }
                            ],
                            "markDefs": [],
                            "style": "normal"
                        }
                        processed_blocks.append(fallback_block)
                else:
                    # No URL, keep the block as is
                    processed_blocks.append(block)
            elif block.get("_type") == "block":
                # Process text blocks to make sure inline images in markdown are handled properly
                # (though our markdown parser should prevent inline images in text blocks)
                processed_blocks.append(block)
            else:
                # Other types of blocks, keep as is
                processed_blocks.append(block)

        return processed_blocks

    def find_post_by_title(self, title: str) -> Optional[Dict[str, str]]:
        """Looks up a published post's _id/slug by exact title via GROQ.
        Used by edit flows that only have the title on hand (e.g. a
        Discord-requested content edit) and need the document's real,
        authoritative _id -- recomputing it by re-slugifying the title would
        risk drifting from whatever slug was actually chosen at publish
        time (the Preparation Agent derives it, not a pure deterministic
        function of the title alone)."""
        query = '*[_type == "post" && title == $title][0]{_id, "slug": slug.current}'
        query_url = self._build_query_endpoint(query, {"title": title})
        try:
            response = self._make_request("GET", query_url, data=None, max_retries=2)
            response.raise_for_status()
            result = response.json().get("result")
            return result if result else None
        except Exception as e:
            logger.warning(f"[SanityAdapter.find_post_by_title] Lookup failed for '{title}': {e}")
            return None

    def list_posts(self) -> List[Dict[str, Any]]:
        """Returns every post document's title, slug, summary, and
        _createdAt -- _createdAt is Sanity's own system field, present
        automatically on every document regardless of schema, and the
        universal source of truth for a post's real age: unlike a
        pipeline-side sheet "Created At" column (only populated for rows
        created after that column was added this session), it exists for
        every post ever published, including ones from long before this
        pipeline tracked anything itself. `summary` is included for the
        same reason -- confirmed live, the repurpose recommendation list's
        per-post angle suggestion silently produced nothing for any post
        not tracked in the generated_posts sheet, because it was looking
        up Summary there instead of from Sanity (every published post has
        one; not every one has a sheet row). Also includes `_id` so callers
        that need to patch the doc (e.g. edit_post) don't need a second,
        exact-title-match GROQ lookup (find_post_by_title) that silently
        fails whenever the live title has since diverged from whatever
        title the sheet has on file -- confirmed live, the Preparation
        Agent's published title didn't match generated_posts' Title
        verbatim, so exact match found nothing and the edit never reached
        the live site. Used by review/repurpose stages so posts that
        predate any sheet-side tracking still work fully, not just
        partially."""
        query = '*[_type == "post"]{_id, title, "slug": slug.current, summary, _createdAt}'
        query_url = self._build_query_endpoint(query, perspective="published")
        try:
            response = self._make_request("GET", query_url, data=None, max_retries=2)
            response.raise_for_status()
            return response.json().get("result", []) or []
        except Exception as e:
            logger.warning(f"[SanityAdapter.list_posts] Failed to list posts: {e}")
            return []

    def _asset_ref_to_url(self, ref: str) -> Optional[str]:
        """Builds a Sanity CDN URL from an image asset `_ref` (standard
        format: 'image-<assetId>-<width>x<height>-<format>'), so a Portable
        Text image block can round-trip through Markdown as a real
        ![alt](url) the content pipeline's own markdown parser understands."""
        try:
            parts = ref.split("-")
            if len(parts) < 4 or parts[0] != "image":
                return None
            return f"https://cdn.sanity.io/images/{self.project_id}/{self.dataset}/{parts[1]}-{parts[2]}.{parts[3]}"
        except Exception:
            return None

    def _portable_text_to_markdown(self, blocks: List[Dict[str, Any]]) -> str:
        """Converts Sanity Portable Text blocks back to Markdown -- the
        reverse of _markdown_to_processed_blocks. Needed so edit_post can
        work on posts that predate any generated_posts sheet row (the sheet
        only has a Generated Content column for posts this pipeline itself
        wrote; posts published before that tracking existed, or edited
        directly in Studio, have none -- confirmed live, this silently
        blocked editing the exact post search_performance_review flagged).
        Doesn't need to be a lossless, general-purpose Portable Text
        renderer -- only accurate enough that post_editor_agent sees real
        structure to preserve; the result always goes back through the
        already-proven markdown_to_sanity_blocks on save, so an imperfectly
        rendered edge case degrades formatting fidelity, not data."""
        lines: List[str] = []
        prev_was_list_item = False
        for block in blocks:
            block_type = block.get("_type")
            if block_type == "image":
                ref = (block.get("asset") or {}).get("_ref", "")
                url = self._asset_ref_to_url(ref) if ref else None
                if not url:
                    # Un-uploaded image (asset.url form, pre-publish drafts)
                    url = (block.get("asset") or {}).get("url") or ""
                if url:
                    if lines:
                        lines.append("")
                    lines.append(f"![{block.get('alt', '')}]({url})")
                prev_was_list_item = False
                continue
            if block_type == "code":
                # Dedicated code object (matches the site's EditorialCodeBlock
                # and /raw route) back to a fenced block.
                if lines:
                    lines.append("")
                language = block.get("language") or ""
                lines.append(f"```{language}")
                lines.append(block.get("code") or "")
                lines.append("```")
                prev_was_list_item = False
                continue
            if block_type == "table":
                # Table object -> GFM pipe table (row 0 = header).
                if lines:
                    lines.append("")
                def _cell_text(cell):
                    parts = []
                    for child_block in cell.get("children") or []:
                        if child_block.get("_type") == "block":
                            for span in child_block.get("children", []):
                                parts.append(span.get("text", ""))
                        elif isinstance(child_block, dict):
                            parts.append(child_block.get("text", ""))
                    return "".join(parts).replace("|", "\\|").strip()
                rows = []
                for row in block.get("rows") or []:
                    rows.append([_cell_text(c) for c in row.get("cells") or []])
                if rows:
                    width = max(len(r) for r in rows)
                    rows = [r + [""] * (width - len(r)) for r in rows]
                    lines.append("| " + " | ".join(rows[0]) + " |")
                    lines.append("|" + "|".join([" --- "] * width) + "|")
                    for data_row in rows[1:]:
                        lines.append("| " + " | ".join(data_row) + " |")
                prev_was_list_item = False
                continue
            if block_type != "block":
                continue

            mark_defs = {md.get("_key"): md for md in (block.get("markDefs") or [])}
            text_parts = []
            for span in block.get("children", []):
                text = span.get("text", "")
                if not text:
                    continue
                marks = span.get("marks", []) or []
                link_href = None
                for mark in marks:
                    if mark in mark_defs and mark_defs[mark].get("_type") == "link":
                        link_href = mark_defs[mark].get("href", "")
                if "code" in marks:
                    text = f"`{text}`"
                if "em" in marks:
                    text = f"*{text}*"
                if "strong" in marks:
                    text = f"**{text}**"
                if "strike-through" in marks:
                    text = f"~~{text}~~"
                if "underline" in marks:
                    text = f"<u>{text}</u>"
                if "highlight" in marks:
                    text = f"=={text}=="
                if link_href:
                    text = f"[{text}]({link_href})"
                text_parts.append(text)
            inline_text = "".join(text_parts)
            if not inline_text.strip():
                continue

            style = block.get("style", "normal")
            list_item = block.get("listItem")
            is_list_item = bool(list_item)
            if is_list_item:
                level = block.get("level", 1) or 1
                indent = "  " * (level - 1)
                bullet = "- " if list_item == "bullet" else "1. "
                rendered = f"{indent}{bullet}{inline_text}"
            elif style in ("h1", "h2", "h3", "h4", "h5", "h6"):
                rendered = f"{'#' * int(style[1])} {inline_text}"
            elif style == "blockquote":
                rendered = f"> {inline_text}"
            else:
                rendered = inline_text

            if lines and not (is_list_item and prev_was_list_item):
                lines.append("")
            lines.append(rendered)
            prev_was_list_item = is_list_item

        return "\n".join(lines).strip()

    def get_post_content_markdown(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """Fetches a live post's title/summary/content/faqs by _id and
        renders content back to Markdown via _portable_text_to_markdown.
        Used by edit_post as a fallback when no generated_posts sheet row
        exists for the post (see that method's docstring)."""
        query = '*[_id == $id][0]{title, summary, content, faqs}'
        query_url = self._build_query_endpoint(query, {"id": doc_id})
        try:
            response = self._make_request("GET", query_url, data=None, max_retries=2)
            response.raise_for_status()
            doc = response.json().get("result")
            if not doc:
                return None
            faqs = [
                {"question": f.get("question", ""), "answer": f.get("answer", "")}
                for f in (doc.get("faqs") or [])
                if isinstance(f, dict)
            ]
            return {
                "title": doc.get("title", ""),
                "summary": doc.get("summary", ""),
                "faqs": faqs,
                "content_markdown": self._portable_text_to_markdown(doc.get("content") or []),
            }
        except Exception as e:
            logger.warning(f"[SanityAdapter.get_post_content_markdown] Failed for {doc_id}: {e}")
            return None

    def _current_revision(self, doc_id: str) -> Optional[str]:
        """The document's current `_rev` (drafts included), or None if it cannot be read - in which case
        the patch is sent without a revision guard rather than blocking the edit."""
        try:
            url = self._build_query_endpoint("*[_id == $id][0]{_rev}", {"id": doc_id})
            resp = self._make_request("GET", url, data=None, max_retries=2)
            resp.raise_for_status()
            result = resp.json().get("result") or {}
            return result.get("_rev") or None
        except Exception as e:  # noqa: BLE001
            logger.info(f"[SanityAdapter._current_revision] could not read revision of {doc_id}: {e}")
            return None

    def update_post_content(self, doc_id: str, content_markdown: str) -> Dict[str, Any]:
        """Patches an already-published post's body `content` field in
        place, identified by its actual Sanity _id (resolve via
        find_post_by_title first if you only have the title). Everything
        else about the document (title, slug, author, mainImage, categories,
        FAQs, summary) is left untouched; only the body content blocks are
        replaced. Used for targeted post-publish content edits requested by
        title, so a small wording/fact fix doesn't require regenerating and
        republishing the entire post."""
        content_blocks = self._markdown_to_processed_blocks(content_markdown)
        patch: Dict[str, Any] = {"id": doc_id, "set": {"content": content_blocks}}
        # Optimistic concurrency (ADP-06): patch against the revision we just read. If an editor changed
        # the document in Studio between our read and this write, Sanity answers 409 and we report it
        # instead of silently overwriting their edit with our (older) rendering.
        revision = self._current_revision(doc_id)
        if revision:
            patch["ifRevisionID"] = revision
        payload = {"mutations": [{"patch": patch}]}
        try:
            response = self._make_request("POST", f"/data/mutate/{self.dataset}", data=payload, max_retries=3)
            response.raise_for_status()
            return {"success": True, "document_id": doc_id}
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 409:
                msg = ("The document changed in Sanity while this edit was being prepared (revision "
                       "mismatch); nothing was overwritten. Re-read the post and apply the edit again.")
                logger.warning(f"[SanityAdapter.update_post_content] {msg}")
                return {"success": False, "error": msg, "conflict": True}
            try:
                error_details = e.response.json()
                error_msg = f"Patch failed (HTTP {e.response.status_code}): {error_details.get('error', error_details)}"
            except Exception:
                error_msg = f"Patch failed (HTTP {e.response.status_code}): {e}"
            logger.error(f"[SanityAdapter.update_post_content] {error_msg}")
            return {"success": False, "error": error_msg}
        except Exception as e:
            logger.error(f"[SanityAdapter.update_post_content] Unexpected error: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _existing_main_alt(self, slug: str) -> str:
        """The published document's current mainImage alt for this slug, or "" (best effort).

        Used to preserve a Studio/operator-authored alt when a republish carries no alt text
        (seo-pack C8: do not overwrite a real alt with a boilerplate fallback)."""
        if not slug:
            return ""
        query = '*[_type == "post" && slug.current == $slug][0]{"alt": mainImage.alt}'
        try:
            url = self._build_query_endpoint(query, {"slug": slug}, perspective=None)
            resp = self._make_request("GET", url, data=None, max_retries=1)
            resp.raise_for_status()
            result = (resp.json() or {}).get("result") or {}
            return str(result.get("alt") or "").strip()
        except Exception:  # noqa: BLE001 - preserving alt is best effort
            return ""

    def post_blog(self, title: str, summary: str, content: str, categories: List[str],
                  local_image_path: str, slug: str, alt_text: str, faqs: List[Dict[str, str]],
                  focus_keyphrase: str = "", seo_title: str = "",
                  seo_description: str = "", tldr: str = "",
                  secondary_keywords: Optional[List[str]] = None,
                  engine_article_id: Optional[Union[int, str]] = None) -> Dict[str, Any]:
        """
        Posts a blog post to Sanity CMS, correctly mapping fields to the 'post' schema, including FAQs.
        Uses the markdown_to_sanity_blocks parser for content.
        """
        from slugify import slugify

        print(f"DEBUG: Converting content of length {len(content)}")
        print(f"DEBUG: First 100 chars: {content[:100]}")
        
        # Assigned inside the try; the except handler reads it. An exception earlier in the try
        # (author lookup, category resolution) raised UnboundLocalError and hid the real error (plan ADP-06).
        full_url = f"{site_prefix()}{slug}"

        try:
            # 1. Use existing author from your project (configured via environment variables)
            # `or` rather than the two-arg .get() form: an unset GitHub Actions
            # secret resolves to an empty string, not an absent key, so the
            # two-arg form would silently pass "" through instead of falling
            # back to these defaults (see docs/fixes_and_improvements.md).
            author_id = os.environ.get("SANITY_DEFAULT_AUTHOR_ID") or "default-author-id"
            author_name = os.environ.get("SANITY_DEFAULT_AUTHOR_NAME") or "Admin"
            # Ensure the author exists (this will just verify it exists)
            self.ensure_document_exists("author", author_id, {"name": author_name})

            # 2. Upload Image - check if it's a URL or local path
            # Determine if image_path is a URL Sanity can fetch directly, or a local file
            image_asset_id = None
            image_url = None
            image_metadata: Optional[Dict[str, Any]] = None

            if local_image_path and local_image_path.startswith('http'):
                # It's a URL - check if it's from Pexel to use directly
                pexel_url = 'pexels' in local_image_path.lower()

                if pexel_url:
                    # For Pexel URLs, we'll let the main document creation process handle the URL
                    # since Sanity can handle direct external image URLs in the content
                    logger.info(f"Detected Pexel URL, will handle in main document: {local_image_path}")
                    # To use direct URLs, we'll need to pass the URL directly as the image_asset_id
                    # But since Sanity's image asset references need a proper asset ID, we still need to upload
                    # However, we can try to handle this by using Sanity's asset upload directly from URL
                    try:
                        # Use Sanity's direct asset upload from URL functionality
                        import tempfile
                        import requests
                        from urllib.parse import urlparse
                        
                        response = safe_get(local_image_path, timeout=30)
                        response.raise_for_status()
                        
                        # Clean the image URL by removing query parameters to avoid file system issues
                        parsed_url = urlparse(local_image_path)
                        clean_url = f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}"
                        
                        # Get file extension from cleaned URL or default to .jpg
                        ext = os.path.splitext(parsed_url.path)[1]
                        if not ext:
                            content_type = response.headers.get('content-type', 'image/jpeg')
                            if 'png' in content_type:
                                ext = '.png'
                            elif 'gif' in content_type:
                                ext = '.gif'
                            else:
                                ext = '.jpg'
                        
                        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
                            tmp.write(response.content)
                            temp_image_path = tmp.name
                        
                        # Upload to Sanity using the temporary file
                        image_upload_result = self.upload_image(temp_image_path, alt_text=alt_text)
                        os.unlink(temp_image_path)  # Clean up temp file
                        
                        if image_upload_result.get("success"):
                            image_asset_id = image_upload_result["asset_id"]
                            image_url = image_upload_result.get("url")
                            image_metadata = image_upload_result.get("metadata")
                        else:
                            return {
                                "status": "error",
                                "post_id": None,
                                "image_id": None,
                                "image_url": None,
                                "error": f"Failed to upload image from URL: {image_upload_result.get('error')}"
                            }
                    except Exception as e:
                        return {
                            "status": "error",
                            "post_id": None,
                            "image_id": None,
                            "image_url": None,
                            "error": f"Failed to handle image URL: {str(e)}"
                        }
                else:
                    # For other URLs (like HuggingFace temporary files), download and upload to Sanity
                    try:
                        import tempfile
                        import requests
                        response = safe_get(local_image_path, timeout=30)
                        response.raise_for_status()
                        
                        # Get file extension from URL or default to .jpg
                        ext = os.path.splitext(local_image_path)[1]
                        if not ext:
                            content_type = response.headers.get('content-type', 'image/jpeg')
                            if 'png' in content_type:
                                ext = '.png'
                            elif 'gif' in content_type:
                                ext = '.gif'
                            else:
                                ext = '.jpg'
                        
                        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
                            tmp.write(response.content)
                            temp_image_path = tmp.name
                        
                        # Upload to Sanity
                        image_upload_result = self.upload_image(temp_image_path, alt_text=alt_text)
                        os.unlink(temp_image_path)  # Clean up temp file
                        
                        if image_upload_result.get("success"):
                            image_asset_id = image_upload_result["asset_id"]
                            image_url = image_upload_result.get("url")
                            image_metadata = image_upload_result.get("metadata")
                        else:
                            return {
                                "status": "error",
                                "post_id": None,
                                "image_id": None,
                                "image_url": None,
                                "error": f"Failed to upload image from URL: {image_upload_result.get('error')}"                           }
                    except Exception as e:
                        return {
                            "status": "error",
                            "post_id": None,
                            "image_id": None,
                            "image_url": None,
                            "error": f"Failed to handle image URL: {str(e)}"
                        }
            else:
                # It's a local file path (or no image at all)
                # Normalize the image path
                normalized_image_path = os.path.normpath(local_image_path) if local_image_path else None

                if not normalized_image_path:
                    # Spec 5.9 ultimate fallback: featured image generation
                    # failed and stock must never substitute in the featured
                    # slot. Publish the post without a mainImage (the caller
                    # flags it in the sheet) instead of blocking the post.
                    logger.warning("No featured image provided; publishing without a mainImage.")
                    image_asset_id = None
                    image_url = None
                elif not os.path.exists(normalized_image_path):
                    # Check if file exists
                    return {
                        "status": "error",
                        "post_id": None,
                        "image_id": None,
                        "image_url": None,
                        "error": f"Image file not found at path: {normalized_image_path}. Current working directory: {os.getcwd()}"
                    }
                else:
                    # Use the normalized path
                    image_upload_result = self.upload_image(normalized_image_path, alt_text=alt_text)
                    if not image_upload_result.get("success"):
                        return {
                            "status": "error",
                            "post_id": None,
                            "image_id": None,
                            "image_url": None,
                            "error": f"Failed to upload image: {image_upload_result.get('error')}"
                        }

                    image_asset_id = image_upload_result["asset_id"]
                    image_url = image_upload_result.get("url")
                    image_metadata = image_upload_result.get("metadata")

            # 3-4. Prepare document content: Markdown -> Portable Text blocks,
            # with embedded images uploaded as real Sanity assets.
            content_blocks = self._markdown_to_processed_blocks(content)

            # 5. Prepare FAQs
            formatted_faqs = []
            if faqs: # Check if faqs list is provided and not empty
                for faq_item in faqs:
                    # Check if faq_item is a dict with the required keys
                    if isinstance(faq_item, dict) and "question" in faq_item and "answer" in faq_item:
                        # Wrap the FAQ item dict with _type: "object" as required by the schema
                        formatted_faq = {
                            "_key": str(uuid.uuid4()), 
                            "_type": "object", 
                            "question": faq_item["question"],
                            "answer": faq_item["answer"]
                        }
                        formatted_faqs.append(formatted_faq)
                    else:
                        logger.warning(f"Skipping invalid FAQ item: {faq_item}")
            if not formatted_faqs:
                logger.warning("No valid FAQs provided; setting empty array.")
                formatted_faqs = []

            # 6. Resolve Categories
            category_refs = self.resolve_categories_to_refs(categories)
            if not category_refs and categories:
                logger.warning("Failed to resolve any category references.")

            # 7. Construct Document Object
            full_url = f"{site_prefix()}{slug}"

            # Deterministic, slug-derived _id: create_document uses Sanity's
            # createIfNotExists mutation keyed on this, so publishing the same
            # slug twice (concurrent pipeline runs, an agent-level retry, a
            # network retry after the first request actually succeeded, or a
            # manual re-trigger after the sheet's Published flag failed to
            # write) is a no-op instead of a second live document. Confirmed
            # live: plain `create` with no client _id let every one of those
            # paths mint a fresh random-ID duplicate post on the site.
            doc_id = f"post-{slug}"
            # Draft mode (ADP-01): SANITY_PUBLISH_AS_DRAFT=1 writes `drafts.<id>` so an editor reviews the
            # post in Studio before it goes live. SANITY_REQUIRE_IMAGE=1 does the same automatically for a post
            # with no featured image - the schema requires mainImage, so a live doc without one is invalid in
            # Studio (the 2026-10-08 incident class) - instead of publishing it broken (ADP-14).
            as_draft = _truthy(os.environ.get("SANITY_PUBLISH_AS_DRAFT")) or (
                _truthy(os.environ.get("SANITY_REQUIRE_IMAGE")) and not image_asset_id)
            if as_draft:
                doc_id = f"drafts.{doc_id}"

            document = {
                "_type": "post",
                "_id": doc_id,
                "title": title,
                "summary": summary,
                "slug": {"_type": "slug", "current": slug},
                "author": {"_type": "reference", "_ref": author_id},
                "categories": category_refs,
                "content": content_blocks,
                "faqs": formatted_faqs
            }
            # SEO/AEO fields (schema: sdk/sanity/postType.ts). Every one is
            # optional so a caller that predates them can still publish --
            # but the engine writes them: without them a Sanity site has no
            # focus keyword, no separate SEO title/description, and no
            # machine-readable TL;DR, which is what a Yoast/RankMath-style
            # site expects. `summary` stays the generic meta description and
            # is also mirrored to `seoDescription` when a shorter, trimmed
            # one was computed.
            if focus_keyphrase:
                document["focusKeyword"] = focus_keyphrase
            if secondary_keywords:
                document["secondaryKeywords"] = list(secondary_keywords)
            if seo_title:
                document["seoTitle"] = seo_title
            if seo_description:
                document["seoDescription"] = seo_description
            if tldr:
                document["tldr"] = tldr
            # mainImage only when an asset was actually uploaded. A
            # `_ref: null` reference is invalid on publish, so the
            # no-image case (spec 5.9 flag) simply omits the field.
            if image_asset_id:
                main_alt = " ".join(str(alt_text or "").split()).strip()[:125]
                if not main_alt and isinstance(image_metadata, dict):
                    main_alt = str(image_metadata.get("alt_text") or "").strip()[:125]
                if not main_alt:
                    # Preserve a real alt already on the published doc instead of
                    # overwriting it with boilerplate on a refresh (seo-pack C8).
                    main_alt = self._existing_main_alt(slug)[:125]
                document["mainImage"] = {
                    "_type": "image",
                    "asset": {"_type": "reference", "_ref": image_asset_id},
                    "alt": main_alt or f"Image for {title}"
                }
            else:
                logger.warning(f"Document {doc_id} created without a mainImage (flagged no-image publish).")

            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            document["publishedAt"] = now_iso
            document["updatedAt"] = now_iso
            document["canonicalUrl"] = full_url
            if engine_article_id:
                document["engineArticleId"] = str(engine_article_id)
            document["contentHash"] = content_fingerprint(document)

            # 8. Create or update (idempotent, never a silent no-op on changed content)
            create_result = self.upsert_post_document(document)

            # Inside SanityAdapter.post_blog, after create_result = self.create_document(...)
            logger.debug(f"[SanityAdapter.post_blog] create_document returned: {create_result}")
            if not create_result.get("success"):
                logger.warning(f"[SanityAdapter.post_blog] create_document reported failure: {create_result.get('error')}")
                # ... handle error ...
            else:
                doc_id = create_result.get("document_id")
                logger.info(f"[SanityAdapter.post_blog] create_document reported success. Document ID: {doc_id}")
                if not doc_id or doc_id.startswith("unknown"): # Check for ambiguous success
                    logger.error(f"[SanityAdapter.post_blog] create_document success, but ID is invalid/unreliable: {doc_id}")
                    # Maybe return an error status here?
                    # return {"status": "error", "error": "Document ID could not be confirmed after creation."}

            # 9. Handle Result
            if not create_result.get("success"):
                return {
                    "status": "error",
                    "post_id": None,
                    "image_id": image_asset_id,
                    "image_url": image_url,
                    "post_url": full_url,
                    "error": f"Failed to create document in Sanity: {create_result.get('error')}"
                }

            post_id = create_result.get("document_id")
            if not post_id:
                logger.error(f"Document creation reported success but missing document ID. Full result: {create_result}")
                return {
                    "status": "error",
                    "post_id": None,
                    "image_id": image_asset_id,
                    "image_url": image_url,
                    "post_url": full_url,
                    "error": "Document creation succeeded but failed to retrieve document ID from response."
                }

            logger.info(f"Blog post '{title}' created successfully with ID: {post_id}")
            return {
                "status": "success",
                "post_id": post_id,
                "image_id": image_asset_id,
                "image_url": image_url,
                "image_metadata": image_metadata,
                "post_url": full_url,
                "message": f"Blog post created successfully with ID {post_id}."
            }

        except Exception as e:
            logger.error(f"Unexpected error in post_blog: {e}", exc_info=True)
            return {
                "status": "error",
                "post_id": None,
                "image_id": None,
                "image_url": None,
                "post_url": full_url,
                "error": f"An unexpected error occurred: {str(e)}"
            }