"""Unit tests for calculate_plan_metrics, tavily_search fallback/truncation, and HTML rendering."""

from __future__ import annotations

import json

import httpx
import pytest

from finding_agent import tools
from finding_agent.tools import (
    MAX_RESULT_CHARS,
    calculate_plan_metrics,
    render_comparison_html,
    set_workspace_dir,
    tavily_search,
)


def _sample_matrix() -> dict:
    return {
        "title": "2026 AI Coding Plan 对比测试报告",
        "subtitle": "自动化测试验证",
        "generated_at": "2026-12-08",
        "fx_rate_usd_to_cny": 7.25,
        "executive_summary": "测试结论：Cursor 与 GLM 各有优势。",
        "methodology_note": "黑盒口径不编造精确 Token。",
        "recommendations": [
            {
                "scenario": "最佳性价比",
                "badge": "综合首选",
                "plan_id": "glm-lite",
                "plan_label": "智谱 GLM Coding Plan Lite (¥20/月)",
                "reason": "国内直连且价格极低。",
            }
        ],
        "plans": [
            {
                "id": "cursor-pro",
                "vendor": "Cursor",
                "plan_name": "Pro",
                "tagline": "AI 原生 IDE 标杆",
                "models_included": ["Claude Sonnet", "GPT-4.1"],
                "ide_integration": ["Cursor IDE"],
                "context_window": "200K",
                "cn_direct_access": False,
                "cn_access_note": "需海外网络与国际卡",
                "quota": {
                    "quota_type": "credit",
                    "official_description": "$20/月包含 $20 使用额度池",
                    "is_black_box": False,
                    "included_amount": 20.0,
                    "included_unit": "USD credits",
                    "overage_policy": "按量付费或切换 Auto 模式",
                    "estimation_note": None,
                },
                "cost": {
                    "monthly_price_original": 20.0,
                    "currency": "USD",
                    "annual_monthly_price_original": 16.0,
                    "monthly_usd": 20.0,
                    "monthly_cny": 145.0,
                    "unit_cost_label": "含 20 USD credits（1.00x 账面额度）",
                    "value_score": 81.5,
                    "estimated_heavy_monthly_usd": 35.0,
                },
                "community": {
                    "sentiment_score": 8.0,
                    "summary": "Tab 补全与 Agent 体验领先，但新计费池引发重度用户担忧。",
                    "pros": ["Tab 补全流畅", "多文件编辑体验好"],
                    "cons": ["重度使用容易超额"],
                    "best_for": "主力 IDE 开发者",
                    "citation_ids": [2],
                },
                "citation_ids": [1],
            },
            {
                "id": "glm-lite",
                "vendor": "智谱 AI",
                "plan_name": "GLM Coding Plan Lite",
                "tagline": "国内高性价比直连方案",
                "models_included": ["GLM-4.7"],
                "ide_integration": ["VS Code", "CLI"],
                "context_window": "128K",
                "cn_direct_access": True,
                "cn_access_note": "国内直连，支持支付宝/微信",
                "quota": {
                    "quota_type": "window",
                    "official_description": "每 5 小时滚动窗口动态配额",
                    "is_black_box": True,
                    "included_amount": None,
                    "included_unit": None,
                    "overage_policy": "窗口内超限后等待重置",
                    "estimation_note": "官方未公布精确 Token 上限",
                },
                "cost": {
                    "monthly_price_original": 20.0,
                    "currency": "CNY",
                    "annual_monthly_price_original": 16.0,
                    "monthly_usd": 2.76,
                    "monthly_cny": 20.0,
                    "unit_cost_label": "N/A（黑盒时间窗口制，未公开精确 Token 上限）",
                    "value_score": 88.2,
                    "estimated_heavy_monthly_usd": 2.76,
                },
                "community": {
                    "sentiment_score": 8.2,
                    "summary": "V2EX 与 Linux.do 普遍认可其极致性价比与国内直连稳定性。",
                    "pros": ["价格极低", "国内直连无痛支付"],
                    "cons": ["复杂架构重构弱于顶级 Claude 模型"],
                    "best_for": "国内开发者与日常编码",
                    "citation_ids": [2],
                },
                "citation_ids": [1],
            },
        ],
        "sources": [
            {
                "id": 1,
                "title": "Official Pricing",
                "url": "https://example.com/pricing",
                "category": "official",
            },
            {
                "id": 2,
                "title": "Developer Discussion",
                "url": "https://v2ex.com/t/123456",
                "category": "community",
            },
        ],
    }


def test_calculate_plan_metrics_usd_request_and_overage():
    raw = calculate_plan_metrics.invoke(
        {
            "plan_name": "GitHub Copilot Pro",
            "monthly_price": 10.0,
            "currency": "USD",
            "quota_type": "request",
            "included_amount": 300.0,
            "included_unit": "premium requests/month",
            "overage_unit_price_usd": 0.04,
            "estimated_heavy_usage_multiplier": 1.5,
            "is_black_box": False,
            "has_frontier_models": True,
            "cn_direct_access": False,
            "community_sentiment": 7.8,
            "fx_rate": 7.25,
        }
    )
    data = json.loads(raw)
    assert data["monthly_usd"] == 10.0
    assert data["monthly_cny"] == 72.5
    assert data["estimated_heavy_monthly_usd"] == 16.0
    assert "3.33 / 100 requests" in data["unit_cost_label"]
    assert 0 <= data["value_score"] <= 100


def test_calculate_plan_metrics_cny_black_box_window():
    raw = calculate_plan_metrics.invoke(
        {
            "plan_name": "GLM Coding Plan",
            "monthly_price": 20.0,
            "currency": "CNY",
            "quota_type": "window",
            "is_black_box": True,
            "cn_direct_access": True,
            "fx_rate": 7.25,
        }
    )
    data = json.loads(raw)
    assert data["monthly_cny"] == 20.0
    assert data["monthly_usd"] == round(20.0 / 7.25, 2)
    assert "黑盒时间窗口制" in data["unit_cost_label"]


def test_tavily_search_fallback_on_403_and_truncation(monkeypatch):
    captured_kwargs = {}

    class FakeTavilyClient:
        def search(self, query, **kwargs):
            captured_kwargs["query"] = query
            captured_kwargs.update(kwargs)
            return {
                "results": [
                    {
                        "title": "Reddit Thread on Cursor",
                        "url": "https://reddit.com/r/cursor/comments/abc",
                        "content": "Real developer feedback from Reddit about Cursor pricing.",
                    },
                    {
                        "title": "Long Pricing Doc",
                        "url": "https://example.com/long-doc",
                        "content": "Fallback snippet",
                    },
                ]
            }

    class FakeResponse:
        def __init__(self, status_code: int, text: str):
            self.status_code = status_code
            self.text = text

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError(
                    "403 Forbidden",
                    request=httpx.Request("GET", "https://reddit.com"),
                    response=httpx.Response(self.status_code),
                )

    def fake_get(url, **kwargs):
        if "reddit.com" in url:
            return FakeResponse(403, "Access Denied")
        return FakeResponse(200, "<html><body><p>" + ("A" * (MAX_RESULT_CHARS + 2000)) + "</p></body></html>")

    monkeypatch.setattr(tools, "_get_tavily_client", lambda: FakeTavilyClient())
    monkeypatch.setattr(httpx, "get", fake_get)

    output = tavily_search.invoke(
        {
            "query": "Cursor Pro review 2026",
            "include_domains": ["reddit.com", "v2ex.com"],
        }
    )
    assert captured_kwargs["include_domains"] == ["reddit.com", "v2ex.com"]
    assert "Real developer feedback from Reddit about Cursor pricing." in output
    assert "Tavily fallback" in output
    assert f"Truncated to {MAX_RESULT_CHARS} chars" in output


def test_render_comparison_html_success_and_validation(tmp_path):
    set_workspace_dir(tmp_path)
    try:
        matrix_file = tmp_path / "run_1" / "data" / "comparison_matrix.json"
        matrix_file.parent.mkdir(parents=True, exist_ok=True)
        matrix_file.write_text(json.dumps(_sample_matrix(), ensure_ascii=False), encoding="utf-8")

        result = render_comparison_html.invoke(
            {
                "matrix_path": "/run_1/data/comparison_matrix.json",
                "output_path": "/run_1/output/comparison_report.html",
            }
        )
        assert "Successfully rendered interactive HTML comparison report!" in result

        html_file = tmp_path / "run_1" / "output" / "comparison_report.html"
        assert html_file.exists()
        html_text = html_file.read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in html_text
        assert "2026 AI Coding Plan 对比测试报告" in html_text
        assert "智谱 AI" in html_text
        assert "Cursor" in html_text
        assert 'id="source-1"' in html_text
        assert "<svg" in html_text

        # Invalid schema should return a clear error rather than crashing
        bad_file = tmp_path / "run_1" / "data" / "bad.json"
        bad_file.write_text(json.dumps({"title": "Missing plans"}), encoding="utf-8")
        err = render_comparison_html.invoke(
            {
                "matrix_path": "/run_1/data/bad.json",
                "output_path": "/run_1/output/bad.html",
            }
        )
        assert "Schema validation failed" in err

        # Path traversal must be rejected
        traversal = render_comparison_html.invoke(
            {
                "matrix_path": "/../outside.json",
                "output_path": "/run_1/output/x.html",
            }
        )
        assert "Path error" in traversal
    finally:
        set_workspace_dir(None)
