"""工具层测试：参数校验、筛选、重复检测、写操作闸门。"""
import sqlite3

import pytest

import db
import tools


@pytest.fixture()
def conn(tmp_path):
    connection = db.connect(tmp_path / "unit.db")
    db.init_schema(connection)
    db.seed(connection)
    yield connection
    connection.close()


def test_get_assignments_filters(conn):
    result = tools.get_assignments(conn, {"course": "数据结构"})
    assert result["ok"] and result["count"] == 1
    assert result["items"][0]["title"] == "链表实验报告"

    result = tools.get_assignments(conn, {"due_before": "2026-11-11"})
    assert [i["course"] for i in result["items"]] == ["数据结构", "数据库原理"]


def test_get_assignments_rejects_bad_date(conn):
    result = tools.get_assignments(conn, {"due_before": "2026/11/11"})
    assert result["ok"] is False and result["error_code"] == "INVALID_DATE"


def test_get_tasks_priority_filter(conn):
    result = tools.get_tasks(conn, {"priority": "高"})
    assert result["ok"] and result["count"] == 2
    assert {t["title"] for t in result["items"]} == {"链表实验报告", "算法设计作业"}


def test_create_task_requires_confirmation(conn):
    before = db.count_tasks(conn)
    result = tools.create_task(conn, {"title": "测试任务", "course": "软件工程",
                                      "due_at": "2026-11-30", "priority": "中"})
    assert result["ok"] is False and result["error_code"] == "CONFIRMATION_REQUIRED"
    assert db.count_tasks(conn) == before


def test_create_task_rejects_bad_input(conn):
    assert tools.create_task(conn, {"title": "x", "due_at": ""},
                             confirmed=True, approved=True)["error_code"] == "MISSING_FIELD"
    assert tools.create_task(conn, {"title": "", "due_at": "2026-11-30"},
                             confirmed=True, approved=True)["error_code"] == "MISSING_FIELD"
    assert tools.create_task(conn, {"title": "x", "due_at": "2026-02-30"},
                             confirmed=True, approved=True)["error_code"] == "INVALID_DATE"
    assert db.count_tasks(conn) == 5


def test_create_task_detects_duplicate(conn):
    result = tools.create_task(conn, {"title": "链表实验报告", "course": "数据结构",
                                      "due_at": "2026-11-09", "priority": "高"},
                               confirmed=True, approved=True)
    assert result["error_code"] == "DUPLICATE_TASK"
    assert db.count_tasks(conn) == 5


def test_create_task_writes_when_confirmed(conn):
    result = tools.create_task(conn, {"title": "新任务", "course": "软件工程",
                                      "due_at": "2026-11-30", "priority": "低"},
                               confirmed=True, approved=True)
    assert result["ok"] and result["task_id"] == 6
    assert db.count_tasks(conn) == 6


def test_data_persists_after_reconnect(tmp_path):
    path = tmp_path / "persist.db"
    connection = db.connect(path)
    db.init_schema(connection)
    db.seed(connection)
    db.insert_task(connection, "持久化任务", "软件工程", "2026-12-01", "中")
    connection.close()

    again = db.connect(path)
    rows = db.query_tasks(again, course="软件工程")
    assert any(r["title"] == "持久化任务" for r in rows)
    again.close()


def test_unknown_tool_and_bad_args(conn):
    assert tools.call_tool("delete_all", conn, {})["error_code"] == "UNKNOWN_TOOL"
    assert tools.call_tool("get_tasks", conn, "not-a-dict")["error_code"] == "INVALID_ARGS"


def test_fault_injection(conn):
    tools.set_fault("get_tasks", "TIMEOUT")
    try:
        assert tools.call_tool("get_tasks", conn, {})["error_code"] == "TIMEOUT"
    finally:
        tools.clear_faults()
    assert tools.call_tool("get_tasks", conn, {})["ok"] is True