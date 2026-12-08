"""End-to-end scripted flow verifying all 5 DeepAgents capabilities together:
Planning + Sub-agents + FilesystemBackend + Skills + StoreBackend Memory.
"""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from scripted_model import ScriptedModel, call

from finding_agent.agent import build_graph
from finding_agent.tools import set_workspace_dir


def test_end_to_end_deepagents_flow(tmp_path):
    """Verify planning, skills discovery, memory persistence, subagent delegation, disk files, and HTML output."""
    matrix_payload = {
        "title": "端到端测试 Coding Plan 对比报告",
        "subtitle": "Scripted E2E",
        "generated_at": "2026-12-08",
        "fx_rate_usd_to_cny": 7.25,
        "executive_summary": "端到端链路验证通过。",
        "recommendations": [
            {
                "scenario": "最佳性价比",
                "badge": "推荐",
                "plan_id": "copilot-pro",
                "plan_label": "GitHub Copilot Pro ($10/月)",
                "reason": "月费低且额度透明。",
            }
        ],
        "plans": [
            {
                "id": "copilot-pro",
                "vendor": "GitHub",
                "plan_name": "Copilot Pro",
                "tagline": "性价比稳健的 IDE 助手",
                "models_included": ["Claude Sonnet", "GPT-4.1"],
                "ide_integration": ["VS Code", "JetBrains"],
                "context_window": "128K",
                "cn_direct_access": False,
                "cn_access_note": "需海外支付方式",
                "quota": {
                    "quota_type": "request",
                    "official_description": "300 premium requests/month",
                    "is_black_box": False,
                    "included_amount": 300.0,
                    "included_unit": "premium requests/month",
                    "overage_policy": "$0.04 / extra request",
                    "estimation_note": None,
                },
                "cost": {
                    "monthly_price_original": 10.0,
                    "currency": "USD",
                    "annual_monthly_price_original": 8.33,
                    "monthly_usd": 10.0,
                    "monthly_cny": 72.5,
                    "unit_cost_label": "$3.33 / 100 requests（含 300 次）",
                    "value_score": 86.0,
                    "estimated_heavy_monthly_usd": 16.0,
                },
                "community": {
                    "sentiment_score": 7.8,
                    "summary": "稳定可靠，适合日常编码。",
                    "pros": ["价格实惠", "IDE 兼容性强"],
                    "cons": ["高级模型请求次数有限"],
                    "best_for": "预算敏感的全职开发者",
                    "citation_ids": [1],
                },
                "citation_ids": [1],
            }
        ],
        "sources": [
            {
                "id": 1,
                "title": "GitHub Copilot Plans",
                "url": "https://github.com/features/copilot/plans",
                "category": "official",
            }
        ],
    }

    # Note: In create_deep_agent, subagents inherit the same model object when
    # no separate model is specified in the SubAgent dict. So the ScriptedModel
    # serves replies sequentially across orchestrator -> subagent -> orchestrator!
    model = ScriptedModel(
        replies=[
            # 1. Orchestrator: Planning (TodoListMiddleware)
            call(
                "write_todos",
                {
                    "todos": [
                        {"content": "写入需求与偏好", "status": "in_progress"},
                        {"content": "委派子 Agent 调研定价", "status": "pending"},
                        {"content": "生成 HTML 对比报告", "status": "pending"},
                    ]
                },
                "todo-1",
            ),
            # 2. Orchestrator: Save request to FilesystemBackend + save preference to StoreBackend (/memories/)
            call(
                "write_file",
                {
                    "file_path": "/run_e2e/research_request.md",
                    "content": "# Research Request\nCompare GitHub Copilot Pro.\n",
                },
                "wf-req",
            ),
            call(
                "write_file",
                {
                    "file_path": "/memories/user_preferences.md",
                    "content": "预算 $20/月以内，主力 VS Code。",
                },
                "wf-mem",
            ),
            # 3. Orchestrator: Delegate to specialized sub-agent `pricing-researcher`
            call(
                "task",
                {
                    "subagent_type": "pricing-researcher",
                    "description": "调研 GitHub Copilot Pro 官方定价并写入 /run_e2e/data/pricing_raw.json",
                },
                "sub-pricing",
            ),
            # 4. Sub-agent (`pricing-researcher`): writes raw pricing JSON to local disk
            call(
                "write_file",
                {
                    "file_path": "/run_e2e/data/pricing_raw.json",
                    "content": json.dumps({"vendor": "GitHub", "monthly_usd": 10.0}),
                },
                "sub-wf",
            ),
            # 5. Sub-agent returns concise summary to orchestrator
            AIMessage(content="已完成 GitHub Copilot Pro 定价调研并写入 /run_e2e/data/pricing_raw.json。"),
            # 6. Orchestrator: Writes comparison_matrix.json
            call(
                "write_file",
                {
                    "file_path": "/run_e2e/data/comparison_matrix.json",
                    "content": json.dumps(matrix_payload, ensure_ascii=False),
                },
                "wf-matrix",
            ),
            # 7. Orchestrator: Calls render_comparison_html tool
            call(
                "render_comparison_html",
                {
                    "matrix_path": "/run_e2e/data/comparison_matrix.json",
                    "output_path": "/run_e2e/output/comparison_report.html",
                },
                "render-html",
            ),
            # 8. Orchestrator: Marks all todos completed
            call(
                "write_todos",
                {
                    "todos": [
                        {"content": "写入需求与偏好", "status": "completed"},
                        {"content": "委派子 Agent 调研定价", "status": "completed"},
                        {"content": "生成 HTML 对比报告", "status": "completed"},
                    ]
                },
                "todo-done",
            ),
            # 9. Final answer
            AIMessage(content="调研已完成，交互式 HTML 报告已生成至 /run_e2e/output/comparison_report.html。"),
        ]
    )

    store = InMemoryStore()
    graph = build_graph(
        model,
        checkpointer=InMemorySaver(),
        store=store,
        workspace_dir=tmp_path,
    )
    try:
        result = graph.invoke(
            {"messages": [{"role": "user", "content": "帮我调研 GitHub Copilot Pro 并生成 HTML 对比报告"}]},
            {"configurable": {"thread_id": "e2e-thread-1"}},
        )

        # 1. Planning verified
        assert all(t["status"] == "completed" for t in result["todos"])

        # 2. Skills loaded via SkillsMiddleware progressive disclosure (in state + injected into prompt)
        state_values = graph.get_state({"configurable": {"thread_id": "e2e-thread-1"}}).values
        skills_meta = state_values.get("skills_metadata") or []
        skill_names = {s["name"] for s in skills_meta}
        assert {"pricing-benchmark", "html-comparison-report"}.issubset(skill_names)
        assert "pricing-benchmark" in model.prompts[0]
        assert "html-comparison-report" in model.prompts[0]

        # 3. FilesystemBackend persisted request, subagent data, matrix JSON, and HTML on local disk
        assert (tmp_path / "run_e2e" / "research_request.md").exists()
        assert (tmp_path / "run_e2e" / "data" / "pricing_raw.json").exists()
        assert (tmp_path / "run_e2e" / "data" / "comparison_matrix.json").exists()
        html_path = tmp_path / "run_e2e" / "output" / "comparison_report.html"
        assert html_path.exists()
        html_content = html_path.read_text(encoding="utf-8")
        assert "GitHub" in html_content
        assert "Copilot Pro" in html_content

        # 4. Long-term Memory persisted in StoreBackend under ("finding_agent", "memories")
        mem_items = list(store.search(("finding_agent", "memories")))
        assert len(mem_items) == 1
        assert "VS Code" in str(mem_items[0].value)
    finally:
        set_workspace_dir(None)
