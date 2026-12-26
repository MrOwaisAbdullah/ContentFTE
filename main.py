from fastapi import FastAPI, HTTPException, Security, Depends, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader
from contextlib import asynccontextmanager
import logging
import os
from dotenv import load_dotenv

# Load environment variables before anything below (agent/tool construction
# at import time reads API keys from the environment).
load_dotenv()

from blog_agent.blog_agents import (
    brief_agent,
    content_evaluation_agent,
    content_generator_agent,
)
from typing import Any, Dict, Optional, Union
import asyncio
from blog_agent.research_agent import combined_research_workflow
from blog_agent.posting_agent import run_posting_workflow
from blog_agent.custom_runner import FallbackAgentRunner
from agents.run import set_default_agent_runner
from agents import set_tracing_disabled

# Phase 1 SDK REST API (§5.12) — thin routes over sdk.service.
from sdk.server import router as sdk_router
from sdk.auth import KeyAuthMiddleware, keys_equal
from sdk import service as sdk_service
from sdk.observability import RequestIdMiddleware, configure_logging
from sdk.monitoring import init_sentry
from sdk.errors import install as install_error_handler
# Phase 1 MCP (§5.13) — thin consumer of the same service, mounted on this
# FastAPI app (single-server architecture; API first, MCP second).
from mcp_server.server import mcp as contentfte_mcp

custom_runner = FallbackAgentRunner.shared()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # All inference goes through Gemini/OpenRouter/Cohere via custom clients,
    # never OpenAI's API, so tracing export (which requires an OpenAI key and
    # would send prompt/content data to OpenAI) is disabled.
    set_tracing_disabled(True)
    # Register the custom fallback runner as the default before any request
    # can trigger an agent run.
    set_default_agent_runner(custom_runner)

    # --- Phase 1 engine wiring (additive; model router untouched) ---
    # §5.1 Brand DNA: auto-load profile at system-prompt level for brief,
    # draft, and eval agents (never an optional parameter). Eval is exposed
    # to the generator via .as_tool(), which holds a live reference, so it
    # inherits the injected profile automatically.
    try:
        sdk_service.init()
        from lib import platform_settings
        platform_settings.apply(force=True)         # settings saved in the console (provider keys, limits)
        from lib.brand_dna import apply_brand_dna_for_site

        injected = apply_brand_dna_for_site(
            [brief_agent, content_generator_agent, content_evaluation_agent])
        if injected:
            logging.getLogger("contentfte").info(
                "Brand DNA injected into: %s", ", ".join(injected))
    except Exception as exc:  # startup must never die on DB/profile issues
        logging.getLogger("contentfte").warning("Brand DNA injection skipped: %s", exc)

    # CRITICAL: MCP session manager must run for the app's lifetime or the
    # /mcp endpoint 404s (mcp-builder lesson).
    # The per-site scheduler (automation levels chosen in the console). Off with SCHEDULER_INTERVAL_MINUTES=0.
    from lib import scheduler_loop
    scheduler_task = scheduler_loop.start()
    # Delivery retries, daily alerts and backups, for a single-container host. Off unless ENGINE_JOBS=1.
    from lib import jobs_loop
    job_tasks = jobs_loop.start() or []
    # Writing and search data asked for by the assistant server, which has no keys of its own.
    from lib import engine_jobs
    job_tasks.append(engine_jobs.start())
    try:
        async with contentfte_mcp.session_manager.run():
            yield
    finally:
        for task in job_tasks:
            task.cancel()
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutdown must not raise
                pass


def _docs_enabled() -> bool:
    """The interactive docs and /openapi.json list every route, parameter and model to anyone who can reach
    the engine. Off unless ENGINE_DOCS=1 (SEC-15); the typed clients and MCP do not need them."""
    return (os.environ.get("ENGINE_DOCS") or "").strip().lower() in ("1", "true", "yes", "on")


configure_logging()
init_sentry()          # no-op unless SENTRY_DSN is set and sentry-sdk is installed
_docs = _docs_enabled()
app = FastAPI(lifespan=lifespan,
              docs_url="/docs" if _docs else None,
              redoc_url="/redoc" if _docs else None,
              openapi_url="/openapi.json" if _docs else None)
app.add_middleware(RequestIdMiddleware)
install_error_handler(app)
app.include_router(sdk_router)

# --- CORS: the SDK's primary consumers are browser apps (React/Next/Astro),
# so /sdk/v1 needs preflight (X-Site-Key + Idempotency-Key are non-simple
# headers). Auth is header-based, never cookies, so open origins are safe
# from CSRF; tighten with SDK_CORS_ORIGINS (comma-separated) if desired.
# In shared (multi-tenant) mode the default is NO cross-origin access: a wildcard lets any web page a tenant's
# user visits probe the platform API with whatever key that page was given. Set SDK_CORS_ORIGINS explicitly.
from lib.site_env import is_shared_mode as _is_shared_mode

_sdk_cors_origins = [o.strip() for o in
                     os.environ.get("SDK_CORS_ORIGINS", "" if _is_shared_mode() else "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_sdk_cors_origins,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Idempotency-Key"],
    max_age=600,
)

# MCP mounted at /mcp (streamable_http_path="/" was set at FastMCP init).
# POST /mcp (no trailing slash) 307s to /mcp/ — normal, harmless.
# Fronted by the same key check as /sdk/v1 (X-Site-Key or Authorization: Bearer):
# without it anyone who could reach the engine could run every MCP tool (plan SEC-01).
app.mount("/mcp", KeyAuthMiddleware(contentfte_mcp.streamable_http_app()), name="mcp")

# Define API key header
API_KEY_NAME = "Authorization"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

# --- Dependency for API Key Verification ---
EXPECTED_API_KEY = os.environ.get("API_KEY") # Get the key from environment variables

async def verify_api_key(api_key: str = Depends(api_key_header)):
    """
    Verifies the API key provided in the Authorization header.
    Expected format: "Bearer <your_api_key>"
    """
    if not EXPECTED_API_KEY:
        raise HTTPException(status_code=500, detail="Server misconfiguration: API_KEY is not set")
    if not api_key:
        raise HTTPException(status_code=401, detail="Authorization header is missing")
    if not api_key.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authorization header must start with 'Bearer '")
    token = api_key[len("Bearer "):] # Extract the token part
    if not keys_equal(token, EXPECTED_API_KEY):  # constant-time (plan SEC-02)
        raise HTTPException(status_code=401, detail="Invalid API key")
    return api_key # Return the key or just indicate success


# --- Helper Function ---
def serialize_result(result: Any) -> Dict[str, Any]:
    """Attempts to serialize the agent run result into a dictionary."""
    try:
        # If it's a string, return it directly
        if isinstance(result, str):
            return {"final_output": result}
        
        # If it has a dict method, use that
        if hasattr(result, "dict") and callable(getattr(result, "dict")):
            return result.dict()
        
        # If it has __dict__, try to serialize its attributes
        if hasattr(result, "__dict__"):
            result_dict = {}
            for key, value in vars(result).items():
                try:
                    # Try to serialize the value
                    if isinstance(value, (str, int, float, bool, type(None))):
                        result_dict[key] = value
                    elif isinstance(value, (list, dict)):
                        # For lists and dicts, try to serialize them
                        result_dict[key] = value
                    else:
                        # For complex objects, convert to string
                        result_dict[key] = str(value)
                except:
                    # If we can't serialize, convert to string
                    result_dict[key] = f"<Non-serializable: {type(value).__name__}>"
            return result_dict
        
        # Handle basic types
        elif isinstance(result, (int, float, bool, type(None))):
            return {"final_output": result}
        elif isinstance(result, list):
            # Try to serialize list items
            serialized_list = []
            for item in result:
                try:
                    if isinstance(item, (str, int, float, bool, type(None))):
                        serialized_list.append(item)
                    else:
                        serialized_list.append(str(item))
                except:
                    serialized_list.append(f"<Non-serializable: {type(item).__name__}>")
            return {"final_output": serialized_list}
        elif isinstance(result, dict):
            # Try to serialize dict values
            serialized_dict = {}
            for key, value in result.items():
                try:
                    if isinstance(value, (str, int, float, bool, type(None))):
                        serialized_dict[key] = value
                    elif isinstance(value, (list, dict)):
                        serialized_dict[key] = value
                    else:
                        serialized_dict[key] = str(value)
                except:
                    serialized_dict[key] = f"<Non-serializable: {type(value).__name__}>"
            return {"final_output": serialized_dict}
        
        # Fallback: convert to string
        else:
            return {"final_output": str(result)}
            
    except Exception as e:
        # If any error occurs during serialization, return a safe representation
        return {"final_output": f"Result could not be serialized: {str(e)}", "error": str(e)}

# --- Endpoints ---

# Root endpoint
@app.get("/")
async def root():
    return {"message": "Welcome to the SEO Blog Agent API"}

@app.get("/health")
async def health():
    """Liveness: the process is up. Use /ready to know whether it can serve requests."""
    return {"status": "OK", "message": "The server is healthy"}


@app.get("/ready")
def ready():
    """Readiness (plan ENG-21): 200 only when the database answers and requests can be authenticated;
    503 otherwise, with the reason. Unauthenticated on purpose (orchestrators call it) and secret-free."""
    from fastapi.responses import JSONResponse
    from sdk.health import readiness
    result = readiness()
    return JSONResponse(result, status_code=200 if result["ready"] else 503)


@app.post("/wake", status_code=202)
async def wake():
    """Rings the engine's bell: "look for work now" (lib/engine_jobs.py). Open on purpose, like /ready: it takes nothing,
    answers the same to everyone, and a ring with no work waiting costs one small query, at most every few seconds."""
    from lib import engine_jobs
    from lib.limits import check_rate
    if not check_rate("engine:wake", 20):
        engine_jobs.ring()
    return {"ok": True}

# --- Constants for fallback runner ---
MAX_RETRIES = 10 # Adjust as needed based on agent complexity
MAX_TURNS = 30 # Adjust as needed based on agent complexity


@app.get("/research")
async def research_topic(api_key: str = Security(verify_api_key)):
    """
    Executes the Researcher Agent with a given query using fallbacks.
    Expects a JSON body like: {"input_query": "Latest trends in AI marketing"}
    """
    try:
        # Use the global custom runner instance
        result = await combined_research_workflow(
            LLM_MODELS=custom_runner.LLM_MODELS, 
            is_model_available=custom_runner.is_model_available, 
            get_model_by_name=custom_runner.get_model_by_name, 
            increment_usage=custom_runner.increment_usage, 
            MAX_TURNS=15
        )
        
        # Extract a simple success message instead of trying to serialize the full result
        success_message = "Research completed successfully and data added to research_data worksheet."
        if isinstance(result, dict) and "error" in result:
            success_message = f"Research completed with issues: {result['error']}"
        elif hasattr(result, 'final_output'):
            output = str(result.final_output)
            if output.strip():  # If there's actual content
                success_message = output
            else:
                success_message = "Research completed, but no new data was added. This may be because there are no available keywords in the ContentSpark_Keywords worksheet."
        elif isinstance(result, str):
            if result.strip():  # If there's actual content
                success_message = result
            else:
                success_message = "Research completed, but no new data was added. This may be because there are no available keywords in the ContentSpark_Keywords worksheet."
        else:
            # For other types of results, try to extract meaningful information
            result_str = str(result)
            if "error" in result_str.lower():
                success_message = f"Research completed with issues: {result_str}"
            elif result_str.strip():
                success_message = result_str
            else:
                success_message = "Research completed, but no new data was added. This may be because there are no available keywords in the ContentSpark_Keywords worksheet."
            
        return {"status": "success", "message": success_message}
    except Exception as e:
        print(f"Error in /research: {e}")
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {str(e)}")


@app.get("/generate_brief")
async def generate_brief(api_key: str = Security(verify_api_key)):
    """
    Executes the Content brief Generator Agent with a given research findings using fallbacks.
    Expects a JSON body like: {"input_brief": "Write a blog post about..."}
    Or {"input_brief": { "keyword": "...", "outline": "...", ...}}
    """

    agent_input = f"Generate content brief based on the first available research findings that is not generated yet from the research_data worksheet."

    try:
        # Use the global custom runner instance
        result = await custom_runner.run_with_fallback(
            brief_agent,
            agent_input,
            max_turns=MAX_TURNS
        )
        
        # Extract a simple success message
        success_message = "Content brief generation completed successfully."
        if hasattr(result, 'final_output'):
            output = str(result.final_output)
            # Check if there's an error message in the output
            if "error" in output.lower() or "no ungenerated rows found" in output.lower():
                success_message = f"Content brief generation completed with issues: {output}"
            elif output.strip():  # If there's actual content
                success_message = output
            else:
                success_message = "Content brief generation completed, but no new briefs were created. This may be because there are no available research findings in the research_data worksheet that haven't been generated yet."
        elif isinstance(result, str):
            if "error" in result.lower() or "no ungenerated rows found" in result.lower():
                success_message = f"Content brief generation completed with issues: {result}"
            elif result.strip():  # If there's actual content
                success_message = result
            else:
                success_message = "Content brief generation completed, but no new briefs were created. This may be because there are no available research findings in the research_data worksheet that haven't been generated yet."
        else:
            # For other types of results, try to extract meaningful information
            result_str = str(result)
            if "error" in result_str.lower():
                success_message = f"Content brief generation completed with issues: {result_str}"
            elif result_str.strip():
                success_message = result_str
            else:
                success_message = "Content brief generation completed, but no new briefs were created. This may be because there are no available research findings in the research_data worksheet that haven't been generated yet."
            
        return {"status": "success", "message": success_message}
    except Exception as e:
        print(f"Error in /generate_brief: {e}")
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {str(e)}")


@app.get("/generate_content")
async def generate_content(api_key: str = Security(verify_api_key)):
    """
    Executes the Content Generator Agent with a given brief using fallbacks.
    Expects a JSON body like: {"input_brief": "Write a blog post about..."}
    Or {"input_brief": { "keyword": "...", "outline": "...", ...}}
    """

    # You might want a more structured prompt based on the dict keys
    agent_input = f"Generate content based on the first available brief that is not generated yet from the content_briefs worksheet and add it to the generated_posts worksheet."

    try:
        # Use the global custom runner instance
        result = await custom_runner.run_with_fallback(
            content_generator_agent,
            agent_input, # Use the processed input
            max_turns=MAX_TURNS
        )
        
        # Extract a simple success message
        success_message = "Content generation completed successfully."
        if hasattr(result, 'final_output'):
            output = str(result.final_output)
            # Check if there's an error message in the output
            if "error" in output.lower() or "no ungenerated briefs found" in output.lower():
                success_message = f"Content generation completed with issues: {output}"
            elif output.strip():  # If there's actual content
                success_message = output
            else:
                success_message = "Content generation completed, but no new content was created. This may be because there are no available briefs in the content_briefs worksheet that haven't been generated yet."
        elif isinstance(result, str):
            if "error" in result.lower() or "no ungenerated briefs found" in result.lower():
                success_message = f"Content generation completed with issues: {result}"
            elif result.strip():  # If there's actual content
                success_message = result
            else:
                success_message = "Content generation completed, but no new content was created. This may be because there are no available briefs in the content_briefs worksheet that haven't been generated yet."
        elif isinstance(result, dict):
            # Check if it's a valid response from the agent with content
            if result.get("status") == "success" and ("Generated Content" in result or "Title" in result):
                success_message = "Content generation completed successfully."
            elif "error" in str(result).lower() or "no ungenerated briefs found" in str(result).lower():
                success_message = f"Content generation completed with issues: {str(result)}"
            else:
                # Check if the agent performed its functions but didn't return proper JSON
                # This could happen if the agent got to tool usage but didn't complete the workflow
                success_message = str(result)
        else:
            # For other types of results, try to extract meaningful information
            result_str = str(result)
            if "error" in result_str.lower():
                success_message = f"Content generation completed with issues: {result_str}"
            elif result_str.strip():
                success_message = result_str
            else:
                success_message = "Content generation completed, but no new content was created. This may be because there are no available briefs in the content_briefs worksheet that haven't been generated yet."
            
        return {"status": "success", "message": success_message}
    except Exception as e:
        print(f"Error in /generate_content: {e}")
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {str(e)}")

# --- Imports for image agents ---
from blog_agent.image_agent import run_image_selection_workflow, run_contextual_image_insertion_workflow

@app.get("/post_content")
async def post_content(api_key: str = Security(verify_api_key)):
    """
    Executes the Posting Agent using fallbacks.
    This endpoint triggers the posting workflow which:
    1. Gets the next approved, unpublished post from the Google Sheet
    2. Runs the Preparation Agent to prepare the post data
    3. Invokes the contextual image insertion agent to add relevant images
    4. Runs the posting agent to publish the post to Sanity CMS
    5. Updates the Google Sheet to mark the post as published
    """
    try:
        result = await run_posting_workflow()
        
        # Extract a simple success message
        if isinstance(result, dict):
            if result.get("status") == "no_posts_found":
                success_message = "No approved posts found ready for publishing. Please approve a post in the generated_posts worksheet and set Published to 'No'."
            elif result.get("status") == "error":
                success_message = f"Error during posting: {result.get('error', 'Unknown error')}"
            else:
                success_message = str(result.get("data", "Content posting process completed."))
        elif hasattr(result, 'final_output'):
            success_message = str(result.final_output)
        elif isinstance(result, str):
            success_message = result
        else:
            success_message = "Content posting process completed."
            
        return {"status": "success", "message": success_message}
    except Exception as e:
        print(f"Error in /post_content: {e}")
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {str(e)}")

# --- Comprehensive workflow endpoint -----------------------------------------------------------
# It used to import a function that does not exist before its `try`, so every
# call returned 500 (PIPE-08). It is now a thin sequencer over the four stage endpoints above, so there
# is exactly one implementation of each stage.
from typing import Literal

_WORKFLOW_STAGES = {
    "research": ("research", lambda: research_topic(api_key="")),
    "brief": ("brief", lambda: generate_brief(api_key="")),
    "content": ("content", lambda: generate_content(api_key="")),
    "posting": ("posting", lambda: post_content(api_key="")),
}
_WORKFLOW_ORDER = ("research", "brief", "content", "posting")


def _stage_had_issues(message: str) -> bool:
    low = (message or "").lower()
    return any(m in low for m in ("with issues", "no new", "no approved posts", "error during posting"))


@app.post("/run_workflow")
async def run_comprehensive_workflow(
    workflow_type: Literal["research", "brief", "content", "posting", "full"] = Body(..., embed=True, description="Type of workflow to run"),
    api_key: str = Security(verify_api_key)
):
    """Run one stage, or `full` = research -> brief -> content -> posting.

    `full` stops at the first stage that reports an issue or produced nothing, so a stage with nothing to
    do does not feed an empty result into the next one. Each stage's own fallback/retry logic applies."""
    stages = _WORKFLOW_ORDER if workflow_type == "full" else (workflow_type,)
    completed: list = []
    details: Dict[str, Any] = {}
    try:
        for name in stages:
            _, call = _WORKFLOW_STAGES[name]
            out = await call()
            message = out.get("message", "") if isinstance(out, dict) else str(out)
            completed.append(name)
            details[name] = message
            if workflow_type == "full" and _stage_had_issues(message):
                break
        return {
            "status": "success",
            "workflows_completed": completed,
            "details": details,
            "stopped_early": workflow_type == "full" and len(completed) < len(stages),
            "message": f"Workflow '{workflow_type}' completed with steps: {', '.join(completed)}",
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in /run_workflow: {e}")
        raise HTTPException(status_code=500, detail=f"Workflow execution failed: {str(e)}")
