try:
    from agents import RunResult, RunHooks
    from agents.models.interface import Model
    from agents.exceptions import ModelBehaviorError, MaxTurnsExceeded
    from agents.run import AgentRunner
    from agents import RunConfig
except ImportError:
    # Create dummy classes to allow the application to run
    # This is a workaround for the missing 'agents' module
    class RunResult:
        pass
    class RunHooks:
        pass
    class Model:
        pass
    class ModelBehaviorError(Exception):
        pass
    class MaxTurnsExceeded(Exception):
        pass
    class RunConfig:
        def __init__(self, **kwargs):
            pass
    class AgentRunner:
        async def run(self, *args, **kwargs):
            print("Warning: 'agents' module not found. Using dummy AgentRunner.")
            raise NotImplementedError("AgentRunner is not implemented")

from typing import Any, Dict, List, Optional, Union
import asyncio
import os
import logging
from datetime import datetime, timedelta, timezone

try:  # Gemini/Google free-tier daily quotas reset at midnight Pacific time, not at local midnight (PIPE-13).
    from zoneinfo import ZoneInfo
    _QUOTA_TZ = ZoneInfo("America/Los_Angeles")
except Exception:  # noqa: BLE001 - no tz database: PST is close enough to never over-spend by a whole day
    _QUOTA_TZ = timezone(timedelta(hours=-8))


def quota_day(now: "datetime | None" = None) -> str:
    """The provider quota day (YYYY-MM-DD in Pacific time) that `now` (default: the current moment) falls in."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.astimezone()                     # a naive value is local time
    return now.astimezone(_QUOTA_TZ).strftime("%Y-%m-%d")


def _usage_row_quota_day(ts: str) -> str:
    """Quota day of a usage-log timestamp ("YYYY-MM-DD HH:MM:SS UTC"); "" when it can't be parsed."""
    text = str(ts or "").strip()
    try:
        dt = datetime.strptime(text.replace(" UTC", "")[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return quota_day(dt.replace(tzinfo=timezone.utc))

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# OpenRouter FREE tier -- THE list to edit when the free catalogue changes.
#
# Deliberately NOT the `openrouter/free` auto-router: it resolves to "whatever
# free model is currently available", which made the fallback chain
# non-deterministic (the same run could land on a 2.6B model one day and a 550B
# the next) and left quota unaccountable.
#
# TO ADD OR REMOVE A FREE MODEL, EDIT THIS TUPLE ONLY. Everything downstream --
# the LLM_MODELS entries, the shared-quota group, the per-model RPM/RPD tables
# and the availability check -- is derived from it, so no other line needs to
# change and the quota bookkeeping can never drift out of sync.
#
# Quota: OpenRouter's free tier is ONE SHARED allowance across every `:free`
# model (50 requests/day, 20 RPM, account-level), NOT a per-model allowance.
# Enforced as a sum in is_model_available -- see SHARED_QUOTA_GROUPS.
#
# Verify before adding: GET https://openrouter.ai/api/v1/models and confirm the
# id exists and pricing.prompt/completion are both "0".
OPENROUTER_FREE_MODELS = (
    "inclusionai/ling-3.1-flash",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "thinkingmachines/inkling:free",
)
OPENROUTER_FREE_SHARED_RPD = 50
OPENROUTER_FREE_RPM = 20
_OPENROUTER_FREE_GROUP = "openrouter-free"


def _openrouter_free_entries() -> List[Dict[str, str]]:
    """Fleet entries for OPENROUTER_FREE_MODELS. The model id doubles as the
    internal name, which is what the usage sheet logs and what quota tracking
    keys on."""
    return [
        {"name": model_id, "model": model_id, "provider": "openrouter"}
        for model_id in OPENROUTER_FREE_MODELS
    ]


def _openrouter_free_shared_quota() -> Dict[str, Dict[str, Any]]:
    """Shared-quota groups derived from OPENROUTER_FREE_MODELS: group name ->
    {members, limit}. One group holds every free model, so the allowance is
    counted once across all of them."""
    return {
        _OPENROUTER_FREE_GROUP: {
            "members": [e["name"] for e in _openrouter_free_entries()],
            "rpd": OPENROUTER_FREE_SHARED_RPD,
        }
    }


# Custom runner that extends AgentRunner and adds fallback logic
def router_disabled_models(path: Optional[str] = None) -> set:
    """Model ids listed under `disabled:` in router.yaml (the gemini-free-router config), so the runner's
    fleet follows the router's instead of being a second hand-kept list. A tiny reader on purpose: it needs
    no YAML dependency, only understands the flat `disabled:
  - model` shape, and returns an empty set if
    the file is missing or odd (then nothing is filtered - the old behaviour)."""
    import pathlib
    cfg = pathlib.Path(path) if path else pathlib.Path(__file__).resolve().parents[1] / "router.yaml"
    try:
        lines = cfg.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    out, active = set(), False
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith((" ", "	")):
            active = raw.strip() == "disabled:"
            continue
        item = raw.strip()
        if active and item.startswith("- "):
            out.add(item[2:].split("#", 1)[0].strip().strip("'\""))
    return out


# id() of the agent whose run is currently being driven by FallbackAgentRunner._execute_agent_run (see `run`).
import contextvars as _contextvars

_DRIVING_AGENT: "_contextvars.ContextVar[int]" = _contextvars.ContextVar("cfte_driving_agent", default=0)


# The budget of the run in progress: {"runner", "calls", "started"}. In a context variable, so two articles being
# written at once each have their own, and nested agents share the one of the run that called them.
_RUN_BUDGET: "_contextvars.ContextVar[Optional[dict]]" = _contextvars.ContextVar("cfte_run_budget", default=None)


from lib import run_state  # noqa: E402


def _provider_key(name: str) -> str:
    """The provider key, read when a client is BUILT. A missing key used to raise KeyError while the
    module-level agents were constructed, so merely importing blog_agents (a test, the console, a tool
    that never calls an LLM) died with an unhelpful KeyError (PIPE-17). Now import succeeds and the
    first real call fails with the key's name in the provider's 401."""
    from lib import services
    val = services.get(name)
    if not val:
        logging.getLogger(__name__).warning("%s is not set - calls to this provider will fail with 401", name)
        return f"missing-{name}"
    return val


def router_owns_quota(provider: str) -> bool:
    """PIPE-13: with GFR_BASE_URL set, every Gemini call goes through gemini-free-router, which keeps its own
    per-model RPM/RPD windows (and learns from 429s). A second set of books here only drifted from the router's
    and refused calls the router would have queued, so for router-served models the runner keeps nothing but
    its circuit breaker (`provider_unavailable_until`). GFR_RUNNER_QUOTA=1 restores the double-check."""
    if provider != "gemini":
        return False
    from lib import ai_provider
    if not ai_provider.gemini_base_url():          # this site's own router, else the engine's GFR_BASE_URL
        return False
    return (os.environ.get("GFR_RUNNER_QUOTA") or "").strip().lower() not in ("1", "on", "true", "yes")


def rpd_safety_margin(limit: int) -> int:
    """Head-room kept below a daily limit: 10% of it, at least 1 and at most 5 (QUOTA_SAFETY_MARGIN overrides).
    The old flat 5 turned a 20-request day into 15 - a quarter of the allowance never used (PIPE-13)."""
    raw = (os.environ.get("QUOTA_SAFETY_MARGIN") or "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    if limit <= 0:
        return 0
    return max(1, min(5, limit // 10))


# One model answer. The client default is 10 minutes with 2 retries, so a single silent provider could hold a run for
# half an hour before the next model was tried.
MODEL_TIMEOUT_S = float(os.environ.get("MODEL_TIMEOUT_SECONDS") or "240")
MODEL_CLIENT_OPTIONS = {"timeout": MODEL_TIMEOUT_S, "max_retries": 1}


class RunBudgetExceeded(RuntimeError):
    """A single run spent more model calls or wall-clock time than its budget (PIPE-14)."""


class FallbackAgentRunner(AgentRunner):
    _shared_instance = None

    # Run-level budget. Retries x models x revision loops multiply: a stuck run could make hundreds of model
    # calls before the 30-minute Actions timeout killed it, on free tiers that other runs share. Generous
    # defaults (a healthy run uses a few dozen calls); 0 disables a limit.
    RUN_MAX_MODEL_CALLS = int(os.environ.get("RUN_MAX_MODEL_CALLS") or "300")
    RUN_MAX_SECONDS = int(os.environ.get("RUN_MAX_SECONDS") or "1500")

    def reset_run_budget(self) -> None:
        """Start a new budget window - call at the top of each pipeline stage. A run started outside a stage (from
        the console, the scheduler) opens its own in run_with_fallback."""
        _RUN_BUDGET.set({"runner": id(self), "calls": 0, "started": datetime.now()})
        try:  # the URL guard's per-run allowances (SEC-20) start over with the run
            from tools import url_guard
            url_guard.reset()
        except Exception:  # noqa: BLE001
            pass

    def _budget(self) -> "Optional[dict]":
        budget = _RUN_BUDGET.get()
        return budget if budget and budget["runner"] == id(self) else None

    def _charge_run_budget(self) -> None:
        """Count one model attempt; raise RunBudgetExceeded once the call or time budget is spent."""
        if self._budget() is None:
            self.reset_run_budget()
        budget = self._budget()
        budget["calls"] += 1
        if self.RUN_MAX_MODEL_CALLS and budget["calls"] > self.RUN_MAX_MODEL_CALLS:
            raise RunBudgetExceeded(f"run exceeded its budget of {self.RUN_MAX_MODEL_CALLS} model calls")
        elapsed = (datetime.now() - budget["started"]).total_seconds()
        if self.RUN_MAX_SECONDS and elapsed > self.RUN_MAX_SECONDS:
            raise RunBudgetExceeded(f"run exceeded its budget of {self.RUN_MAX_SECONDS}s ({int(elapsed)}s used)")

    @classmethod
    def shared(cls) -> "FallbackAgentRunner":
        """The one runner for this process (PIPE-13).

        Every agent module used to build its own (`custom_runner = FallbackAgentRunner()` in 7 places). Each one
        re-seeded its quota counters from the Sheets usage log at construction and then counted independently, so
        a run that crossed modules spent the same model's daily allowance several times over in the runner's
        books while the router (which owns the real limits) saw something else. One instance = one set of books.
        `FallbackAgentRunner()` still builds a fresh one, for tests."""
        if cls._shared_instance is None:
            cls._shared_instance = cls()
        return cls._shared_instance

    def __init__(self):
        super().__init__()
        # LLM model configurations. Quota is tracked per model name below,
        # not per provider -- Gemini's two models here have very different
        # daily limits from each other (see the comment on model_limits).
        self.LLM_MODELS = [
            # --- Gemini free tier: each model has its OWN independent daily
            # request quota (RPD). Confirmed from Google AI Studio dashboard:
            # Flash variants = 20 RPD / 5 RPM each; Lite variants = 500 RPD /
            # 15 RPM each. Listing them as separate entries so the fallback
            # chain can exhaust one model's quota before moving to the next,
            # instead of sharing a single bucket.
            #
            # ORDER MATTERS: with empty provider_stats every model scores 0,
            # so sorted() is stable and this declaration order IS the order
            # run_with_fallback tries (agent.model is overwritten each time).
            # Measured over 851 logged runs (2026-08-23 .. 2026-10-04):
            #   gemini-3.1-flash-lite   9.34% error  (500 RPD / 15 RPM)
            #   gemini-flash-latest   87.95% error  ( 20 RPD /  5 RPM)
            #   gemini-3.6-flash      63.98% error  ( 20 RPD /  5 RPM)
            #   gemini-3.5-flash-lite  9.34% error  <-- DEPRECATED (retired
            #     2026-10, routed to 3.6): removed from LLM_MODELS below.
            #     gemini-3.1-flash-lite measured identically well and is the
            #     remaining 500-RPD lite entry, so it now leads the chain.
            #
            # Free-tier limits below are per MODEL, not per key, and reset at
            # midnight Pacific (Google's rate-limits docs). Values confirmed
            # against the AI Studio rate-limit view on 2026-10-10; a live
            # generateContent probe was run for every entry added that day.
            #
            # Tier order is deliberate: QUALITY first, quota second.
            #   Tier 1  gemini-3.1-flash-lite  500 RPD  -- the workhorse
            #   Tier 2  gemini-3.x / 2.5 flash  20 RPD each -- full-quality
            #   Tier 3  gemma-4 (26B/31B)    14.4K RPD  -- small-task tier:
            #           30 RPM / 16K TPM / 14,400 RPD per model, so classifier
            #           and routing calls survive long after every flash model
            #           is quota-exhausted. Never put these above a flash
            #           model for generation -- 26B/31B is a quality drop for
            #           prose but a quota win for one-label decisions.
            #   Tier 4  openrouter-free           50 RPD
            # --- Tier 1: Gemini lite, high daily quota. ---
            # Google's deprecation notice (2026-10): gemini-3.5-flash and
            # gemini-3.5-flash-lite are retired and requests route to the 3.6
            # generation. NO deprecated model may stay in this fleet -- a dead
            # entry burns a fallback slot (and its retry latency) on a model
            # that can no longer be called by name. Only exact model names are
            # listed here, never `-latest`-style aliases that silently repoint.
            {"name": "gemini-3.1-flash-lite", "model": "gemini-3.1-flash-lite", "provider": "gemini"},
            # --- Tier 2: full flash models, 20 RPD / 5 RPM each. Their own
            # independent buckets, so the chain can exhaust one before moving
            # to the next instead of sharing a single quota.
            # (gemini-3.5-flash removed 2026-10: deprecated, routed to 3.6.)
            {"name": "gemini-3.8-flash", "model": "gemini-3.8-flash", "provider": "gemini"},
            {"name": "gemini-3.7-flash", "model": "gemini-3.7-flash", "provider": "gemini"},
            {"name": "gemini-3.6-flash", "model": "gemini-3.6-flash", "provider": "gemini"},
            {"name": "gemini-2.5-flash", "model": "gemini-2.5-flash", "provider": "gemini"},
            # "Gemini 3 Flash" in the AI Studio rate-limit table maps to this
            # preview id. Added after 2.5 because a preview is a moving target.
            {"name": "gemini-3-flash-preview", "model": "gemini-3-flash-preview", "provider": "gemini"},
            {"name": "gemini-flash-latest", "model": "gemini-flash-latest", "provider": "gemini"},
            # --- Tier 3: Gemma 4 small models -- 30 RPM / 16K TPM / 14,400 RPD
            # each (Google's published Gemma rate-limit row). That RPD is ~30x
            # any flash model, which is exactly what one-label utility calls
            # (classification, scoring, routing) need. NOTE: gemini-2.5-flash-lite
            # is deliberately NOT here -- it now 404s with "no longer available
            # to new users", verified live 2026-10-10.
            {"name": "gemma-4-26b-a4b-it", "model": "gemma-4-26b-a4b-it", "provider": "gemini"},
            {"name": "gemma-4-31b-it", "model": "gemma-4-31b-it", "provider": "gemini"},
            # DeepSeek V4 Flash via OpenRouter (paid, pay-per-token). Used as
            # the preferred evaluation model for cross-provider bias: when a
            # Gemini model writes content, DeepSeek evaluates it, and vice
            # versa. Also acts as a general-purpose fallback when Gemini
            # quota is exhausted. Cost: ~$0.07/M input tokens -- negligible
            # for the few evaluation calls per content piece.
            {"name": "deepseek-v4-flash", "model": "deepseek/deepseek-v4-flash-0731", "provider": "openrouter-paid"},
            # OpenRouter FREE tier, built from OPENROUTER_FREE_MODELS (top of
            # file) -- edit that tuple to add or remove a free model; the
            # quota tables below follow it automatically.
            *_openrouter_free_entries(),
        ]

        # Models the router has switched off must not stay in this chain: the runner would keep trying them,
        # spend attempts, and count their quota while the router refuses them (PIPE-19).
        _off = router_disabled_models()
        if _off:
            self.LLM_MODELS = [m for m in self.LLM_MODELS if m["model"] not in _off and m["name"] not in _off]

        # Paid, last-resort-only models. DeepSeek V4 Flash has been promoted
        # to LLM_MODELS (for cross-provider evaluation). This list is now
        # empty but kept for structural compatibility with run_with_fallback.
        self.LAST_RESORT_MODELS = []

        # Quota tracking is keyed by MODEL NAME, not provider. Each Gemini
        # model has its own independent daily quota (confirmed from Google
        # AI Studio dashboard). DeepSeek is pay-per-token (no real daily
        # cap -- the number is a sanity ceiling). EXCEPTION: OpenRouter's free models
        # share ONE allowance -- see SHARED_QUOTA_GROUPS.
        # without purchased credits.
        self.model_usage = {m["name"]: 0 for m in self.LLM_MODELS}

        # Per-model daily request limits (RPD) from the AI Studio rate-limit
        # view (2026-10-10). Flash = 20/day, lite = 500/day, Gemma 4 = 14,400/day.
        self.model_limits = {
            "gemini-3.1-flash-lite": 500,
            "gemini-3.8-flash": 20,
            "gemini-3.7-flash": 20,
            "gemini-3.6-flash": 20,
            "gemini-2.5-flash": 20,
            "gemini-3-flash-preview": 20,
            "gemini-flash-latest": 20,
            "gemma-4-26b-a4b-it": 14400,
            "gemma-4-31b-it": 14400,
            "deepseek-v4-flash": 1000,
            # OpenRouter free rows are DERIVED from OPENROUTER_FREE_MODELS. The
            # per-model value is only a display default; the real cap is the shared
            # group limit enforced in is_model_available.
            **{e["name"]: OPENROUTER_FREE_SHARED_RPD
               for e in _openrouter_free_entries()},
        }

        # Per-model requests-per-minute (RPM) limits. Flash = 5, lite = 15,
        # Gemma = 30 (TPM 16K -- small payloads only).
        self.model_rpm_limits = {
            "gemini-3.1-flash-lite": 15,
            "gemini-3.8-flash": 5,
            "gemini-3.7-flash": 5,
            "gemini-3.6-flash": 5,
            "gemini-2.5-flash": 5,
            "gemini-3-flash-preview": 5,
            "gemini-flash-latest": 5,
            "gemma-4-26b-a4b-it": 30,
            "gemma-4-31b-it": 30,
            "deepseek-v4-flash": 60,
            # Per model: OpenRouter free RPM is per model; only the DAILY limit is shared.
            **{e["name"]: OPENROUTER_FREE_RPM
               for e in _openrouter_free_entries()},
        }

        # Models whose quota is ONE shared pool rather than a per-model allowance.
        # Derived from OPENROUTER_FREE_MODELS, so a free model added there is
        # automatically inside the group -- no second list to keep in sync.
        self.SHARED_QUOTA_GROUPS = _openrouter_free_shared_quota()

        self.last_reset = datetime.now()
        self.quota_day = quota_day()

        # Sliding 60-second window for RPM tracking: model_name -> list of
        # timestamps of recent calls. Cleaned up on each is_model_available
        # check so stale entries don't accumulate.
        self.rpm_timestamps: Dict[str, list] = {m["name"]: [] for m in self.LLM_MODELS}

        # Per-model performance tracking (used to sort which model to try first)
        self.provider_stats = {m["name"]: {"success_count": 0, "error_count": 0, "avg_response_time": 0.0} for m in self.LLM_MODELS}

        # Temporary per-model unavailability tracking
        self.provider_unavailable_until = {m["name"]: None for m in self.LLM_MODELS}

        # --- Jev System One — not in LLM fallback chain, but tracked for cost/latency accounting (G1) ---
        # General SEO pipeline win: Jev handles ~30-40 classifier/gate calls/day at 70-500ms vs LLM 400-2000ms.
        # Tracking here lets _sort_models_by_performance reserve Gemini quota for generation and
        # lets dashboards (model_usage_log sheet) show Jev spend separately. See lib/jev.py.
        self.jev_stats = {"success_count": 0, "error_count": 0, "avg_response_time": 0.0, "total_cost": 0.0, "total_input_tokens": 0}
        self.jev_usage = 0
        self.jev_rpm_timestamps: list = []

        # Seed model_usage from today's model_usage_log sheet entries so
        # quota tracking survives across process restarts (each GitHub Actions
        # run starts a fresh process with in-memory counters at zero).
        self._seed_usage_from_sheet()

    def _breaker_key(self, model_name: str) -> str:
        """The circuit-breaker slot for a model. Sites that share the engine's pooled provider keys share a slot
        (the plain model name); a site with its own Gemini connection gets its own, so one site hitting its
        limit does not pause the others."""
        if self._provider_of(model_name) != "gemini":
            return model_name
        from lib import ai_provider
        scope = ai_provider.scope()
        return f"{scope}::{model_name}" if scope else model_name

    def get_gemini_client(self):
        from agents import AsyncOpenAI
        # gemini-free-router (npm: gemini-free-router): when GFR_BASE_URL is
        # set, every Gemini chat call goes through the local router instead of
        # Google directly. The router owns quota scheduling -- per-model
        # RPM/RPD/TPM sliding windows, queueing (up to 30s), 429 forensics
        # learning, and failover across its fleet -- so the direct-Google path
        # below stays the default only until the operator opts in by setting
        # GFR_BASE_URL (e.g. http://127.0.0.1:8787/v1). Start the router with
        # `npm run router`; if it isn't running, calls fail fast (Connection
        # error) rather than silently double-billing Google.
        #
        # Which router / key is the CURRENT SITE's (lib/ai_provider.py): a site that brings its own Gemini
        # connection uses it; every other site uses the engine's pooled GFR_BASE_URL / GEMINI_API_KEY.
        from lib import ai_provider
        gfr_base = ai_provider.gemini_base_url()
        if gfr_base:
            # Router ignores Authorization unless GFR_TOKEN is configured on
            # it, in which case that same token is the client api_key.
            return AsyncOpenAI(
                base_url=gfr_base,
                api_key=ai_provider.router_token() or "router",
                **MODEL_CLIENT_OPTIONS,
            )
        return AsyncOpenAI(
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=ai_provider.gemini_api_key() or _provider_key('GEMINI_API_KEY'),
            **MODEL_CLIENT_OPTIONS,
        )

    def get_openrouter_client(self):
        from agents import AsyncOpenAI
        return AsyncOpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=_provider_key('OPENROUTER_API_KEY'),
            **MODEL_CLIENT_OPTIONS,
        )

    def get_model_by_name(self, model_name):
        """Returns the model configuration for the specified model name."""
        from agents import OpenAIChatCompletionsModel
        
        for model_config in self.LLM_MODELS:
            if model_config["name"] == model_name:
                # Validate model name is not empty
                if not model_config["model"] or model_config["model"].strip() == "":
                    raise ValueError(f"Model config for {model_name} has empty model string!")
                
                print(f"Creating model: {model_name} -> {model_config['model']}")
                
                # Get client if it's a function, otherwise use the provider
                if "client" in model_config and callable(model_config["client"]):
                    client = model_config["client"]()
                else:
                    if model_config["provider"] == "gemini":
                        client = self.get_gemini_client()
                    elif model_config["provider"] in ("openrouter", "openrouter-paid"):
                        client = self.get_openrouter_client()
                    else:
                        raise ValueError(f"Unknown provider: {model_config['provider']}")

                return OpenAIChatCompletionsModel(
                    model=model_config["model"],
                    openai_client=client
                )

        # Last-resort models are deliberately excluded from LLM_MODELS (see
        # comment where LAST_RESORT_MODELS is defined) but still need to
        # resolve here, since run_with_fallback looks them up by name too.
        for model_config in self.LAST_RESORT_MODELS:
            if model_config["name"] == model_name:
                client = self.get_openrouter_client()
                print(f"Creating model: {model_name} -> {model_config['model']} (last resort)")
                return OpenAIChatCompletionsModel(
                    model=model_config["model"],
                    openai_client=client
                )

        # If not found, raise error instead of defaulting
        available_models = [m["name"] for m in self.LLM_MODELS + self.LAST_RESORT_MODELS]
        raise ValueError(f"Model name '{model_name}' not found in LLM_MODELS. Available models: {available_models}")

    def _provider_of(self, model_name: str) -> str:
        for cfg in list(getattr(self, "LLM_MODELS", [])) + list(getattr(self, "LAST_RESORT_MODELS", [])):
            if cfg.get("name") == model_name:
                return str(cfg.get("provider") or "")
        return ""

    def _shared_group_of(self, model_name: str):
        """Name of the shared-quota group this model belongs to, or None.

        OpenRouter counts ALL `:free` traffic against one account-level daily
        allowance, so exhausting it on one model exhausts it for the others.
        Without this the fleet would grant each free model its own full
        allowance and quietly blow the real cap on the third."""
        for group, spec in self.SHARED_QUOTA_GROUPS.items():
            if model_name in spec["members"]:
                return group
        return None

    async def is_model_available(self, model_name):
        """Check if this specific model has quota remaining (both RPM and
        RPD) and is not temporarily unavailable. Keyed by model name, not
        provider -- see the comment on model_limits for why. Models in a
        shared-quota group are checked against the group's SUM, not their own
        counter."""
        # Reset usage daily
        # Reset when the provider's quota day rolls over (midnight Pacific). "24h since this process started"
        # kept yesterday's counts for most of the new day, or reset mid-day.
        today = quota_day()
        if today != getattr(self, "quota_day", today):
            print(f"Resetting daily usage counters for all models")
            self.model_usage = {name: 0 for name in self.model_usage}
            self.last_reset = datetime.now()
        self.quota_day = today

        # Check if this model is temporarily unavailable (for THIS site's quota bucket, see _breaker_key)
        bkey = self._breaker_key(model_name)
        if self.provider_unavailable_until.get(bkey) is not None:
            if datetime.now() < self.provider_unavailable_until[bkey]:
                print(f"Model {model_name} is temporarily unavailable")
                return False
            else:
                self.provider_unavailable_until[bkey] = None

        now = datetime.now()
        # The router owns this model's quota: only the circuit breaker above applies here (PIPE-13).
        if router_owns_quota(self._provider_of(model_name)):
            return True
        rpm_limit = self.model_rpm_limits.get(model_name, 60)

        # Shared-quota group (OpenRouter free): spend is counted across every
        # member, so one exhausted member means the whole group is out.
        group = self._shared_group_of(model_name)
        if group:
            spec = self.SHARED_QUOTA_GROUPS[group]
            current_usage = sum(self.model_usage.get(m, 0) for m in spec["members"])
            rpd_limit = spec["rpd"]
            scope = f"shared-{group}-RPD"
        else:
            current_usage = self.model_usage.get(model_name, 0)
            rpd_limit = self.model_limits.get(model_name, 0)
            scope = "RPD"

        # Clean stale timestamps from the RPM sliding window (>60s old)
        cutoff = now - timedelta(seconds=60)
        self.rpm_timestamps.setdefault(model_name, [])
        self.rpm_timestamps[model_name] = [
            ts for ts in self.rpm_timestamps[model_name] if ts > cutoff
        ]
        current_rpm = len(self.rpm_timestamps[model_name])

        rpd_ok = current_usage < rpd_limit - rpd_safety_margin(rpd_limit)
        rpm_ok = current_rpm < rpm_limit
        available = rpd_ok and rpm_ok

        print(f"Model {model_name}: {current_usage}/{rpd_limit} {scope}, {current_rpm}/{rpm_limit} RPM, available: {available}")
        return available

    async def increment_usage(self, model_name):
        """Increment usage, track RPM, and log to Google Sheet."""
        if model_name in self.model_usage:
            self.model_usage[model_name] += 1
            print(f"Incremented usage for {model_name}: {self.model_usage[model_name]}")
        else:
            print(f"Warning: Unknown model {model_name}")
        # Record timestamp for RPM sliding window
        self.rpm_timestamps.setdefault(model_name, []).append(datetime.now())

    async def _log_usage_to_sheet(self, model_name: str, agent_name: str, stage: str, success: bool, latency: float):
        """Append one row to the model usage worksheet. Non-blocking:
        failures are logged but never raise or break the pipeline."""
        from tools.sheet_tool import log_model_usage

        log_model_usage(
            model_name,
            agent_name,
            stage,
            "success" if success else "error",
            latency,
        )

    def _seed_usage_from_sheet(self):
        """Read today's usage logs entries and seed model_usage so
        quota tracking survives across process restarts (each GitHub Actions
        run starts a fresh process). Called once at __init__ time."""
        try:
            from tools.sheet_tool import get_spreadsheet, ensure_worksheet_exists, resolve_worksheet
            headers = ["Timestamp", "Model", "Agent", "Stage", "Status", "Latency (s)"]
            ensure_worksheet_exists("usage logs", headers)
            spreadsheet = get_spreadsheet()
            worksheet = resolve_worksheet(spreadsheet, "usage logs")
            records = worksheet.get_all_records()
            today_str = quota_day()
            counts: Dict[str, int] = {}
            for row in records:
                ts = str(row.get("Timestamp", ""))
                model = str(row.get("Model", ""))
                if model in self.model_usage and _usage_row_quota_day(ts) == today_str:
                    counts[model] = counts.get(model, 0) + 1
            if counts:
                self.model_usage = {name: counts.get(name, 0) for name in self.model_usage}
                print(f"[Usage] Seeded from sheet: {counts}")
            else:
                print("[Usage] No sheet entries for today; starting fresh.")
        except Exception as e:
            logger.warning(f"model_usage_log seeding failed (non-fatal, starting fresh): {e}")

    def is_llm_error(self, e):
        msg = str(e).lower()
        # 1. Strong typing: known LLM/model exceptions
        if isinstance(e, (ModelBehaviorError, MaxTurnsExceeded)):
            # Exclude tool errors
            if "tool" in msg and not any(x in msg for x in ["model", "rate limit", "quota", "429", "llm", "openai", "gemini", "cohere", "provider"]):
                return False
            return True
        # Transport failures: the endpoint itself is unreachable or hung
        # (gemini-free-router stopped, connection refused/reset, read timeout)
        # -- NOT a caller bug. Routing policy is gemini-free-router primary,
        # OpenRouter fallback, so these MUST fail over to the next provider
        # instead of aborting the run. Found by live test: with the router
        # process stopped, openai.APIConnectionError("Connection error.")
        # matched nothing below and raised "Non-LLM error" with no fallback.
        if isinstance(e, ConnectionError):
            return True
        try:
            from openai import APIConnectionError as _OpenAIConnectionError
            # APITimeoutError subclasses APIConnectionError in openai>=1.x,
            # so a hung router (accepts, never responds) also fails over.
            if isinstance(e, _OpenAIConnectionError):
                return True
        except Exception:
            pass
        for keyword in (
            "connection error", "connection refused", "connection reset",
            "connection aborted", "connection attempts failed",
            "getaddrinfo", "name resolution", "name or service not known",
            "network error", "unreachable", "eof occurred", "broken pipe",
            "timed out",
        ):
            if keyword in msg:
                return True
        # 2. Exclude user/guardrail errors (assuming these are defined in your code)
        # if isinstance(e, (UserError, InputGuardrailTripwireTriggered, OutputGuardrailTripwireTriggered)):
        #     return False
        # 3. HTTP/transport errors (rate limit, quota, server error)
        for code in ("429", "500", "503"):
            if hasattr(e, "code") and str(e.code) == code:
                return True
            if hasattr(e, "status") and str(e.status) == code:
                return True
            if code in msg:
                return True
        # 4. Message-based LLM/provider error detection
        for keyword in ["rate limit", "quota", "model", "llm", "openai", "gemini", "cohere", "provider"]:
            if keyword in msg:
                return True
        # 5. Nested/original exception
        orig = getattr(e, "original_exception", None)
        if orig and orig is not e:
            return self.is_llm_error(orig)
        return False

    def is_temporary_error(self, e):
        """Determine if an error is temporary and might be resolved by retrying."""
        msg = str(e).lower()
        # Temporary errors that might be resolved by waiting
        temporary_keywords = ["rate limit", "quota", "429", "503", "timeout", "temporarily unavailable"]
        for keyword in temporary_keywords:
            if keyword in msg:
                return True
        # Check status codes
        for code in ("429", "503"):
            if hasattr(e, "code") and str(e.code) == code:
                return True
            if hasattr(e, "status") and str(e.status) == code:
                return True
        return False

    def is_permanent_error(self, e):
        """Determine if an error is permanent and retrying won't help."""
        msg = str(e).lower()
        # Permanent errors that won't be resolved by retrying
        permanent_keywords = ["invalid api key", "forbidden", "403", "not found", "404"]
        for keyword in permanent_keywords:
            if keyword in msg:
                return True
        # Check status codes
        for code in ("403", "404"):
            if hasattr(e, "code") and str(e.code) == code:
                return True
            if hasattr(e, "status") and str(e.status) == code:
                return True
        return False

    async def run_with_fallback(self, agent, input_data, context=None, max_turns=15, max_retries=2,
                                hooks: RunHooks | None = None) -> RunResult:
        """`_run_with_fallback` inside a run budget. A pipeline stage has already opened one, and a nested agent
        inherits its caller's; anything else gets a fresh one here. It used to be opened once per process, so
        RUN_MAX_SECONDS after the engine's first article every later one failed at once."""
        if self._budget() is not None:
            return await self._run_with_fallback(agent, input_data, context, max_turns, max_retries, hooks)
        before = _RUN_BUDGET.get()
        self.reset_run_budget()
        try:
            return await self._run_with_fallback(agent, input_data, context, max_turns, max_retries, hooks)
        finally:
            _RUN_BUDGET.set(before)

    async def _run_with_fallback(
        self,
        agent,
        input_data,
        context=None,
        max_turns=15,
        max_retries=2,
        hooks: RunHooks | None = None,
    ) -> RunResult:
        """
        Run an agent with fallback logic across different LLM providers/models.

        If the agent has a ``preferred_model`` attribute, that model is tried
        first (if available) before falling through to the performance-sorted
        free pool.  This enables cross-provider evaluation: a Gemini-written
        post gets evaluated by DeepSeek, and vice versa, without forcing the
        paid model on every agent.

        Usage is logged to the ``model_usage_log`` Google Sheet (non-blocking
        on failure) so quota tracking survives across process restarts.
        """
        last_error = None
        errors_by_provider: Dict[str, str] = {}
        agent_name = getattr(agent, "name", "unknown")
        # Infer stage from agent name (e.g. "Content Generator Agent" -> "content")
        stage = agent_name.split()[0].lower() if agent_name else "unknown"

        for attempt in range(max_retries):
            # Build model list: preferred_model first (if set and available),
            # then performance-sorted free pool, then LAST_RESORT_MODELS.
            sorted_models = self._sort_models_by_performance() + self.LAST_RESORT_MODELS
            preferred_name = getattr(agent, "preferred_model", None)
            if preferred_name:
                preferred_cfg = next(
                    (m for m in self.LLM_MODELS if m["name"] == preferred_name), None
                )
                if preferred_cfg:
                    sorted_models = [preferred_cfg] + [
                        m for m in sorted_models if m["name"] != preferred_name
                    ]

            for model_config in sorted_models:
                writes_before = run_state.mutations()      # writes seen BEFORE this attempt (PIPE-11)
                try:
                    if not await self.is_model_available(model_config["name"]):
                        continue
                    agent.model = self.get_model_by_name(model_config["name"])
                    print(f"[Fallback] Trying agent '{agent_name}' with model '{model_config['name']}' (attempt {attempt + 1})")
                    if isinstance(input_data, list):
                        print(f"[Debug] Input length for agent '{agent_name}': {len(input_data)}")

                    # Count this attempt against the RPD/RPM budget BEFORE
                    # running. Previously usage was only incremented on
                    # success, so a model Google was rejecting all day (e.g.
                    # gemini-flash-latest at 87.95% error) kept reading as
                    # "available" and got hammered on every retry.
                    self._charge_run_budget()
                    await self.increment_usage(model_config["name"])
                    start_time = datetime.now()
                    result = await self._execute_agent_run(
                        agent,
                        input_data,
                        context=context,
                        max_turns=max_turns,
                        hooks=hooks,
                        session=None,
                    )
                    response_time = (datetime.now() - start_time).total_seconds()
                    await self._update_provider_stats(model_config["name"], True, response_time)
                    # Log success to sheet (non-blocking)
                    asyncio.create_task(
                        self._log_usage_to_sheet(model_config["name"], agent_name, stage, True, response_time)
                    )
                    print(f"[DEBUG] Agent '{agent_name}' run complete.")
                    return result
                except RunBudgetExceeded:
                    raise          # a spent budget is not the model's fault: no failure stat, no fallback
                except Exception as e:
                    response_time = (datetime.now() - start_time).total_seconds() if 'start_time' in locals() else 0.0
                    await self._update_provider_stats(model_config["name"], False, response_time)
                    # Log failure to sheet (non-blocking)
                    asyncio.create_task(
                        self._log_usage_to_sheet(model_config["name"], agent_name, stage, False, response_time)
                    )

                    if not self.is_llm_error(e):
                        print(f"[Fallback] Non-LLM error: {e} -- not retrying fallback.")
                        raise
                    if run_state.mutations() > writes_before:
                        # The failed attempt already wrote to the sheet. Another model would redo the whole task
                        # and write it again (the brief stage appended the same row once per model) (PIPE-11).
                        raise run_state.RunReplayRefused(
                            f"agent '{agent_name}' failed after writing to the sheet ({type(e).__name__}); not "
                            "retrying on another model because that would duplicate the write") from e

                    print(f"[Fallback] LLM/model error detected: {e} -- retrying fallback.")
                    last_error = e
                    errors_by_provider[self._provider_of(model_config["name"]) or model_config["name"]] = str(e)[:300]

                    if self.is_permanent_error(e):
                        print(f"[Fallback] Permanent error detected for model {model_config['name']}. Marking as temporarily unavailable.")
                        self.provider_unavailable_until[self._breaker_key(model_config["name"])] = datetime.now() + timedelta(minutes=5)
                        continue

                    if "rate limit" in str(e).lower() or "429" in str(e):
                        print(f"[Fallback] Rate limit error detected for model {model_config['name']}. Marking as temporarily unavailable.")
                        self.provider_unavailable_until[self._breaker_key(model_config["name"])] = datetime.now() + timedelta(minutes=10)
                        continue

                    continue

            if attempt < max_retries - 1:
                wait_time = 5 * (2 ** attempt)
                print(f"[Fallback] All models failed for agent '{agent_name}' in attempt {attempt + 1}, waiting {wait_time}s before retry...")
                await asyncio.sleep(wait_time)

        error_msg = f"All LLM providers failed for agent {agent_name} after {max_retries} retries"
        if last_error:
            # Every provider's own error: the backup's "no key" used to hide why the main one failed.
            error_msg += ". " + " | ".join(f"{p}: {m}" for p, m in errors_by_provider.items())
        print(f"[Fallback] {error_msg}")
        raise Exception(error_msg)

    def _sort_models_by_performance(self):
        """Sort models by performance (success rate and response time)."""
        def performance_score(model_name):
            stats = self.provider_stats.get(model_name, {"success_count": 0, "error_count": 0, "avg_response_time": 0.0})
            total_requests = stats["success_count"] + stats["error_count"]
            if total_requests == 0:
                # No data, return neutral score
                return 0
            success_rate = stats["success_count"] / total_requests
            # Lower response time is better, so we invert it (higher score is better)
            # We use 1.0 as a base to avoid negative scores
            response_time_score = 1.0 / (1.0 + stats["avg_response_time"])
            # Weighted score: 70% success rate, 30% response time
            return 0.7 * success_rate + 0.3 * response_time_score

        # Sort models by performance score (descending)
        return sorted(self.LLM_MODELS, key=lambda m: performance_score(m["name"]), reverse=True)

    async def _update_provider_stats(self, model_name, success, response_time):
        """Update per-model statistics for performance tracking."""
        if model_name not in self.provider_stats:
            return

        stats = self.provider_stats[model_name]
        total_requests = stats["success_count"] + stats["error_count"]
        
        if success:
            stats["success_count"] += 1
        else:
            stats["error_count"] += 1
            
        # Update average response time
        if total_requests == 0:
            stats["avg_response_time"] = response_time
        else:
            # Running average
            stats["avg_response_time"] = (stats["avg_response_time"] * total_requests + response_time) / (total_requests + 1)
            
        print(f"[Stats] Model {model_name}: Success rate={(stats['success_count']/(stats['success_count']+stats['error_count'])):.2f}, Avg response time={stats['avg_response_time']:.2f}s")

    async def record_jev_result(self, success: bool, latency: float, cost: float = 0.0, input_tokens: int = 0):
        """Record Jev Decisions API result for G1 cost/latency accounting — call from lib/jev.py callers."""
        # RPM sliding window
        now = datetime.now()
        cutoff = now - timedelta(seconds=60)
        self.jev_rpm_timestamps = [ts for ts in self.jev_rpm_timestamps if ts > cutoff]
        self.jev_rpm_timestamps.append(now)
        self.jev_usage += 1
        stats = self.jev_stats
        total = stats["success_count"] + stats["error_count"]
        if success:
            stats["success_count"] += 1
            stats["total_cost"] += cost
            stats["total_input_tokens"] += input_tokens
        else:
            stats["error_count"] += 1
        if total == 0:
            stats["avg_response_time"] = latency
        else:
            stats["avg_response_time"] = (stats["avg_response_time"] * total + latency) / (total + 1)
        print(f"[Jev Stats] success={success} latency={latency:.2f}s cost=${cost:.6f} tokens={input_tokens} avg={stats['avg_response_time']:.2f}s total_cost=${stats['total_cost']:.5f}")

    async def is_jev_available(self):
        """Check Jev RPM (60/min) — quota is not per-day like Gemini, but RPM still matters for 70-500ms calls."""
        now = datetime.now()
        cutoff = now - timedelta(seconds=60)
        self.jev_rpm_timestamps = [ts for ts in self.jev_rpm_timestamps if ts > cutoff]
        return len(self.jev_rpm_timestamps) < 60

    async def run(self, starting_agent, input, **kwargs):
        """The SDK's entry point - also what `Agent.as_tool()` calls for a nested agent.

        The nested evaluator (`content_evaluation_agent.as_tool(...)`) used to arrive here, hit the inherited base
        `run`, and execute pinned to ONE model with no fallback and no usage accounting: if that model 429'd the
        generator carried on without the evaluation (PIPE-02). A nested agent is now sent through
        `run_with_fallback` like any other. The one call that must NOT be redirected is the one
        `run_with_fallback` itself makes for the agent it is driving - recognised by agent identity - or it would
        recurse forever."""
        if id(starting_agent) == _DRIVING_AGENT.get():
            return await super().run(starting_agent, input, **kwargs)
        return await self.run_with_fallback(
            starting_agent, input,
            context=kwargs.get("context"),
            max_turns=kwargs.get("max_turns") or 15,
            hooks=kwargs.get("hooks"),
        )

    async def _execute_agent_run(self, agent, input_data, context=None, max_turns=15, hooks=None, session=None, run_config=None):
        """Helper wrapper that actually invokes the parent AgentRunner.run.

        This exists so tests or fake runners can override this single method
        to simulate agent behavior without requiring a full Agents SDK.
        """
        if run_config is None:
            run_config = RunConfig(tool_not_found_behavior="return_error_to_model")
        # In normal operation, delegate to the parent class implementation. The marker tells our own `run`
        # override that THIS call is the real one (nested agents have a different identity and fall back).
        token = _DRIVING_AGENT.set(id(agent))
        try:
            return await super().run(agent, input_data, context=context, max_turns=max_turns, hooks=hooks, session=session, run_config=run_config)
        finally:
            _DRIVING_AGENT.reset(token)