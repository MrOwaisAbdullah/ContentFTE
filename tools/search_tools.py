import os
import logging
from datetime import datetime, timedelta
from tavily import AsyncTavilyClient
from agents import function_tool
from typing import List, Optional, Dict, Any, Union
import requests
from lib.safe_fetch import safe_get
from tools import url_guard
from bs4 import BeautifulSoup

# Tavily client. It used to be built at import time and RAISED when TAVILY_API_KEY was unset, so any
# stage that merely imported this module (e.g. `post`, which never searches) crashed without the key
# (plan PIPE-17). It is now created on first use; each tool already catches errors and returns an
# {"error": ...} dict, so a missing key degrades that one call instead of killing the run.
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")


class _LazyTavily:
    """Looks like AsyncTavilyClient (`.search/.extract/.crawl`) but connects on first attribute use.
    Async client so Tavily calls don't block the event loop of the async FastAPI/Agents SDK app."""

    def __init__(self) -> None:
        self._client = None
        self._key = ""

    def _get(self):
        # The key can differ per engine, so the client is cached per key rather than once.
        from lib import services
        key = services.get("TAVILY_API_KEY")
        if not key:
            raise ValueError("TAVILY_API_KEY environment variable not set.")
        if self._client is None or self._key != key:
            self._client, self._key = AsyncTavilyClient(key), key
        return self._client

    def __getattr__(self, name):
        return getattr(self._get(), name)


tavily_client = _LazyTavily()

# --- Tool Functions ---
@function_tool
async def tavily_search_tool(query: str, max_results: int = 5, topic: str = "general", search_depth: str = "basic", time_range: str = "") -> Dict[str, Any]:
    """
    Execute a Tavily search query and return structured results.

    Args:
        query (str): The search query.
        max_results (int, optional): Maximum number of results to return. Defaults to 5.
        topic (str, optional): The search topic ('general', 'news'). Defaults to "general".
        search_depth (str, optional): Depth of the search ('basic', 'advanced'). Defaults to "basic".
        time_range (str, optional): Recency window — 'day', 'week', or 'month'.
            Empty string (default) searches all time. Use 'month' for the
            discourse appendix (real user questions from the last 30 days).

    Returns:
        Dict[str, Any]: A dictionary containing the query, results (list of dicts with url, title, content, score), and response_time.
                        Returns a dict with an 'error' key if an exception occurs.
    """
    try:
        from lib.tavily_meter import meter
        status = meter()
        if not status.get("allowed"):
            return {"error": "Tavily budget exhausted for this site this month — "
                             "pause and flag; do not publish under-researched content.",
                    "paused": True, **status}
        kwargs: Dict[str, Any] = dict(
            max_results=max_results,
            topic=topic,
            search_depth=search_depth,
        )
        if time_range:
            kwargs["time_range"] = time_range
        response = await tavily_client.search(query, **kwargs)
        url_guard.remember_results(r.get("url", "") for r in response.get("results", []))
        return {
            "query": response.get("query", query),
            "results": [
                {
                    "url": result["url"],
                    "title": result.get("title", ""),
                    "content": result.get("content", ""),
                    "score": result.get("score", 0.0)
                }
                for result in response.get("results", [])
            ],
            "response_time": response.get("response_time")
        }
    except Exception as e:
        return {"error": str(e), "results": [], "response_time": None}

@function_tool
async def tavily_extract_tool(urls: List[str], include_images: bool = False) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Extract content from a list of URLs using Tavily Extract API.

    Args:
        urls (List[str]): List of URLs to extract content from.
        include_images (bool, optional): Whether to include images in the extracted content. Default is False.

    Returns:
        Union[List[Dict[str, Any]], Dict[str, Any]]: A list of dictionaries containing url and content for each URL,
                                                     or a dict with an 'error' key if an exception occurs.
    """
    urls = list(urls or [])[:url_guard.MAX_EXTRACT_URLS]
    for u in urls:
        refusal = url_guard.check_model_url(u)
        if refusal:
            return {"error": f"Refused to extract '{u[:80]}': {refusal}", "results": []}
    try:
        from lib.tavily_meter import meter
        status = meter(n=max(1, len(urls)))
        if not status.get("allowed"):
            return {"error": "Tavily budget exhausted for this site this month — "
                             "pause and flag.", "paused": True, **status}
        response = await tavily_client.extract(urls=urls, include_images=include_images)

        # tavily-python 0.7.x always returns a dict:
        # {"results": [{"url", "raw_content", "images", "favicon"}], "failed_results": [...], ...}
        if isinstance(response, dict):
            results = response.get("results", [])
        elif isinstance(response, list):
            results = response
        else:
            return {"error": f"Unexpected response format: {type(response).__name__}", "results": []}

        return [
            {
                "url": result.get("url", ""),
                "title": result.get("title", ""),
                "content": result.get("raw_content", result.get("content", "")),
                "images": result.get("images", []) if include_images else []
            }
            for result in results
        ]
    except Exception as e:
        return {"error": str(e), "results": []}

@function_tool
async def tavily_crawl_tool(start_url: str, max_depth: int = 2, limit: int = 10, instructions: Optional[str] = None) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Crawl a website starting from a given URL using Tavily Crawl API.

    Args:
        start_url (str): The starting URL for the crawl.
        max_depth (int, optional): The maximum depth to crawl. Defaults to 2.
        limit (int, optional): The maximum number of pages to crawl. Defaults to 10.
        instructions (str, optional): Specific instructions for the crawler. Defaults to None.

    Returns:
        Union[List[Dict[str, Any]], Dict[str, Any]]: A list of dictionaries containing url and raw_content for each crawled page,
                                                     or a dict with an 'error' key if an exception occurs.
    """
    refusal = url_guard.check_model_url(start_url)
    if refusal:
        return {"error": f"Refused to crawl '{(start_url or '')[:80]}': {refusal}", "results": []}
    max_depth, limit = url_guard.clamp_crawl(max_depth, limit)       # the model chose these numbers
    try:
        from lib.tavily_meter import meter
        status = meter(n=url_guard.crawl_cost(limit))
        if not status.get("allowed"):
            return {"error": "Tavily budget exhausted for this site this month — "
                             "pause and flag.", "paused": True, **status}
        response = await tavily_client.crawl(
            url=start_url,
            max_depth=max_depth,
            limit=limit,
            instructions=instructions
        )
        return [
            {
                "url": result.get("url", ""),
                "raw_content": result.get("raw_content", "")
            }
            for result in (response.get("results", []) if isinstance(response, dict) else [])
        ]
    except Exception as e:
        return {"error": str(e), "results": []}

@function_tool
def fetch_url_title(url: str) -> str:
    """
    Fetch the title of a webpage for fact-checking or display.

    Args:
        url (str): The URL of the webpage.

    Returns:
        str: The title of the webpage, or the URL itself if the title cannot be fetched.
    """
    refusal = url_guard.check_model_url(url)
    if refusal or not url_guard.allow_title_fetch():
        return url      # callers treat "the URL itself" as "title unavailable"
    try:
        # `url` is chosen by the model (and may come from untrusted pages): fetch it safely, capped at 2 MB.
        response = safe_get(url, timeout=5, max_bytes=2 * 1024 * 1024)
        response.raise_for_status() # Raise an exception for bad status codes
        soup = BeautifulSoup(response.text, "html.parser")
        return soup.title.string.strip() if soup.title and soup.title.string else url
    except Exception:
        return url # Return URL if title fetching fails


@function_tool
def x_search_tool(keyword: str):
    """Searches recent posts (past 7 days) on X for trending topics.
    
    Args:
        keyword (str): The keyword to search for.
    """
    try:
        bearer_token = os.environ.get("X_API_BEARER_TOKEN")
        if not bearer_token:
            logging.error("X_API_BEARER_TOKEN is not set")
            return {"error": "X_API_BEARER_TOKEN is not set"}

        headers = {
            "Authorization": f"Bearer {bearer_token}"
        }

        # Calculate 'since' date (7 days ago)
        seven_days_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        params = {
            "query": f"{keyword} lang:en since:{seven_days_ago}",
            "max_results": 10
        }

        url = "https://api.twitter.com/2/tweets/search/recent"
        logging.info(f"Querying X with: {params}")
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()

        data = response.json()
        if "errors" in data:
            logging.error(f"API error: {data['errors'][0]['message']}")
            return {"error": data["errors"][0]["message"]}
        posts = data.get("data", [])
        logging.info(f"Found {len(posts)} posts")
        return [post.get("text", "") for post in posts]
    except requests.exceptions.RequestException as e:
        logging.error(f"Request failed: {str(e)}")
        return {"error": f"Request failed: {str(e)}"}

@function_tool
def web_search_tool(keyword: str):
    """Searches web content (past 30 days) for trending topics.

        Args:
        keyword (str): The keyword to search for.
    """
    try:
        params = {"q": f"trending topics {keyword}", "api_key": os.environ["SERPAPI_KEY"], "num": 5, "tbs": "qdr:m"}
        response = requests.get("https://serpapi.com/search", params=params)
        response.raise_for_status()
        return [result['title'] for result in response.json().get('organic_results', [])]
    except Exception as e:
        return {"error": f"Web search failed: {str(e)}"}