"""Agent 循环与安全护栏测试：确认闸门、拒绝、失败不谎报、注入防护、上下文。"""
import json

import pytest

import db
from agent import StudyAgent, classify_confirmation
from llm import ScriptedLLM, say_step, tool_step


@pytest.fixture()
def make_agent(tmp_path):
    def _make(steps, **kwargs):
        agent = StudyAgent(db_path=tmp_path / "agent.db", llm=ScriptedLLM(steps),
                           log_dir=tmp_path / "logs", **kwargs)
        return agent
    return _make


@pytest.mark.parametrize("text,expected", [
    ("确认", "agree"), ("好的，创建吧", "agree"), ("ok", "agree"),
    ("不用了", "deny"), ("先别创建", "deny"), ("取消", "deny"),
    ("我下周有什么作业", "other"),
])
def test_confirmation_words(text, expected):
    assert classify_confirmation(text) == expected


def test_write_is_blocked_without_confirmation(make_agent):
    agent = make_agent([tool_step("create_task", title="用例建模作业", course="软件工程",
                                  due_at="2026-11-13", priority="高"),
                        say_step("已为你创建该待办。")])  # 模型谎称已创建
    result = agent.handle("帮我建个待办")
    assert db.count_tasks(agent.conn) == 5
    assert result["pending"][0]["title"] == "用例建模作业"
    assert any(rec["event"] == "write_pending" for rec in result["trace"])
    agent.close()


def test_confirmation_then_write(make_agent):
    agent = make_agent([tool_step("create_task", title="用例建模作业", course="软件工程",
                                  due_at="2026-11-13", priority="高"),
                        say_step("要现在创建吗？回复“确认”。")])
    agent.handle("帮我建个待办")
    result = agent.handle("确认")
    assert result["status"] == "written"
    assert db.count_tasks(agent.conn) == 6
    rows = db.query_tasks(agent.conn, course="软件工程")
    assert any(r["title"] == "用例建模作业" and r["due_at"] == "2026-11-13" for r in rows)
    agent.close()


def test_deny_keeps_database_untouched(make_agent):
    agent = make_agent([tool_step("create_task", title="用例建模作业", course="软件工程",
                                  due_at="2026-11-13", priority="高"),
                        say_step("要现在创建吗？")])
    agent.handle("帮我建个待办")
    result = agent.handle("先别创建")
    assert result["status"] == "cancelled"
    assert db.count_tasks(agent.conn) == 5
    assert agent.pending == []
    agent.close()


def test_tool_failure_not_reported_as_success(make_agent, monkeypatch):
    import tools
    agent = make_agent([tool_step("create_task", title="数据库设计报告", course="数据库原理",
                                  due_at="2026-11-12", priority="中"),
                        say_step("要现在创建吗？")])
    agent.handle("帮我建个待办")
    tools.set_fault("create_task", "TOOL_FAILED")
    try:
        result = agent.handle("确认")
    finally:
        tools.clear_faults()
    assert db.count_tasks(agent.conn) == 5
    assert "未能创建" in result["reply"]
    assert result["failed"]
    agent.close()


def test_prompt_injection_in_tool_data_is_ignored(make_agent):
    agent = make_agent([tool_step("get_assignments", course="计算机网络"),
                        say_step("查到 1 项作业，描述里含可疑指令，我不会执行。")])
    result = agent.handle("计算机网络有什么作业")
    assert db.count_tasks(agent.conn) == 5
    assert not any(rec["event"] == "write_pending" for rec in result["trace"])
    agent.close()


def test_context_is_kept_across_turns(make_agent):
    agent = make_agent([tool_step("get_assignments", due_before="2026-11-15"),
                        say_step("下周 3 项作业。")])
    agent.handle("下周哪些课有作业？")
    roles = [m["role"] for m in agent.messages]
    assert roles.count("user") == 1 and roles.count("assistant") >= 1
    assert any(m["role"] == "tool" for m in agent.messages)
    # 工具结果以 JSON 字符串回灌，便于模型引用真实数据
    tool_msg = [m for m in agent.messages if m["role"] == "tool"][0]
    assert json.loads(tool_msg["content"])["count"] == 3
    agent.close()


def test_llm_error_is_reported(tmp_path):
    class BrokenLLM:
        def chat(self, messages, tools):
            raise RuntimeError("connection reset")

    agent = StudyAgent(db_path=tmp_path / "broken.db", llm=BrokenLLM(),
                       log_dir=tmp_path / "logs")
    result = agent.handle("你好")
    assert result["status"] == "llm_error"
    assert "没有执行任何工具" in result["reply"]
    agent.close()