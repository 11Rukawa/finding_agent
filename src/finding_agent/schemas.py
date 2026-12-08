"""Pydantic schemas for Coding Plan comparison matrix and HTML report generation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


QuotaType = Literal["token", "request", "credit", "window", "unlimited", "hybrid"]


class SourceRef(BaseModel):
    """Numbered reference source for verifiable citations."""

    id: int = Field(..., ge=1, description="1-based sequential citation number.")
    title: str = Field(..., min_length=1, description="Title of the source page or post.")
    url: str = Field(..., min_length=1, description="Full URL of the source.")
    category: Literal["official", "community", "benchmark", "other"] = Field(
        default="other",
        description="Category of the source.",
    )


class QuotaSpec(BaseModel):
    """Transparent specification of a plan's quota and billing mechanism."""

    quota_type: QuotaType = Field(
        ...,
        description="Billing/quota model: token, request, credit, window, unlimited, or hybrid.",
    )
    official_description: str = Field(
        ...,
        min_length=1,
        description="Exact official wording of quota/rate limits (never fabricate hidden limits).",
    )
    is_black_box: bool = Field(
        default=False,
        description="True when the vendor does not publish an exact token/request cap.",
    )
    included_amount: float | None = Field(
        default=None,
        ge=0,
        description="Numeric included quota when explicitly published (e.g., 500 requests, 20M tokens).",
    )
    included_unit: str | None = Field(
        default=None,
        description="Unit for included_amount (e.g., 'requests/month', 'M tokens/month', 'USD credits').",
    )
    overage_policy: str = Field(
        default="未公开/按官方规则",
        description="What happens when quota is exceeded (throttle, pay-as-you-go, hard cap).",
    )
    estimation_note: str | None = Field(
        default=None,
        description="Explicit note when any figure is an estimate rather than an official spec.",
    )


class CostMetrics(BaseModel):
    """Deterministic cost and value metrics calculated by calculate_plan_metrics."""

    monthly_price_original: float = Field(..., ge=0, description="Original monthly price in billing currency.")
    currency: Literal["USD", "CNY"] = Field(default="USD", description="Billing currency.")
    annual_monthly_price_original: float | None = Field(
        default=None,
        ge=0,
        description="Effective monthly price when billed annually, if offered.",
    )
    monthly_usd: float = Field(..., ge=0, description="Normalized monthly price in USD.")
    monthly_cny: float = Field(..., ge=0, description="Normalized monthly price in CNY.")
    unit_cost_label: str = Field(
        default="N/A（官方未公开精确额度）",
        description="Human-readable unit cost (e.g., '$4.00 / 100 requests' or 'N/A（黑盒窗口制）').",
    )
    value_score: float = Field(
        ...,
        ge=0,
        le=100,
        description="Composite cost-effectiveness score (0-100).",
    )
    estimated_heavy_monthly_usd: float | None = Field(
        default=None,
        ge=0,
        description="Estimated monthly USD cost for a heavy developer including typical overage.",
    )


class CommunityReview(BaseModel):
    """Structured community sentiment synthesized from Reddit, HN, V2EX, Linux.do, GitHub."""

    sentiment_score: float = Field(
        ...,
        ge=0,
        le=10,
        description="Community sentiment score out of 10 based on gathered discussions.",
    )
    summary: str = Field(..., min_length=1, description="One-paragraph neutral synthesis of developer feedback.")
    pros: list[str] = Field(default_factory=list, description="Frequently praised strengths.")
    cons: list[str] = Field(default_factory=list, description="Frequently reported pain points (throttling, quality drop, billing traps).")
    best_for: str = Field(default="通用开发者", description="Developer persona that benefits most from this plan.")
    citation_ids: list[int] = Field(default_factory=list, description="Citation IDs backing the community review.")


class PlanItem(BaseModel):
    """A single Coding Plan tier being compared."""

    id: str = Field(..., min_length=1, description="Short unique slug, e.g. 'cursor-pro'.")
    vendor: str = Field(..., min_length=1, description="Vendor name, e.g. 'Cursor', 'Anthropic'.")
    plan_name: str = Field(..., min_length=1, description="Plan tier name, e.g. 'Pro', 'Max 5x'.")
    tagline: str = Field(default="", description="Short positioning phrase.")
    models_included: list[str] = Field(default_factory=list, description="Key LLMs included in this plan.")
    ide_integration: list[str] = Field(default_factory=list, description="Supported IDEs / CLIs (VS Code, JetBrains, CLI, etc.).")
    context_window: str = Field(default="未公开", description="Context window info or limits.")
    cn_direct_access: bool = Field(
        default=False,
        description="Whether the service is directly accessible and payable from mainland China without proxy.",
    )
    cn_access_note: str = Field(
        default="",
        description="Details on mainland China network/payment availability.",
    )
    quota: QuotaSpec
    cost: CostMetrics
    community: CommunityReview
    citation_ids: list[int] = Field(default_factory=list, description="Citation IDs for official pricing/specs.")


class RecommendationCard(BaseModel):
    """Top-level scenario recommendation highlighted at the top of the HTML report."""

    scenario: str = Field(..., min_length=1, description="Scenario label, e.g. '最佳性价比', '重度开发首选', '国内直连首选'.")
    badge: str = Field(default="推荐", description="Short badge label.")
    plan_id: str = Field(..., min_length=1, description="Matching PlanItem.id.")
    plan_label: str = Field(..., min_length=1, description="Display label, e.g. 'Cursor Pro ($20/月)'.")
    reason: str = Field(..., min_length=1, description="Concise, evidence-backed reason for this recommendation.")


class ComparisonReport(BaseModel):
    """Root schema for `/data/comparison_matrix.json` used to render the interactive HTML report."""

    title: str = Field(..., min_length=1, description="Report title.")
    subtitle: str = Field(
        default="多维度自动化调研 · 官方定价核验 · 开发者社区口碑汇总",
        description="Report subtitle.",
    )
    generated_at: str = Field(..., min_length=1, description="Report date/timestamp, e.g. '2026-12-08'.")
    fx_rate_usd_to_cny: float = Field(default=7.25, gt=0, description="USD to CNY exchange rate used.")
    executive_summary: str = Field(..., min_length=1, description="High-level takeaway paragraph.")
    methodology_note: str = Field(
        default="所有价格与配额以官方公开文档为准；对不公开精确 Token 上限的窗口制/动态额度方案，均标注官方口径与估算说明，严禁虚构参数。",
        description="Methodology and anti-hallucination disclosure.",
    )
    recommendations: list[RecommendationCard] = Field(default_factory=list)
    plans: list[PlanItem] = Field(..., min_length=1, description="List of compared Coding Plans.")
    sources: list[SourceRef] = Field(default_factory=list, description="Sequential numbered references.")

    @field_validator("sources")
    @classmethod
    def _sort_sources(cls, v: list[SourceRef]) -> list[SourceRef]:
        return sorted(v, key=lambda item: item.id)
