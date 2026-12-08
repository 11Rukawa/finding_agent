"""Research, deterministic pricing, and HTML rendering tools for Finding Agent."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from langchain_core.tools import InjectedToolArg, tool
from markdownify import markdownify
from pydantic import ValidationError
from tavily import TavilyClient
from typing_extensions import Annotated, Literal

from finding_agent.html_template import render_report_html
from finding_agent.schemas import ComparisonReport, QuotaType

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE_DIR = PROJECT_ROOT / "workspace"
MAX_RESULT_CHARS = 6000
DEFAULT_FX_RATE = 7.25

_BLOCK_SIGNATURES = (
    "just a moment...",
    "enable javascript and cookies to continue",
    "verify you are human",
    "access denied",
    "attention required! | cloudflare",
    "please turn javascript on",
    "you have been blocked",
)

_tavily_client: TavilyClient | None = None
_workspace_override: Path | None = None


def get_workspace_dir() -> Path:
    """Return the active local directory backing FilesystemBackend."""
    if _workspace_override is not None:
        return _workspace_override
    env_dir = os.getenv("FINDING_AGENT_WORKSPACE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return DEFAULT_WORKSPACE_DIR


def set_workspace_dir(path: Path | str | None) -> None:
    """Override the workspace directory (primarily for tests or CLI runs)."""
    global _workspace_override
    _workspace_override = Path(path).resolve() if path is not None else None


def resolve_workspace_path(virtual_path: str) -> Path:
    """Map a virtual path (e.g. '/run_1/output/report.html') safely inside workspace."""
    workspace = get_workspace_dir().resolve()
    cleaned = virtual_path.strip()
    if not cleaned:
        raise ValueError("Path must not be empty.")
    relative = cleaned.lstrip("/")
    candidate = (workspace / relative).resolve()
    try:
        candidate.relative_to(workspace)
    except ValueError as exc:
        raise ValueError(
            f"Path {virtual_path!r} escapes workspace root {workspace}."
        ) from exc
    return candidate


def _get_tavily_client() -> TavilyClient:
    global _tavily_client
    if _tavily_client is None:
        _tavily_client = TavilyClient()
    return _tavily_client


def _looks_blocked(text: str) -> bool:
    lowered = text[:2000].lower()
    if any(sig in lowered for sig in _BLOCK_SIGNATURES):
        return True
    stripped = text.strip()
    return len(stripped) < 120


def _truncate_text(text: str, max_chars: int = MAX_RESULT_CHARS) -> str:
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return (
        text[:max_chars].rstrip()
        + f"\n\n... [Truncated to {max_chars} chars out of {len(text)} chars]"
    )


_FAST_FALLBACK_DOMAINS = (
    "reddit.com",
    "linux.do",
    "v2ex.com",
    "x.com",
    "twitter.com",
    "zhihu.com",
)


def _is_fast_fallback_domain(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith(f".{d}") for d in _FAST_FALLBACK_DOMAINS)


def fetch_webpage_content(
    url: str,
    *,
    fallback_snippet: str = "",
    timeout: float = 5.0,
    max_chars: int = MAX_RESULT_CHARS,
) -> tuple[str, bool]:
    """Fetch and convert webpage content to markdown with anti-bot fallback.

    Returns:
        Tuple of (content_markdown, used_fallback).
    """
    if fallback_snippet.strip() and _is_fast_fallback_domain(url):
        return (
            f"[Known anti-bot forum domain; using Tavily indexed snippet directly]\n\n"
            f"{_truncate_text(fallback_snippet, max_chars)}",
            True,
        )

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        response = httpx.get(
            url,
            headers=headers,
            timeout=timeout,
            follow_redirects=True,
        )
        response.raise_for_status()
        md = markdownify(response.text)
        if _looks_blocked(md):
            if fallback_snippet.strip():
                return (
                    f"[Full-page fetch blocked or empty; using Tavily indexed snippet]\n\n"
                    f"{_truncate_text(fallback_snippet, max_chars)}",
                    True,
                )
            return f"Blocked or empty page content from {url}", True
        return _truncate_text(md, max_chars), False
    except Exception as exc:
        if fallback_snippet.strip():
            return (
                f"[Full-page fetch failed ({type(exc).__name__}); using Tavily indexed snippet]\n\n"
                f"{_truncate_text(fallback_snippet, max_chars)}",
                True,
            )
        return f"Error fetching content from {url}: {exc!s}", True


@tool(parse_docstring=True)
def tavily_search(
    query: str,
    include_domains: list[str] | None = None,
    max_results: Annotated[int, InjectedToolArg] = 3,
    topic: Annotated[
        Literal["general", "news", "finance"], InjectedToolArg
    ] = "general",
) -> str:
    """Search the web or specific developer forums for up-to-date information.

    Uses Tavily to discover relevant URLs, then concurrently fetches webpage
    content as truncated markdown. Automatically falls back to Tavily's indexed
    snippet if a site blocks direct scraping (e.g., Reddit, Linux.do, V2EX, Cloudflare).

    Args:
        query: Search query to execute.
        include_domains: Optional list of domains to restrict search to, e.g.
            ['reddit.com', 'news.ycombinator.com', 'v2ex.com', 'linux.do'].
        max_results: Maximum number of results to return.
        topic: Topic filter — 'general', 'news', or 'finance'.

    Returns:
        Formatted search results with titles, URLs, and truncated content.
    """
    client = _get_tavily_client()
    kwargs: dict[str, Any] = {
        "max_results": max_results,
        "topic": topic,
        "search_depth": "basic",
    }
    if include_domains:
        kwargs["include_domains"] = include_domains

    search_results = client.search(query, **kwargs)
    items = search_results.get("results", [])

    def _fetch_one(result: dict[str, Any]) -> str:
        url = result.get("url", "")
        title = result.get("title", "Untitled")
        snippet = result.get("content", "") or ""
        content, used_fallback = fetch_webpage_content(
            url,
            fallback_snippet=snippet,
            max_chars=MAX_RESULT_CHARS,
        )
        mode_note = " (Tavily fallback)" if used_fallback else " (Full page)"
        return (
            f"## {title}{mode_note}\n"
            f"**URL:** {url}\n\n"
            f"{content}\n\n"
            "---\n"
        )

    if len(items) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
            result_texts = list(pool.map(_fetch_one, items))
    else:
        result_texts = [_fetch_one(r) for r in items]

    domain_info = f" (domains: {', '.join(include_domains)})" if include_domains else ""
    return (
        f"Found {len(result_texts)} result(s) for '{query}'{domain_info}:\n\n"
        + "\n".join(result_texts)
    )


@tool(parse_docstring=True)
def calculate_plan_metrics(
    plan_name: str,
    monthly_price: float,
    currency: Literal["USD", "CNY"] = "USD",
    quota_type: QuotaType = "request",
    included_amount: float | None = None,
    included_unit: str | None = None,
    overage_unit_price_usd: float | None = None,
    estimated_heavy_usage_multiplier: float = 1.5,
    is_black_box: bool = False,
    has_frontier_models: bool = True,
    cn_direct_access: bool = False,
    community_sentiment: float | None = None,
    fx_rate: float = DEFAULT_FX_RATE,
) -> str:
    """Deterministically calculate normalized Coding Plan costs and value score.

    Use this tool instead of mental arithmetic to compute USD/CNY monthly prices,
    unit costs, heavy-usage estimates, and a transparent 0-100 value score.

    Args:
        plan_name: Display name of the plan (e.g. 'Cursor Pro', 'GLM Coding Plan Lite').
        monthly_price: Monthly subscription price in the original currency (must be >= 0).
        currency: Billing currency, either 'USD' or 'CNY'.
        quota_type: Billing model: 'token', 'request', 'credit', 'window', 'unlimited', or 'hybrid'.
        included_amount: Published numeric quota if disclosed (e.g. 500 for 500 requests, 20 for 20M tokens, 20 for $20 credits). Leave None for black-box window plans.
        included_unit: Unit matching included_amount (e.g. 'requests/month', 'M tokens/month', 'USD credits').
        overage_unit_price_usd: Optional USD price per extra unit above included_amount.
        estimated_heavy_usage_multiplier: Multiplier for heavy developer usage relative to included quota (default 1.5).
        is_black_box: True if the vendor does not disclose an exact token/request cap.
        has_frontier_models: True if the plan includes top-tier coding models (e.g. Claude Sonnet/Opus, GPT-4.1/5, Gemini Pro, DeepSeek-R1/V3, GLM-4.x).
        cn_direct_access: True if accessible and payable directly from mainland China without proxy.
        community_sentiment: Optional community sentiment score from 0 to 10.
        fx_rate: USD to CNY exchange rate (default 7.25).

    Returns:
        JSON string containing normalized monthly_usd, monthly_cny, unit_cost_label,
        estimated_heavy_monthly_usd, value_score (0-100), and score_breakdown.
    """
    if monthly_price < 0:
        raise ValueError("monthly_price must be >= 0.")
    if fx_rate <= 0:
        raise ValueError("fx_rate must be > 0.")

    if currency == "CNY":
        monthly_cny = round(monthly_price, 2)
        monthly_usd = round(monthly_price / fx_rate, 2)
    else:
        monthly_usd = round(monthly_price, 2)
        monthly_cny = round(monthly_price * fx_rate, 2)

    # Unit cost calculation (strictly avoiding fabricated unit costs for black-box plans)
    if is_black_box or included_amount is None or included_amount <= 0:
        if quota_type == "window":
            unit_cost_label = "N/A（黑盒时间窗口制，未公开精确 Token 上限）"
        elif quota_type == "unlimited":
            unit_cost_label = f"${monthly_usd:.2f} / 月（不限量，受公平使用策略限制）"
        else:
            unit_cost_label = "N/A（官方未公开精确额度）"
    else:
        unit_lower = (included_unit or "").lower()
        if quota_type == "token" or "token" in unit_lower:
            per_unit = monthly_usd / included_amount
            unit_cost_label = f"${per_unit:.3f} / {included_unit or 'M tokens'}"
        elif quota_type == "request" or "request" in unit_lower:
            per_100 = (monthly_usd / included_amount) * 100.0
            unit_cost_label = f"${per_100:.2f} / 100 requests（含 {included_amount:g} 次）"
        elif quota_type == "credit" or "credit" in unit_lower:
            ratio = included_amount / monthly_usd if monthly_usd > 0 else 0.0
            unit_cost_label = f"含 {included_amount:g} {included_unit or 'credits'}（{ratio:.2f}x 账面额度）"
        else:
            per_unit = monthly_usd / included_amount
            unit_cost_label = f"${per_unit:.3f} / {included_unit or 'unit'}"

    # Heavy developer monthly cost estimate
    heavy_usd = monthly_usd
    if (
        overage_unit_price_usd is not None
        and included_amount is not None
        and included_amount > 0
        and estimated_heavy_usage_multiplier > 1.0
    ):
        extra_units = included_amount * (estimated_heavy_usage_multiplier - 1.0)
        heavy_usd = round(monthly_usd + extra_units * overage_unit_price_usd, 2)

    # Transparent 0-100 composite value score:
    # 1. Price competitiveness (0-40): <= $10 -> 40, $20 -> 33, $40 -> 24, $100 -> 14, $200+ -> 8
    if monthly_usd <= 0:
        price_points = 40.0
    elif monthly_usd <= 10:
        price_points = 38.0 + (10.0 - monthly_usd) * 0.2
    elif monthly_usd <= 25:
        price_points = 38.0 - (monthly_usd - 10.0) * 0.55
    elif monthly_usd <= 100:
        price_points = 29.75 - (monthly_usd - 25.0) * 0.22
    else:
        price_points = max(6.0, 13.25 - (monthly_usd - 100.0) * 0.05)

    # 2. Model tier & capability (0-22)
    model_points = 22.0 if has_frontier_models else 13.0

    # 3. Quota transparency & predictability (0-18)
    if quota_type == "unlimited":
        quota_points = 17.0
    elif not is_black_box and included_amount and included_amount > 0:
        quota_points = 16.0
    else:
        quota_points = 10.0

    # 4. Community sentiment (0-15)
    sentiment = 7.0 if community_sentiment is None else max(0.0, min(10.0, community_sentiment))
    sentiment_points = round((sentiment / 10.0) * 15.0, 2)

    # 5. Accessibility / domestic convenience bonus (0-5)
    access_points = 5.0 if cn_direct_access else 2.5

    total_score = round(
        min(100.0, max(0.0, price_points + model_points + quota_points + sentiment_points + access_points)),
        1,
    )

    result = {
        "plan_name": plan_name,
        "currency": currency,
        "monthly_price_original": round(monthly_price, 2),
        "fx_rate_usd_to_cny": fx_rate,
        "monthly_usd": monthly_usd,
        "monthly_cny": monthly_cny,
        "unit_cost_label": unit_cost_label,
        "estimated_heavy_monthly_usd": heavy_usd,
        "value_score": total_score,
        "score_breakdown": {
            "price_points_max_40": round(price_points, 1),
            "model_points_max_22": round(model_points, 1),
            "quota_transparency_max_18": round(quota_points, 1),
            "community_sentiment_max_15": round(sentiment_points, 1),
            "access_convenience_max_5": round(access_points, 1),
        },
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool(parse_docstring=True)
def render_comparison_html(
    matrix_path: str,
    output_path: str,
) -> str:
    """Validate comparison_matrix.json and render a self-contained interactive HTML report.

    Reads the JSON file at `matrix_path` (virtual workspace path), validates it
    against the ComparisonReport schema, renders a single-file interactive HTML
    comparison page, and saves it to `output_path` in the local workspace.

    Args:
        matrix_path: Virtual path to the JSON matrix inside workspace, e.g.
            '/coding_plans_20261208/data/comparison_matrix.json'.
        output_path: Virtual path for the output HTML report inside workspace, e.g.
            '/coding_plans_20261208/output/comparison_report.html'.

    Returns:
        Confirmation message with virtual path, local file path, and summary counts,
        or a detailed validation error message if the JSON schema is invalid.
    """
    try:
        src_file = resolve_workspace_path(matrix_path)
        dst_file = resolve_workspace_path(output_path)
    except ValueError as exc:
        return f"Path error: {exc}"

    if not src_file.exists():
        return f"Error: matrix file not found at {matrix_path} (local: {src_file})."

    try:
        raw = json.loads(src_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return f"JSON syntax error in {matrix_path}: {exc}"

    try:
        report = ComparisonReport.model_validate(raw)
    except ValidationError as exc:
        return f"Schema validation failed for {matrix_path}:\n{exc}"

    html_content = render_report_html(report)
    dst_file.parent.mkdir(parents=True, exist_ok=True)
    dst_file.write_text(html_content, encoding="utf-8")

    return (
        f"Successfully rendered interactive HTML comparison report!\n"
        f"- Virtual path: {output_path}\n"
        f"- Local file path: {dst_file}\n"
        f"- Browser URL: file://{dst_file}\n"
        f"- Plans included: {len(report.plans)}\n"
        f"- Sources linked: {len(report.sources)}\n"
        f"- File size: {len(html_content.encode('utf-8')):,} bytes"
    )


@tool(parse_docstring=True)
def think_tool(reflection: str) -> str:
    """Tool for strategic reflection on research progress and decision-making.

    Use this tool after each search to analyze results, detect missing pricing
    or community facts, and plan next steps systematically.

    Args:
        reflection: Detailed reflection on research progress, findings, gaps,
            and next steps.

    Returns:
        Confirmation that reflection was recorded for decision-making.
    """
    return f"Reflection recorded: {reflection}"
