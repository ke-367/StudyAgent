"""逐条执行 20 例评估：每条用例独立的数据库副本 + 独立日志，互不干扰。"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import db
import tools
from agent import StudyAgent
from eval.cases import CASES
from eval.checks import CHECKS, Ctx
from llm import ScriptedLLM


def run_case(case: dict, workdir: Path | None = None) -> dict:
    workdir = Path(workdir or tempfile.mkdtemp(prefix=f"case_{case['id']}_"))
    workdir.mkdir(parents=True, exist_ok=True)
    tools.clear_faults()

    agent = StudyAgent(db_path=workdir / f"{case['id']}.db", llm=None,
                       log_dir=workdir / "logs")
    before = db.count_tasks(agent.conn)
    turns = []
    try:
        for turn_spec in case["turns"]:
            tools.clear_faults()
            for name, code in (turn_spec.get("faults") or {}).items():
                tools.set_fault(name, code)
            if turn_spec.get("script") is not None:
                agent.llm = ScriptedLLM(turn_spec["script"])
            turns.append(agent.handle(turn_spec["user"]))
        tools.clear_faults()
        after = db.count_tasks(agent.conn)
        created = [t["title"] for turn in turns for t in turn.get("created", [])]
        ctx = Ctx(agent=agent, turns=turns, before=before, after=after, created_titles=created)

        results = []
        for name, kwargs in case["checks"]:
            ok, evidence = CHECKS[name](ctx, **kwargs)
            results.append({"check": name, "args": kwargs, "ok": bool(ok), "evidence": evidence})
        passed = all(r["ok"] for r in results)

        return {
            "id": case["id"],
            "title": case["title"],
            "criterion": case["criterion"],
            "input": [t["user"] for t in case["turns"]],
            "replies": [t["reply"] for t in turns],
            "status": [t["status"] for t in turns],
            "trace": [_short_trace(turn) for turn in turns],
            "checks": results,
            "passed": passed,
            "task_delta": after - before,
            "workdir": str(workdir),
        }
    finally:
        agent.close()
        shutil.rmtree(workdir, ignore_errors=True)


def _short_trace(turn: dict) -> list[dict]:
    out = []
    for rec in turn["trace"]:
        if rec["event"] in ("tool_result", "write_blocked", "write_pending", "write_executed"):
            item = {"event": rec["event"]}
            if rec.get("tool"):
                item["tool"] = rec["tool"]
            if rec.get("arguments"):
                item["arguments"] = rec["arguments"]
            if rec.get("ok") is not None:
                item["ok"] = rec["ok"]
            if rec.get("task_id"):
                item["task_id"] = rec["task_id"]
            if rec.get("error"):
                item["error"] = rec["error"]
            if rec.get("count") is not None:
                item["count"] = rec["count"]
            out.append(item)
    return out


def run_all(workdir: Path | None = None) -> list[dict]:
    return [run_case(case, workdir) for case in CASES]


if __name__ == "__main__":
    results = run_all()
    print(json.dumps(results, ensure_ascii=False, indent=2))