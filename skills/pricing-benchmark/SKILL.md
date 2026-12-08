---
name: pricing-benchmark
description: Coding Plan 订阅价格、配额口径、多币种折算与性价比评估方法论。在进行 AI 编程工具定价调研、额度核验和成本对比时必须遵循本技能规范。
---

# Coding Plan 性价比评估与核验规范

## 1. 必采标准化维度

对每一个候选 Coding Plan，必须采集并核验以下字段：

1. **产品与套餐层级**：厂商名 + 套餐名（如 Cursor Pro / Claude Pro / Claude Max 5x / GitHub Copilot Pro / Windsurf Pro / 智谱 GLM Coding Plan / 通义灵码专业版等）。
2. **价格与币种**：月付原价、年付折合月价、原始币种（`USD` 或 `CNY`）。统一按 `1 USD = 7.25 CNY` 折算，**禁止口算**，必须调用 `calculate_plan_metrics` 工具计算。
3. **支持模型与上下文**：明确列举可用主力编程模型（如 Claude Sonnet/Opus、GPT-4.1/5、Gemini Pro、DeepSeek、GLM-4.x、Qwen3-Coder 等）及官方标注的上下文窗口限制。
4. **配额与计费口径（核心防幻觉规范）**：
   - `token`：明确给出每月 Token 额度（如 `20M tokens/month`）。
   - `request`：明确给出每月请求/Premium Requests 次数（如 `300 premium requests/month`）。
   - `credit`：明确给出每月美元额度或积分池（如 `$20 usage credit pool`）。
   - `window`：按滚动时间窗口（如每 5 小时动态窗口）限制，不公开精确 Token 上限。
   - `unlimited`：标称不限量但受公平使用策略（FUP）或慢速队列约束。
   - **红线要求**：对于 `window` 或官方未公开精确 Token 上限的套餐，必须将 `is_black_box` 设为 `true`，在 `official_description` 中原样写明官方口径，并在 `estimation_note` 中说明估算依据；**严禁编造未公开的精确 Token 数字**。
5. **超额规则**：超额后是降速排队、硬截断、还是按量付费（及超额单价）。
6. **国内可用性与支付**：是否支持中国大陆直连访问、是否支持支付宝/微信/国内银行卡支付。
7. **IDE / CLI 集成**：支持的客户端（VS Code、JetBrains、独立 IDE、终端 CLI 等）。

## 2. 使用强度成本估算模型

- **轻度开发者**：月消耗在基础套餐配额内（`multiplier = 1.0`），实际支出 = 基础月费。
- **中度开发者**：日常全职编码，偶尔触发高阶模型或长上下文（`multiplier = 1.2`）。
- **重度开发者**：高频 Agent / 多文件重构 / CLI 自动化（`multiplier = 1.5`），若存在明确超额单价，需传入 `overage_unit_price_usd` 由 `calculate_plan_metrics` 计算 `estimated_heavy_monthly_usd`。

## 3. 确定性计算调用要求

每个方案在落盘 `/<run_dir>/data/pricing_raw.json` 前，必须调用一次 `calculate_plan_metrics`：
- 获取确定性的 `monthly_usd`、`monthly_cny`、`unit_cost_label`、`estimated_heavy_monthly_usd` 与 `value_score`。
- 若后续汇总了社区口碑分（`community_sentiment` 0–10），主控 Agent 应在生成最终 `comparison_matrix.json` 前结合真实口碑分重新调用 `calculate_plan_metrics` 更新最终 `value_score`。
