"""One-command CLI entrypoint for Finding Agent."""

from __future__ import annotations

import argparse
import sys
import uuid
import webbrowser
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from finding_agent.tools import get_workspace_dir

DEFAULT_PROMPT = (
    "帮我调研 2026 年主流 AI Coding Plan（Cursor Pro、Claude Code / Anthropic Pro & Max、"
    "GitHub Copilot Pro、Windsurf Pro、智谱 GLM Coding Plan、通义灵码）的官方订阅价格、"
    "Token/额度性价比以及 Reddit/Hacker News/V2EX/Linux.do 的真实开发者评价，"
    "最后生成一个交互式 HTML 对比页面。"
)


def _find_latest_html(workspace_dir: Path, before_files: set[Path]) -> Path | None:
    after_files = set(workspace_dir.rglob("*.html"))
    new_files = after_files - before_files
    candidates = new_files if new_files else after_files
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="finding-agent",
        description="Run DeepAgents multi-agent Coding Plan research and generate an interactive HTML report.",
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        default=DEFAULT_PROMPT,
        help="Research request prompt (defaults to 2026 mainstream AI Coding Plans benchmark).",
    )
    parser.add_argument(
        "--thread-id",
        default=None,
        help="Conversation thread ID for checkpointing (default: random UUID).",
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help="Optional custom local workspace directory.",
    )
    parser.add_argument(
        "--open",
        dest="open_browser",
        action="store_true",
        help="Automatically open the generated HTML comparison report in the default browser.",
    )
    args = parser.parse_args(argv)

    from finding_agent.agent import build_graph, model

    workspace_dir = Path(args.workspace).resolve() if args.workspace else get_workspace_dir()
    workspace_dir.mkdir(parents=True, exist_ok=True)
    before_html = set(workspace_dir.rglob("*.html"))

    thread_id = args.thread_id or f"cli-{uuid.uuid4().hex[:8]}"
    app = build_graph(
        model,
        checkpointer=InMemorySaver(),
        workspace_dir=workspace_dir,
    )

    print(f"[Finding Agent] Thread: {thread_id}")
    print(f"[Finding Agent] Workspace: {workspace_dir}")
    print(f"[Finding Agent] Prompt: {args.prompt}\n")

    last_todos_repr = ""
    final_answer = ""

    for snapshot in app.stream(
        {"messages": [{"role": "user", "content": args.prompt}]},
        {"configurable": {"thread_id": thread_id}},
        stream_mode="values",
    ):
        todos = snapshot.get("todos")
        if todos:
            todos_repr = "\n".join(
                f"  [{item.get('status', 'pending')}] {item.get('content', '')}"
                for item in todos
            )
            if todos_repr != last_todos_repr:
                print("\n[Research Plan Updated]")
                print(todos_repr)
                last_todos_repr = todos_repr

        messages = snapshot.get("messages") or []
        if messages:
            last_msg = messages[-1]
            tool_calls = getattr(last_msg, "tool_calls", None)
            if tool_calls:
                for tc in tool_calls:
                    name = tc.get("name", "")
                    if name == "task":
                        sub_type = tc.get("args", {}).get("subagent_type", "subagent")
                        print(f"\n[Sub-agent Dispatched] -> {sub_type}")
                    elif name not in {"write_todos"}:
                        print(f"[Tool Call] {name}")
            elif getattr(last_msg, "type", None) == "ai" and getattr(last_msg, "content", ""):
                final_answer = str(last_msg.content)

    print("\n" + "=" * 72)
    print(final_answer)
    print("=" * 72)

    latest_html = _find_latest_html(workspace_dir, before_html)
    if latest_html is not None:
        print(f"\n[HTML Report] {latest_html}")
        print(f"[Browser URL] file://{latest_html}")
        if args.open_browser:
            webbrowser.open(latest_html.as_uri())

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
