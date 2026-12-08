"""DeepAgents Coding Plan research graph, served by `agentseek-api dev` or CLI.

Showcases 5 core DeepAgents capabilities working together organically:
1. Planning          — `TodoListMiddleware` decomposes & tracks every research phase.
2. Sub-agents        — `pricing-researcher` & `community-researcher` run in parallel.
3. Filesystem        — `FilesystemBackend` persists raw data, JSON matrix, and HTML on disk.
4. Skills            — `skills=["/skills/"]` provides progressive-disclosure benchmark & HTML specs.
5. Long-term Memory  — `CompositeBackend` routes `/memories/` to `StoreBackend` for cross-thread preferences.
"""

from __future__ import annotations

import os
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend, StoreBackend
from dotenv import load_dotenv
from langchain.agents.middleware import TodoListMiddleware
from langchain.chat_models import init_chat_model
from langgraph.store.memory import InMemoryStore

from finding_agent.prompts import (
    COMMUNITY_RESEARCHER_INSTRUCTIONS,
    ORCHESTRATOR_INSTRUCTIONS,
    PRICING_RESEARCHER_INSTRUCTIONS,
)
from finding_agent.tools import (
    PROJECT_ROOT,
    calculate_plan_metrics,
    get_workspace_dir,
    render_comparison_html,
    set_workspace_dir,
    tavily_search,
    think_tool,
)

load_dotenv()

SKILLS_DIR = PROJECT_ROOT / "skills"

SUPPORTED_MODEL_PROVIDERS = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "google_genai",
    "google_genai": "google_genai",
    "gemini": "google_genai",
}


def _nonempty_env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _normalize_provider(provider: str) -> str:
    normalized = provider.strip().replace("-", "_").lower()
    if normalized in SUPPORTED_MODEL_PROVIDERS:
        return SUPPORTED_MODEL_PROVIDERS[normalized]
    supported = ", ".join(sorted({"openai", "anthropic", "google_genai"}))
    raise ValueError(
        f"Unsupported AGENTSEEK_MODEL_PROVIDER={provider!r}. "
        f"Expected one of: {supported}."
    )


def _split_prefixed_model(model_name: str) -> tuple[str | None, str]:
    if ":" not in model_name:
        return None, model_name
    provider_candidate, bare_model = model_name.split(":", maxsplit=1)
    try:
        normalized_provider = _normalize_provider(provider_candidate)
    except ValueError:
        return None, model_name
    return normalized_provider, bare_model


DEFAULT_MODEL_RAW = (
    os.getenv("AGENTSEEK_MODEL")
    or os.getenv("DEEPAGENTS_MODEL")
    or os.getenv("BUB_MODEL")
    or "deepseek-ai/DeepSeek-V3.2"
)
DEFAULT_MODEL_PROVIDER_RAW = os.getenv("AGENTSEEK_MODEL_PROVIDER")
DEFAULT_MODEL_PROVIDER_DEFAULT = "openai"

prefixed_model_provider, DEFAULT_MODEL = _split_prefixed_model(DEFAULT_MODEL_RAW)
if DEFAULT_MODEL_PROVIDER_RAW:
    MODEL_PROVIDER = _normalize_provider(DEFAULT_MODEL_PROVIDER_RAW)
    if prefixed_model_provider and prefixed_model_provider != MODEL_PROVIDER:
        raise ValueError(
            "AGENTSEEK_MODEL provider prefix does not match AGENTSEEK_MODEL_PROVIDER: "
            f"{DEFAULT_MODEL_RAW!r} vs {DEFAULT_MODEL_PROVIDER_RAW!r}."
        )
else:
    MODEL_PROVIDER = prefixed_model_provider or _normalize_provider(
        DEFAULT_MODEL_PROVIDER_DEFAULT
    )

_stream_chunk_timeout_env = os.getenv("LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S")
STREAM_CHUNK_TIMEOUT_S: float | None = 300.0
if _stream_chunk_timeout_env not in (None, ""):
    try:
        _parsed_timeout = float(_stream_chunk_timeout_env)
    except ValueError:
        warnings.warn(
            "Ignoring invalid LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S value; "
            "using the default 300s timeout instead.",
            stacklevel=2,
        )
    else:
        STREAM_CHUNK_TIMEOUT_S = None if _parsed_timeout <= 0 else _parsed_timeout

MAX_CONCURRENT_RESEARCH_UNITS = 3
MAX_RESEARCHER_ITERATIONS = 3

MODEL_INIT_KWARGS: dict[str, Any] = {
    "model": DEFAULT_MODEL,
    "model_provider": MODEL_PROVIDER,
}
if MODEL_PROVIDER == "openai":
    if _nonempty_env("OPENAI_API_KEY"):
        MODEL_INIT_KWARGS["api_key"] = _nonempty_env("OPENAI_API_KEY")
    if _nonempty_env("OPENAI_API_BASE"):
        MODEL_INIT_KWARGS["base_url"] = _nonempty_env("OPENAI_API_BASE")
    MODEL_INIT_KWARGS["stream_chunk_timeout"] = STREAM_CHUNK_TIMEOUT_S
    parallel_tool_calls = _nonempty_env("AGENTSEEK_PARALLEL_TOOL_CALLS")
    if parallel_tool_calls is not None:
        if parallel_tool_calls.lower() not in {"true", "false"}:
            raise ValueError("AGENTSEEK_PARALLEL_TOOL_CALLS must be true or false")
        MODEL_INIT_KWARGS["model_kwargs"] = {
            "parallel_tool_calls": parallel_tool_calls.lower() == "true"
        }
elif MODEL_PROVIDER == "anthropic":
    if _nonempty_env("ANTHROPIC_API_KEY"):
        MODEL_INIT_KWARGS["api_key"] = _nonempty_env("ANTHROPIC_API_KEY")
    if _nonempty_env("ANTHROPIC_API_URL"):
        MODEL_INIT_KWARGS["base_url"] = _nonempty_env("ANTHROPIC_API_URL")
elif MODEL_PROVIDER == "google_genai":
    if _nonempty_env("GOOGLE_API_KEY"):
        MODEL_INIT_KWARGS["api_key"] = _nonempty_env("GOOGLE_API_KEY")
    if _nonempty_env("GOOGLE_API_BASE"):
        MODEL_INIT_KWARGS["base_url"] = _nonempty_env("GOOGLE_API_BASE")


def build_backend(
    *,
    workspace_dir: Path | str | None = None,
    skills_dir: Path | str | None = None,
    store: Any | None = None,
) -> tuple[CompositeBackend, Any]:
    """Build the CompositeBackend combining FilesystemBackend + Skills + StoreBackend."""
    ws_dir = Path(workspace_dir).resolve() if workspace_dir is not None else get_workspace_dir()
    ws_dir.mkdir(parents=True, exist_ok=True)
    if workspace_dir is not None:
        set_workspace_dir(ws_dir)

    sk_dir = Path(skills_dir).resolve() if skills_dir is not None else SKILLS_DIR
    memory_store = store if store is not None else InMemoryStore()

    backend = CompositeBackend(
        default=FilesystemBackend(root_dir=ws_dir, virtual_mode=True),
        routes={
            "/skills/": FilesystemBackend(root_dir=sk_dir, virtual_mode=True),
            "/memories/": StoreBackend(
                store=memory_store,
                namespace=lambda _rt: ("finding_agent", "memories"),
            ),
        },
    )
    return backend, memory_store


def build_subagents(*, current_date: str) -> list[dict[str, Any]]:
    """Build the specialized sub-agents for pricing and community research."""
    pricing_researcher = {
        "name": "pricing-researcher",
        "description": (
            "官方定价与配额调研专员。负责搜索各 Coding Plan 最新官方订阅价格、年付折扣、"
            "支持模型、Token/Request/Credit/窗口配额与超额规则，调用 calculate_plan_metrics "
            "计算性价比，并将结构化 JSON 写入 workspace。"
        ),
        "system_prompt": PRICING_RESEARCHER_INSTRUCTIONS.format(date=current_date),
        "tools": [tavily_search, calculate_plan_metrics, think_tool],
        "skills": ["/skills/"],
    }
    community_researcher = {
        "name": "community-researcher",
        "description": (
            "开发者社区口碑调研专员。负责定向搜索 Reddit、Hacker News、V2EX、Linux.do、"
            "GitHub 等社区近半年真实评价，提炼好评、高频槽点（限速/降智/计费坑）与适用人群，"
            "并附带原始讨论链接写入 workspace。"
        ),
        "system_prompt": COMMUNITY_RESEARCHER_INSTRUCTIONS.format(date=current_date),
        "tools": [tavily_search, think_tool],
    }
    return [pricing_researcher, community_researcher]


def build_graph(
    chat_model: Any,
    *,
    checkpointer: Any | None = None,
    store: Any | None = None,
    workspace_dir: Path | str | None = None,
    skills_dir: Path | str | None = None,
):
    """Assemble the complete DeepAgents multi-agent research graph."""
    now = datetime.now()
    current_date = now.strftime("%Y-%m-%d")
    date_slug = now.strftime("%Y%m%d")

    backend, memory_store = build_backend(
        workspace_dir=workspace_dir,
        skills_dir=skills_dir,
        store=store,
    )
    instructions = ORCHESTRATOR_INSTRUCTIONS.format(
        date=current_date,
        date_slug=date_slug,
        max_concurrent_research_units=MAX_CONCURRENT_RESEARCH_UNITS,
        max_researcher_iterations=MAX_RESEARCHER_ITERATIONS,
    )
    subagents = build_subagents(current_date=current_date)

    return create_deep_agent(
        model=chat_model,
        middleware=[TodoListMiddleware()],
        tools=[calculate_plan_metrics, render_comparison_html, think_tool],
        system_prompt=instructions,
        subagents=subagents,
        skills=["/skills/"],
        backend=backend,
        store=memory_store,
        checkpointer=checkpointer,
    )


model = init_chat_model(**MODEL_INIT_KWARGS)
graph = build_graph(model)
