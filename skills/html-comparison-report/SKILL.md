---
name: html-comparison-report
description: comparison_matrix.json 严格 Schema 规范与交互式 HTML 对比报告生成、核验流程。主控 Agent 在汇总数据并调用 render_comparison_html 前必须读取本技能。
---

# 交互式 HTML 对比报告生成规范

## 1. 数据-模板分离原则

**禁止在 Markdown 或最终回复中手写超长 HTML 代码！**
必须遵循以下流水线：
1. 将校验后的全部对比数据写入 `/<run_dir>/data/comparison_matrix.json`；
2. 调用 `render_comparison_html(matrix_path="/<run_dir>/data/comparison_matrix.json", output_path="/<run_dir>/output/comparison_report.html")`；
3. 将精简文字版结论与编号引用写入 `/<run_dir>/output/summary.md`；
4. 回读 `/<run_dir>/output/summary.md` 与 `/<run_dir>/research_request.md` 进行事实与引用核验。

## 2. `comparison_matrix.json` 严格 Schema

```json
{
  "title": "2026 主流 AI Coding Plan 深度对比调研报告",
  "subtitle": "多维度自动化调研 · 官方定价核验 · 开发者社区口碑汇总",
  "generated_at": "2026-12-08",
  "fx_rate_usd_to_cny": 7.25,
  "executive_summary": "一段精炼的核心结论，概括性价比梯队、国内直连选择与避坑建议。",
  "methodology_note": "价格以官方公开文档为准；黑盒窗口制产品不虚构精确 Token 数。",
  "recommendations": [
    {
      "scenario": "最佳性价比",
      "badge": "综合首选",
      "plan_id": "plan-slug",
      "plan_label": "Vendor Plan ($20/月)",
      "reason": "结合价格、配额透明度与口碑的一句话推荐理由"
    }
  ],
  "plans": [
    {
      "id": "plan-slug",
      "vendor": "Vendor",
      "plan_name": "Pro",
      "tagline": "一句话定位",
      "models_included": ["Model A", "Model B"],
      "ide_integration": ["VS Code", "CLI"],
      "context_window": "200K",
      "cn_direct_access": false,
      "cn_access_note": "需海外网络与 Visa/Mastercard",
      "quota": {
        "quota_type": "request",
        "official_description": "官方原文配额说明",
        "is_black_box": false,
        "included_amount": 300,
        "included_unit": "premium requests/month",
        "overage_policy": "超额按 $0.04/request 计费",
        "estimation_note": null
      },
      "cost": {
        "monthly_price_original": 10.0,
        "currency": "USD",
        "annual_monthly_price_original": 8.33,
        "monthly_usd": 10.0,
        "monthly_cny": 72.5,
        "unit_cost_label": "$3.33 / 100 requests（含 300 次）",
        "value_score": 84.5,
        "estimated_heavy_monthly_usd": 16.0
      },
      "community": {
        "sentiment_score": 7.8,
        "summary": "来自 Reddit / HN / V2EX / Linux.do 的中性口碑汇总。",
        "pros": ["优点1", "优点2"],
        "cons": ["槽点1", "槽点2"],
        "best_for": "适用人群描述",
        "citation_ids": [2, 3]
      },
      "citation_ids": [1]
    }
  ],
  "sources": [
    {
      "id": 1,
      "title": "Official Pricing Page",
      "url": "https://example.com/pricing",
      "category": "official"
    }
  ]
}
```

## 3. 质量校验清单

在调用 `render_comparison_html` 前确认：
- **引用编号统一**：所有子 Agent 返回的 URL 去重后按 `1, 2, 3...` 连续编号，每个 `plan.citation_ids` 和 `community.citation_ids` 中的编号都在 `sources` 中存在。
- **场景推荐卡片完整**：至少提供 3 张不同场景推荐卡片（如：最佳性价比、重度开发首选、国内直连首选），且 `plan_id` 必须匹配 `plans` 中的某一项。
- **严禁幻觉字段**：如果某字段在官方页面未公布，明确填写 `"未公开"` 或设置 `is_black_box: true`，不要猜测或编造。
- **若 `render_comparison_html` 返回 Schema 校验错误**：立即根据报错信息修正 `comparison_matrix.json` 后重试，直到成功生成 HTML。
