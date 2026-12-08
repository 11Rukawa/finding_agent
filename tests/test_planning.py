"""Verify TodoListMiddleware planning state streaming."""

from __future__ import annotations

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from scripted_model import ScriptedModel, call

from finding_agent.agent import build_graph


def test_research_streams_real_todo_state(tmp_path):
    model = ScriptedModel(
        replies=[
            call(
                "write_todos",
                {"todos": [{"content": "调研官方定价与配额", "status": "in_progress"}]},
                "plan-1",
            ),
            call(
                "write_todos",
                {"todos": [{"content": "调研官方定价与配额", "status": "completed"}]},
                "plan-2",
            ),
            AIMessage(content="调研计划已完成。"),
        ]
    )
    graph = build_graph(model, checkpointer=InMemorySaver(), workspace_dir=tmp_path)
    snapshots = list(
        graph.stream(
            {"messages": [{"role": "user", "content": "规划 Coding Plan 调研任务"}]},
            {"configurable": {"thread_id": "planning-test"}},
            stream_mode="values",
        )
    )
    statuses = [s["todos"][0]["status"] for s in snapshots if s.get("todos")]
    assert "in_progress" in statuses and statuses[-1] == "completed"
    final_state = graph.get_state({"configurable": {"thread_id": "planning-test"}})
    assert final_state.values["todos"][0]["status"] == "completed"
