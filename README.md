# Finding Agent — AI Coding Plan 多维度自动化调研系统

> 基于 **`deepagents==0.7.8`** + **`agentseek-api[embedded]==0.2.3`** 构建的多 Agent 深度调研系统。  
> 自动完成 AI Coding Plan（Cursor、Claude Code / Anthropic、GitHub Copilot、Windsurf、智谱 GLM Coding Plan、通义灵码等）的**官方定价与配额核验**、**确定性性价比测算**、**开发者社区真实口碑聚合（Reddit / HN / V2EX / Linux.do / GitHub）**，并生成**单文件自包含交互式 HTML 对比报告**。

- **示例报告预览**：直接用浏览器打开 [examples/sample_comparison_report.html](examples/sample_comparison_report.html)

---

## 一、核心 DeepAgents 框架能力清单

本项目有机融合了 **5 项 DeepAgents 核心能力**（均为业务强需求驱动）：

| 能力 | DeepAgents 实现方式 | 代码落点 | 业务作用 |
| :--- | :--- | :--- | :--- |
| **1. 任务规划 (Planning)** | `TodoListMiddleware` | `src/finding_agent/agent.py` | 强制先拆解 5 阶段调研计划再执行，实时驱动前端 `Research Plan` 进度面板并防止虚报完成 |
| **2. 专业化子 Agent (Sub-agents)** | `create_deep_agent(..., subagents=[...])` | `src/finding_agent/agent.py`<br>`src/finding_agent/prompts.py` | 按职责拆分 `pricing-researcher`（官方定价与计算）与 `community-researcher`（社区口碑定向检索），支持并行委派与独立上下文隔离 |
| **3. 本地文件系统 (Filesystem)** | `FilesystemBackend(root_dir=WORKSPACE_DIR, virtual_mode=True)` | `src/finding_agent/agent.py`<br>`src/finding_agent/tools.py` | 按运行目录将需求、原始定价 JSON、社区口碑 MD、对比矩阵 JSON 与最终 HTML 真实落盘至 `workspace/`，离线可直接打开 |
| **4. 技能系统 (Skills)** | `skills=["/skills/"]`（`SkillsMiddleware` 渐进式披露） | `skills/pricing-benchmark/SKILL.md`<br>`skills/html-comparison-report/SKILL.md` | 将“性价比评估与黑盒口径规范”及“对比矩阵 Schema 与 HTML 报告规范”封装为可复用技能，按需加载、易于替换品类 |
| **5. 长期记忆 (Long-term Memory)** | `CompositeBackend` 将 `/memories/` 路由至 `StoreBackend` | `src/finding_agent/agent.py` | 跨会话记住用户的预算上限、主力 IDE、国内直连偏好与历史价格快照，实现个性化推荐 |

---

## 二、系统整体架构

```mermaid
flowchart TD
    User["用户输入调研需求<br/>(例: 对比 2026 主流 AI Coding Plan 性价比)"] --> Orchestrator

    subgraph Main["主控 Agent (Research Orchestrator)"]
        Orchestrator["1. TodoListMiddleware 任务规划<br/>2. 读取 /memories/ 偏好与 /skills/ 规范<br/>3. 写入 /<run_dir>/research_request.md"]
    end

    Orchestrator -->|并行分发 task| P1["子 Agent 1: pricing-researcher<br/>检索官方定价/配额/模型权限<br/>调用 calculate_plan_metrics 确定性测算"]
    Orchestrator -->|并行分发 task| P2["子 Agent 2: community-researcher<br/>include_domains 定向检索 Reddit / HN / V2EX / Linux.do<br/>提炼好评、高频槽点与原帖链接"]

    P1 -->|落盘 JSON| FS[("本地文件系统<br/>workspace/<run_dir>/")]
    P2 -->|落盘 MD| FS

    FS --> Synth["主控 Agent 汇总校验<br/>1. 统一去重引用编号 [1..N]<br/>2. 写入 data/comparison_matrix.json<br/>3. 调用 render_comparison_html 渲染页面"]
    Synth --> HTML["产出 output/comparison_report.html<br/>+ output/summary.md"]
    Synth --> Done["回读核验并更新全部 Todo 为 completed"]
```

---

## 三、关键工具与工程防坑设计

| 工具名 | 位置 | 核心设计亮点 |
| :--- | :--- | :--- |
| **`tavily_search`** | `src/finding_agent/tools.py` | 支持 `include_domains` 定向检索开发者论坛；遇到 Reddit / Linux.do / V2EX 的 403 或 Cloudflare 反爬时**自动回退 Tavily 索引摘要**；单页内容截断至 `6000` 字符防止上下文爆炸 |
| **`calculate_plan_metrics`** | `src/finding_agent/tools.py` | 确定性 Python 性价比计算：支持 USD/CNY 自动折算、重度超额成本估算、0–100 综合评分拆解，并对黑盒时间窗口制套餐诚实标注 `N/A`，杜绝 LLM 算术幻觉与虚构 Token 上限 |
| **`render_comparison_html`** | `src/finding_agent/tools.py`<br>`src/finding_agent/html_template.py` | 数据-模板分离：用 Pydantic (`schemas.py`) 严格校验 `comparison_matrix.json`，渲染**零外部 CDN 依赖的单文件交互式 HTML**（含深浅色切换、场景推荐卡片、预算滑块/国内直连/黑盒口径筛选排序、纯 SVG 对比柱状图、折叠式社区口碑与可点击编号引用） |
| **`think_tool`** | `src/finding_agent/tools.py` | 搜索后反思停顿，评估信息充分度与搜索缺口，控制工具调用预算 |

---

## 四、项目目录结构

```text
finding_agent/
├── src/finding_agent/
│   ├── agent.py                 # DeepAgents 主图（Planning + Subagents + CompositeBackend + Skills + StoreBackend）
│   ├── tools.py                 # tavily_search（降级+截断）+ calculate_plan_metrics + render_comparison_html + think_tool
│   ├── prompts.py               # 主控 Agent、pricing-researcher、community-researcher 提示词
│   ├── schemas.py               # Pydantic v2 对比矩阵数据结构校验
│   ├── html_template.py         # 单文件自包含交互式 HTML 对比页模板
│   └── cli.py                   # 命令行一键运行入口（支持 --open 自动打开 HTML）
├── skills/
│   ├── pricing-benchmark/
│   │   └── SKILL.md             # 性价比评估口径与防幻觉规范
│   └── html-comparison-report/
│       └── SKILL.md             # comparison_matrix.json Schema 与报告核验规范
├── frontend/                    # React 实时流式前端（展示 Todo 规划与子 Agent 卡片）
├── workspace/                   # FilesystemBackend 本地落盘目录
├── examples/
│   └── sample_comparison_report.html  # 预生成的交互式 HTML 对比页示例
├── tests/
│   ├── test_planning.py         # Planning 状态流测试
│   ├── test_model_config.py     # 模型配置与并行工具调用开关测试
│   ├── test_tools.py            # 计算器、Tavily 反爬降级、HTML 渲染与安全路径单测
│   ├── test_research_flow.py    # 全链路端到端 ScriptedModel 测试（5 项能力联合验证）
│   └── test_api_planning.py     # AgentSeek API 实时流式推送集成测试
├── pyproject.toml
├── langgraph.json
└── .env.example
```

---

## 五、快速开始

### 1. 环境准备与依赖安装

```bash
# 1. 安装 Python 依赖（需 Python 3.12+ 与 uv）
uv sync

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env，填入你的模型 API Key（如 OPENAI_API_KEY / ANTHROPIC_API_KEY / GOOGLE_API_KEY）
# 以及 TAVILY_API_KEY（https://app.tavily.com）
```

> 提示：`.env.example` 已默认设置 `AGENTSEEK_PARALLEL_TOOL_CALLS=true`，以充分发挥 `pricing-researcher` 与 `community-researcher` 并行调研的优势。

### 2. 运行自动化测试验证（无需真实 API Key）

```bash
uv run --frozen pytest tests -v
```

### 3. 方式 A：CLI 一键启动调研并自动打开 HTML 报告

```bash
uv run finding-agent "帮我调研 2026 年主流 AI Coding Plan（Cursor Pro、Claude Code、GitHub Copilot Pro、Windsurf Pro、智谱 GLM Coding Plan、通义灵码）的官方订阅价格、Token/额度性价比以及 Reddit/V2EX/Linux.do 的真实开发者评价，最后生成一个交互式 HTML 对比页面。" --open
```

运行完成后，所有过程文件与最终交付物均会落盘在 `workspace/coding_plans_<日期>/` 下：
- `research_request.md` — 需求与候选清单
- `data/pricing_raw.json` — 官方定价与配额原始结构化数据
- `data/community_reviews.md` — 开发者社区口碑汇总
- `data/comparison_matrix.json` — 最终校验后的对比矩阵
- `output/summary.md` — 精简文字结论与引用列表
- `output/comparison_report.html` — 单文件交互式 HTML 对比页

### 4. 方式 B：Web UI 交互式运行（AgentSeek API + React 前端）

```bash
# 终端 1：启动 AgentSeek API 后端
uv run agentseek-api dev

# 终端 2：启动 React 前端
cd frontend && npm install && npm run dev
```

打开浏览器访问前端地址，即可在对话界面实时查看 **Research Plan 待办进度** 与 **Sub-agent 并行执行卡片**。

---

## 六、已知局限与扩展方向

- **黑盒配额产品不可精确折算单价**：部分订阅制工具（如按 5 小时滚动窗口或动态额度）不公开精确 Token 上限，本系统会显式标注“黑盒/动态口径”而不强行估算。
- **轻松扩展至其他调研品类**：得益于 DeepAgents 的 **Skills** 与 **数据-模板分离** 架构，只需替换 `skills/` 中的评估技能（例如改为云 GPU 租赁对比、向量数据库选型、SaaS 工具对比）并微调 `schemas.py`，即可快速复用到任意多维对比调研场景。
- **长期记忆持久化升级**：当前默认使用 `InMemoryStore`（进程内跨线程共享），生产部署时可将 `build_graph(..., store=...)` 替换为持久化 `BaseStore`（如 PostgreSQL / SQLite Store）。
