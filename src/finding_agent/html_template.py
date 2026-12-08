"""Self-contained interactive HTML comparison report renderer.

Generates a single offline-ready HTML file with zero external CDN dependencies:
- Light / dark theme toggle
- Top scenario recommendation cards
- Interactive filter & sort controls (search, max budget, CN direct access, quota type)
- Full comparison matrix table with clickable inline citations
- Pure SVG bar charts for Monthly Cost (USD) and Value Score (0-100)
- Collapsible community sentiment cards (Pros / Cons / Best For)
- Numbered verifiable sources section
"""

from __future__ import annotations

import html
import json
from typing import Iterable

from finding_agent.schemas import ComparisonReport, PlanItem, SourceRef


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _format_citations(ids: Iterable[int]) -> str:
    unique_ids = sorted({i for i in ids if i >= 1})
    if not unique_ids:
        return ""
    links = [
        f'<a class="cite-link" href="#source-{cid}" title="查看来源 [{cid}]">[{cid}]</a>'
        for cid in unique_ids
    ]
    return " " + "".join(links)


def _render_svg_bar_chart(
    items: list[tuple[str, float, str, str]],
    *,
    title: str,
    subtitle: str,
    max_value: float,
) -> str:
    """Render a responsive pure-SVG horizontal bar chart."""
    if not items:
        return ""
    bar_height = 28
    row_gap = 14
    top_pad = 12
    bottom_pad = 12
    label_width = 175
    value_width = 96
    bar_area_width = 360
    total_width = label_width + bar_area_width + value_width
    total_height = top_pad + len(items) * (bar_height + row_gap) + bottom_pad
    safe_max = max(max_value, 1.0)

    rows_svg: list[str] = []
    for idx, (label, val, display_val, color) in enumerate(items):
        y = top_pad + idx * (bar_height + row_gap)
        ratio = max(0.0, min(1.0, val / safe_max))
        w = max(4.0, ratio * bar_area_width)
        short_label = label if len(label) <= 22 else label[:21] + "…"
        rows_svg.append(
            f'<g transform="translate(0, {y})">'
            f'<text x="{label_width - 10}" y="{bar_height / 2 + 5}" text-anchor="end" '
            f'class="svg-label">{_esc(short_label)}</text>'
            f'<rect x="{label_width}" y="2" width="{bar_area_width}" height="{bar_height - 4}" '
            f'rx="6" class="svg-track"/>'
            f'<rect x="{label_width}" y="2" width="{w:.1f}" height="{bar_height - 4}" '
            f'rx="6" fill="{color}"/>'
            f'<text x="{label_width + bar_area_width + 10}" y="{bar_height / 2 + 5}" '
            f'class="svg-value">{_esc(display_val)}</text>'
            f"</g>"
        )

    return (
        f'<div class="chart-card">'
        f'<div class="chart-header"><h3>{_esc(title)}</h3><p>{_esc(subtitle)}</p></div>'
        f'<svg viewBox="0 0 {total_width} {total_height}" class="bar-svg" role="img" '
        f'aria-label="{_esc(title)}">'
        + "".join(rows_svg)
        + "</svg></div>"
    )


def _render_recommendations(report: ComparisonReport) -> str:
    if not report.recommendations:
        return ""
    cards: list[str] = []
    for rec in report.recommendations:
        cards.append(
            f'<article class="rec-card" data-plan-id="{_esc(rec.plan_id)}">'
            f'<div class="rec-top">'
            f'<span class="rec-scenario">{_esc(rec.scenario)}</span>'
            f'<span class="rec-badge">{_esc(rec.badge)}</span>'
            f"</div>"
            f'<h3 class="rec-plan">{_esc(rec.plan_label)}</h3>'
            f'<p class="rec-reason">{_esc(rec.reason)}</p>'
            f'<a class="rec-jump" href="#plan-{_esc(rec.plan_id)}">查看详细参数与口碑 →</a>'
            f"</article>"
        )
    return (
        '<section class="section">'
        '<div class="section-head"><h2>场景化推荐</h2>'
        '<span class="section-sub">基于官方配额、性价比测算与社区口碑综合给出</span></div>'
        f'<div class="rec-grid">{"".join(cards)}</div>'
        "</section>"
    )


def _render_plan_row(plan: PlanItem) -> str:
    models_html = "".join(
        f'<span class="chip">{_esc(m)}</span>' for m in plan.models_included[:6]
    ) or '<span class="muted">未列明</span>'
    ide_html = "".join(
        f'<span class="chip chip-soft">{_esc(ide)}</span>' for ide in plan.ide_integration[:4]
    )

    annual_note = ""
    if plan.cost.annual_monthly_price_original is not None:
        sym = "¥" if plan.cost.currency == "CNY" else "$"
        annual_note = (
            f'<div class="subtext">年付折合 {sym}{plan.cost.annual_monthly_price_original:.2f}/月</div>'
        )

    heavy_note = ""
    if plan.cost.estimated_heavy_monthly_usd is not None:
        heavy_note = (
            f'<div class="subtext">重度预估 ~${plan.cost.estimated_heavy_monthly_usd:.1f}/月</div>'
        )

    black_box_badge = (
        '<span class="badge badge-warn">黑盒/动态口径</span>'
        if plan.quota.is_black_box
        else '<span class="badge badge-ok">公开明确额度</span>'
    )
    est_note = (
        f'<div class="subtext est-note">估算说明：{_esc(plan.quota.estimation_note)}</div>'
        if plan.quota.estimation_note
        else ""
    )

    cn_badge = (
        '<span class="badge badge-ok">支持直连</span>'
        if plan.cn_direct_access
        else '<span class="badge badge-muted">需国际网络/支付</span>'
    )
    cn_note = (
        f'<div class="subtext">{_esc(plan.cn_access_note)}</div>'
        if plan.cn_access_note
        else ""
    )

    score = plan.cost.value_score
    score_color = "#10b981" if score >= 80 else "#3b82f6" if score >= 65 else "#f59e0b"
    sentiment = plan.community.sentiment_score
    cites = _format_citations(plan.citation_ids)

    search_blob = " ".join(
        [
            plan.vendor,
            plan.plan_name,
            plan.tagline,
            " ".join(plan.models_included),
            " ".join(plan.ide_integration),
            plan.quota.official_description,
            plan.community.best_for,
        ]
    ).lower()

    return (
        f'<tr id="plan-{_esc(plan.id)}" class="plan-row" '
        f'data-search="{_esc(search_blob)}" '
        f'data-usd="{plan.cost.monthly_usd:.2f}" '
        f'data-score="{score:.2f}" '
        f'data-sentiment="{sentiment:.2f}" '
        f'data-cn="{str(plan.cn_direct_access).lower()}" '
        f'data-blackbox="{str(plan.quota.is_black_box).lower()}">'
        f"<td>"
        f'<div class="plan-title"><strong>{_esc(plan.vendor)}</strong> · {_esc(plan.plan_name)}{cites}</div>'
        f'<div class="subtext">{_esc(plan.tagline)}</div>'
        f'<div class="chip-row">{ide_html}</div>'
        f"</td>"
        f'<td class="num-col">'
        f'<div class="price-main">${plan.cost.monthly_usd:.2f}<span>/月</span></div>'
        f'<div class="price-cny">≈ ¥{plan.cost.monthly_cny:.0f}/月</div>'
        f"{annual_note}{heavy_note}"
        f"</td>"
        f'<td><div class="chip-row">{models_html}</div>'
        f'<div class="subtext">上下文：{_esc(plan.context_window)}</div></td>'
        f"<td>"
        f'<div class="quota-top">{black_box_badge} <span class="quota-type">{_esc(plan.quota.quota_type)}</span></div>'
        f'<div class="quota-desc">{_esc(plan.quota.official_description)}</div>'
        f'<div class="subtext">超额规则：{_esc(plan.quota.overage_policy)}</div>'
        f"{est_note}"
        f"</td>"
        f"<td>"
        f'<div class="score-wrap">'
        f'<span class="score-num" style="color:{score_color}">{score:.0f}</span>'
        f'<div class="score-bar"><div style="width:{min(100, max(0, score)):.1f}%;background:{score_color}"></div></div>'
        f"</div>"
        f'<div class="subtext">{_esc(plan.cost.unit_cost_label)}</div>'
        f"</td>"
        f"<td>{cn_badge}{cn_note}</td>"
        f'<td class="num-col">'
        f'<div class="sentiment-pill">{sentiment:.1f} / 10</div>'
        f'<div class="subtext">{_esc(plan.community.best_for)}</div>'
        f"</td>"
        f"</tr>"
    )


def _render_community_cards(plans: list[PlanItem]) -> str:
    cards: list[str] = []
    for idx, plan in enumerate(plans):
        pros = "".join(f"<li>{_esc(p)}</li>" for p in plan.community.pros) or "<li>暂无明确高频好评</li>"
        cons = "".join(f"<li>{_esc(c)}</li>" for c in plan.community.cons) or "<li>暂无明确高频吐槽</li>"
        cites = _format_citations(plan.community.citation_ids)
        open_attr = " open" if idx < 3 else ""
        cards.append(
            f'<details class="community-card"{open_attr} data-plan-id="{_esc(plan.id)}">'
            f"<summary>"
            f'<div class="comm-head">'
            f'<span class="comm-title">{_esc(plan.vendor)} · {_esc(plan.plan_name)}</span>'
            f'<span class="comm-meta">社区口碑 {plan.community.sentiment_score:.1f}/10 · 适合：{_esc(plan.community.best_for)}</span>'
            f"</div>"
            f"</summary>"
            f'<div class="comm-body">'
            f'<p class="comm-summary">{_esc(plan.community.summary)}{cites}</p>'
            f'<div class="pros-cons">'
            f'<div class="pros-box"><h4>核心好评</h4><ul>{pros}</ul></div>'
            f'<div class="cons-box"><h4>高频吐槽 / 避坑点</h4><ul>{cons}</ul></div>'
            f"</div>"
            f"</div>"
            f"</details>"
        )
    return "".join(cards)


def _render_sources(sources: list[SourceRef]) -> str:
    if not sources:
        return '<p class="muted">暂无外部参考来源。</p>'
    cat_labels = {
        "official": "官方文档",
        "community": "社区讨论",
        "benchmark": "评测基准",
        "other": "参考资料",
    }
    items = []
    for src in sources:
        label = cat_labels.get(src.category, "参考资料")
        items.append(
            f'<li id="source-{src.id}" class="source-item">'
            f'<span class="source-id">[{src.id}]</span>'
            f'<span class="badge badge-muted">{_esc(label)}</span> '
            f'<a href="{_esc(src.url)}" target="_blank" rel="noopener noreferrer">{_esc(src.title)}</a>'
            f'<span class="source-url">{_esc(src.url)}</span>'
            f"</li>"
        )
    return f'<ol class="source-list">{"".join(items)}</ol>'


def render_report_html(report: ComparisonReport) -> str:
    """Render a validated ComparisonReport into a self-contained HTML string."""
    max_usd = max((p.cost.monthly_usd for p in report.plans), default=20.0)
    price_chart = _render_svg_bar_chart(
        [
            (
                f"{p.vendor} {p.plan_name}",
                p.cost.monthly_usd,
                f"${p.cost.monthly_usd:.0f} (¥{p.cost.monthly_cny:.0f})",
                "#3b82f6" if not p.cn_direct_access else "#0ea5e9",
            )
            for p in sorted(report.plans, key=lambda x: x.cost.monthly_usd)
        ],
        title="月度订阅成本对比 (USD / CNY)",
        subtitle=f"按汇率 1 USD = {report.fx_rate_usd_to_cny:.2f} CNY 统一折算",
        max_value=max(max_usd * 1.1, 10.0),
    )
    value_chart = _render_svg_bar_chart(
        [
            (
                f"{p.vendor} {p.plan_name}",
                p.cost.value_score,
                f"{p.cost.value_score:.0f} 分",
                "#10b981" if p.cost.value_score >= 80 else "#6366f1" if p.cost.value_score >= 65 else "#f59e0b",
            )
            for p in sorted(report.plans, key=lambda x: x.cost.value_score, reverse=True)
        ],
        title="综合性价比评分对比 (0–100)",
        subtitle="由确定性计算工具综合月费、额度透明度、模型权益与社区口碑得出",
        max_value=100.0,
    )

    plan_rows = "".join(_render_plan_row(p) for p in report.plans)
    recs_html = _render_recommendations(report)
    community_html = _render_community_cards(report.plans)
    sources_html = _render_sources(report.sources)
    max_budget_ceil = int(max(max_usd, 30.0) + 20)

    # Embed raw JSON in a safe script block for inspection / export
    raw_json_safe = json.dumps(report.model_dump(), ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{_esc(report.title)}</title>
<style>
  :root {{
    --bg: #f8fafc;
    --surface: #ffffff;
    --surface-soft: #f1f5f9;
    --text: #0f172a;
    --text-muted: #475569;
    --border: #e2e8f0;
    --accent: #2563eb;
    --accent-soft: #dbeafe;
    --ok-bg: #dcfce7;
    --ok-text: #166534;
    --warn-bg: #fef3c7;
    --warn-text: #92400e;
    --bad-bg: #fee2e2;
    --bad-text: #991b1b;
    --shadow: 0 4px 18px rgba(15, 23, 42, 0.06);
  }}
  [data-theme="dark"] {{
    --bg: #0b1120;
    --surface: #111827;
    --surface-soft: #1e293b;
    --text: #f1f5f9;
    --text-muted: #94a3b8;
    --border: #1f2937;
    --accent: #60a5fa;
    --accent-soft: #1e3a8a;
    --ok-bg: #064e3b;
    --ok-text: #6ee7b7;
    --warn-bg: #78350f;
    --warn-text: #fde68a;
    --bad-bg: #7f1d1d;
    --bad-text: #fca5a5;
    --shadow: 0 4px 20px rgba(0, 0, 0, 0.35);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.6;
  }}
  .container {{
    max-width: 1280px;
    margin: 0 auto;
    padding: 28px 20px 64px;
  }}
  header.hero {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 28px 30px;
    box-shadow: var(--shadow);
    margin-bottom: 24px;
  }}
  .hero-top {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .hero h1 {{
    margin: 0 0 6px;
    font-size: 1.75rem;
    letter-spacing: -0.02em;
  }}
  .hero-sub {{
    margin: 0;
    color: var(--text-muted);
    font-size: 0.95rem;
  }}
  .hero-meta {{
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
  }}
  .pill {{
    background: var(--surface-soft);
    border: 1px solid var(--border);
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.82rem;
    color: var(--text-muted);
  }}
  .btn {{
    cursor: pointer;
    border: 1px solid var(--border);
    background: var(--surface-soft);
    color: var(--text);
    padding: 6px 12px;
    border-radius: 8px;
    font-size: 0.85rem;
    font-weight: 500;
  }}
  .btn:hover {{ border-color: var(--accent); }}
  .exec-summary {{
    margin: 18px 0 12px;
    padding: 14px 16px;
    border-left: 4px solid var(--accent);
    background: var(--surface-soft);
    border-radius: 0 10px 10px 0;
    font-size: 0.96rem;
  }}
  .method-note {{
    margin: 0;
    font-size: 0.84rem;
    color: var(--text-muted);
  }}
  .section {{
    margin-top: 28px;
  }}
  .section-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 14px;
  }}
  .section-head h2 {{
    margin: 0;
    font-size: 1.28rem;
  }}
  .section-sub {{
    color: var(--text-muted);
    font-size: 0.86rem;
  }}
  .rec-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 16px;
  }}
  .rec-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px 20px;
    box-shadow: var(--shadow);
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .rec-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .rec-scenario {{
    font-size: 0.82rem;
    font-weight: 700;
    color: var(--accent);
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }}
  .rec-badge {{
    background: var(--accent-soft);
    color: var(--accent);
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
  }}
  .rec-plan {{ margin: 2px 0 0; font-size: 1.1rem; }}
  .rec-reason {{ margin: 0; font-size: 0.9rem; color: var(--text-muted); flex: 1; }}
  .rec-jump {{
    color: var(--accent);
    text-decoration: none;
    font-size: 0.85rem;
    font-weight: 600;
  }}
  .rec-jump:hover {{ text-decoration: underline; }}
  .charts-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
    gap: 18px;
  }}
  .chart-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px 20px;
    box-shadow: var(--shadow);
  }}
  .chart-header h3 {{ margin: 0 0 2px; font-size: 1.05rem; }}
  .chart-header p {{ margin: 0 0 12px; font-size: 0.82rem; color: var(--text-muted); }}
  .bar-svg {{ width: 100%; height: auto; display: block; }}
  .svg-label {{ fill: var(--text); font-size: 12.5px; font-weight: 500; }}
  .svg-value {{ fill: var(--text-muted); font-size: 12px; font-weight: 600; }}
  .svg-track {{ fill: var(--surface-soft); }}
  .controls {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 12px 16px;
    align-items: center;
    margin-bottom: 14px;
    box-shadow: var(--shadow);
  }}
  .control-group {{
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 0.86rem;
  }}
  .control-group input[type="text"],
  .control-group select {{
    background: var(--surface-soft);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 6px 10px;
    border-radius: 8px;
    font-size: 0.86rem;
  }}
  .table-wrap {{
    overflow-x: auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    box-shadow: var(--shadow);
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    min-width: 960px;
  }}
  th, td {{
    padding: 14px 14px;
    text-align: left;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
    font-size: 0.88rem;
  }}
  th {{
    background: var(--surface-soft);
    font-weight: 600;
    font-size: 0.82rem;
    color: var(--text-muted);
    white-space: nowrap;
  }}
  tr:last-child td {{ border-bottom: none; }}
  .plan-title {{ font-size: 0.96rem; margin-bottom: 4px; }}
  .subtext {{ font-size: 0.78rem; color: var(--text-muted); margin-top: 3px; }}
  .est-note {{ color: var(--warn-text); }}
  .num-col {{ white-space: nowrap; }}
  .price-main {{ font-size: 1.08rem; font-weight: 700; }}
  .price-main span {{ font-size: 0.78rem; font-weight: 400; color: var(--text-muted); }}
  .price-cny {{ font-size: 0.82rem; color: var(--text-muted); }}
  .chip-row {{ display: flex; flex-wrap: wrap; gap: 5px; margin-top: 5px; }}
  .chip {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 6px;
    font-size: 0.75rem;
    background: var(--accent-soft);
    color: var(--accent);
    font-weight: 500;
  }}
  .chip-soft {{
    background: var(--surface-soft);
    color: var(--text-muted);
    border: 1px solid var(--border);
  }}
  .badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 600;
  }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-text); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-text); }}
  .badge-muted {{ background: var(--surface-soft); color: var(--text-muted); }}
  .quota-top {{ display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }}
  .quota-type {{ font-size: 0.75rem; color: var(--text-muted); text-transform: uppercase; }}
  .quota-desc {{ font-weight: 500; }}
  .score-wrap {{ display: flex; align-items: center; gap: 8px; }}
  .score-num {{ font-size: 1.05rem; font-weight: 700; min-width: 28px; }}
  .score-bar {{
    flex: 1;
    min-width: 70px;
    height: 8px;
    background: var(--surface-soft);
    border-radius: 999px;
    overflow: hidden;
  }}
  .score-bar > div {{ height: 100%; border-radius: 999px; }}
  .sentiment-pill {{
    display: inline-block;
    padding: 3px 9px;
    border-radius: 8px;
    background: var(--surface-soft);
    font-weight: 700;
    font-size: 0.88rem;
  }}
  .cite-link {{
    color: var(--accent);
    text-decoration: none;
    font-size: 0.74rem;
    vertical-align: super;
    margin-left: 2px;
  }}
  .cite-link:hover {{ text-decoration: underline; }}
  .community-list {{ display: flex; flex-direction: column; gap: 12px; }}
  details.community-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
    overflow: hidden;
  }}
  details.community-card summary {{
    cursor: pointer;
    padding: 14px 18px;
    list-style: none;
    background: var(--surface);
  }}
  details.community-card summary::-webkit-details-marker {{ display: none; }}
  .comm-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }}
  .comm-title {{ font-weight: 700; font-size: 0.98rem; }}
  .comm-meta {{ font-size: 0.84rem; color: var(--text-muted); }}
  .comm-body {{
    padding: 0 18px 18px;
    border-top: 1px solid var(--border);
  }}
  .comm-summary {{ margin: 12px 0; font-size: 0.9rem; }}
  .pros-cons {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 14px;
  }}
  .pros-box, .cons-box {{
    padding: 12px 14px;
    border-radius: 10px;
    font-size: 0.86rem;
  }}
  .pros-box {{ background: var(--ok-bg); color: var(--ok-text); }}
  .cons-box {{ background: var(--bad-bg); color: var(--bad-text); }}
  .pros-box h4, .cons-box h4 {{ margin: 0 0 6px; font-size: 0.88rem; }}
  .pros-box ul, .cons-box ul {{ margin: 0; padding-left: 18px; }}
  .sources-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px 22px;
    box-shadow: var(--shadow);
  }}
  .source-list {{
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .source-item {{ font-size: 0.86rem; word-break: break-all; }}
  .source-id {{ font-weight: 700; margin-right: 6px; color: var(--accent); }}
  .source-item a {{ color: var(--text); font-weight: 500; text-decoration: none; }}
  .source-item a:hover {{ color: var(--accent); text-decoration: underline; }}
  .source-url {{ display: block; font-size: 0.76rem; color: var(--text-muted); margin-left: 28px; }}
  .muted {{ color: var(--text-muted); }}
  .empty-state {{
    display: none;
    text-align: center;
    padding: 28px;
    color: var(--text-muted);
  }}
  footer {{
    margin-top: 32px;
    text-align: center;
    font-size: 0.8rem;
    color: var(--text-muted);
  }}
</style>
</head>
<body>
<div class="container">
  <header class="hero">
    <div class="hero-top">
      <div>
        <h1>{_esc(report.title)}</h1>
        <p class="hero-sub">{_esc(report.subtitle)}</p>
      </div>
      <div class="hero-meta">
        <span class="pill">生成日期：{_esc(report.generated_at)}</span>
        <span class="pill">参考汇率：1 USD = {report.fx_rate_usd_to_cny:.2f} CNY</span>
        <span class="pill">共 {len(report.plans)} 个方案 · {len(report.sources)} 条来源</span>
        <button class="btn" id="themeToggle" type="button">切换深/浅色</button>
      </div>
    </div>
    <div class="exec-summary">{_esc(report.executive_summary)}</div>
    <p class="method-note">数据口径说明：{_esc(report.methodology_note)}</p>
  </header>

  {recs_html}

  <section class="section">
    <div class="section-head">
      <h2>可视化对比</h2>
      <span class="section-sub">纯 SVG 离线渲染，直观对比月度成本与综合性价比</span>
    </div>
    <div class="charts-grid">
      {price_chart}
      {value_chart}
    </div>
  </section>

  <section class="section">
    <div class="section-head">
      <h2>全维度对比矩阵</h2>
      <span class="section-sub" id="visibleCount">当前展示 {len(report.plans)} / {len(report.plans)} 个方案</span>
    </div>
    <div class="controls">
      <div class="control-group">
        <label for="searchInput">搜索</label>
        <input id="searchInput" type="text" placeholder="产品 / 模型 / IDE..." />
      </div>
      <div class="control-group">
        <label for="budgetRange">月预算上限: <strong id="budgetLabel">${max_budget_ceil}</strong></label>
        <input id="budgetRange" type="range" min="0" max="{max_budget_ceil}" value="{max_budget_ceil}" step="5" />
      </div>
      <div class="control-group">
        <label><input id="cnOnly" type="checkbox" /> 仅看国内直连</label>
      </div>
      <div class="control-group">
        <label for="quotaFilter">额度口径</label>
        <select id="quotaFilter">
          <option value="all">全部</option>
          <option value="transparent">仅公开明确额度</option>
          <option value="blackbox">仅黑盒/动态口径</option>
        </select>
      </div>
      <div class="control-group">
        <label for="sortSelect">排序</label>
        <select id="sortSelect">
          <option value="score_desc">性价比评分（高 → 低）</option>
          <option value="price_asc">月费（低 → 高）</option>
          <option value="price_desc">月费（高 → 低）</option>
          <option value="sentiment_desc">社区口碑（高 → 低）</option>
        </select>
      </div>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>产品与套餐</th>
            <th>月费（USD / CNY）</th>
            <th>支持模型与上下文</th>
            <th>官方配额与超额规则</th>
            <th>性价比评分与单位成本</th>
            <th>国内直连与支付</th>
            <th>社区口碑与适用人群</th>
          </tr>
        </thead>
        <tbody id="planTableBody">
          {plan_rows}
        </tbody>
      </table>
      <div id="emptyState" class="empty-state">没有符合当前筛选条件的方案，请放宽预算或筛选条件。</div>
    </div>
  </section>

  <section class="section">
    <div class="section-head">
      <h2>开发者社区真实口碑（Reddit / HN / V2EX / Linux.do）</h2>
      <span class="section-sub">点击展开或折叠各产品的好评与高频槽点</span>
    </div>
    <div class="community-list">
      {community_html}
    </div>
  </section>

  <section class="section">
    <div class="section-head">
      <h2>参考来源（可点击核验）</h2>
      <span class="section-sub">所有价格、配额与社区观点均对应下方编号</span>
    </div>
    <div class="sources-card">
      {sources_html}
    </div>
  </section>

  <footer>Generated by Finding Agent (DeepAgents Multi-Agent Research System)</footer>
</div>

<script id="comparison-matrix-data" type="application/json">{raw_json_safe}</script>
<script>
(function() {{
  const root = document.documentElement;
  const savedTheme = localStorage.getItem("finding_agent_theme");
  if (savedTheme === "dark" || (!savedTheme && window.matchMedia("(prefers-color-scheme: dark)").matches)) {{
    root.setAttribute("data-theme", "dark");
  }}
  document.getElementById("themeToggle").addEventListener("click", () => {{
    const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    localStorage.setItem("finding_agent_theme", next);
  }});

  const tbody = document.getElementById("planTableBody");
  const rows = Array.from(tbody.querySelectorAll("tr.plan-row"));
  const searchInput = document.getElementById("searchInput");
  const budgetRange = document.getElementById("budgetRange");
  const budgetLabel = document.getElementById("budgetLabel");
  const cnOnly = document.getElementById("cnOnly");
  const quotaFilter = document.getElementById("quotaFilter");
  const sortSelect = document.getElementById("sortSelect");
  const visibleCount = document.getElementById("visibleCount");
  const emptyState = document.getElementById("emptyState");

  function applyFiltersAndSort() {{
    const q = searchInput.value.trim().toLowerCase();
    const maxUsd = parseFloat(budgetRange.value);
    budgetLabel.textContent = "$" + maxUsd;
    const onlyCn = cnOnly.checked;
    const qFilter = quotaFilter.value;
    const sortBy = sortSelect.value;

    const sorted = rows.slice().sort((a, b) => {{
      const pa = parseFloat(a.dataset.usd), pb = parseFloat(b.dataset.usd);
      const sa = parseFloat(a.dataset.score), sb = parseFloat(b.dataset.score);
      const ca = parseFloat(a.dataset.sentiment), cb = parseFloat(b.dataset.sentiment);
      if (sortBy === "price_asc") return pa - pb;
      if (sortBy === "price_desc") return pb - pa;
      if (sortBy === "sentiment_desc") return cb - ca;
      return sb - sa;
    }});

    let shown = 0;
    for (const row of sorted) {{
      const matchSearch = !q || row.dataset.search.includes(q);
      const matchBudget = parseFloat(row.dataset.usd) <= maxUsd;
      const matchCn = !onlyCn || row.dataset.cn === "true";
      const isBlackbox = row.dataset.blackbox === "true";
      const matchQuota =
        qFilter === "all" ||
        (qFilter === "transparent" && !isBlackbox) ||
        (qFilter === "blackbox" && isBlackbox);
      const visible = matchSearch && matchBudget && matchCn && matchQuota;
      row.style.display = visible ? "" : "none";
      if (visible) shown++;
      tbody.appendChild(row);
    }}
    visibleCount.textContent = "当前展示 " + shown + " / " + rows.length + " 个方案";
    emptyState.style.display = shown === 0 ? "block" : "none";
  }}

  [searchInput, budgetRange, cnOnly, quotaFilter, sortSelect].forEach((el) => {{
    el.addEventListener("input", applyFiltersAndSort);
    el.addEventListener("change", applyFiltersAndSort);
  }});
  applyFiltersAndSort();
}})();
</script>
</body>
</html>
"""
