"""初始化数据库：建表 + 写入附录 C.1 的固定测试数据。

用法：
    python init_db.py            # 首次初始化（库已存在则只补表结构）
    python init_db.py --reset    # 删库重建，恢复到初始快照
"""
from __future__ import annotations

import argparse

import db


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化 StudyAgent 数据库")
    parser.add_argument("--reset", action="store_true", help="删除已有数据后重建")
    parser.add_argument("--db", default=None, help="数据库文件路径")
    args = parser.parse_args()

    conn = db.connect(args.db)
    if args.reset:
        db.reset(conn)
        print("已删除旧表并重建结构")
    else:
        db.init_schema(conn)
    db.seed(conn)

    print(f"数据库就绪：{args.db or db.DEFAULT_DB}")
    print(f"作业 {len(db.query_assignments(conn))} 条，待办 {db.count_tasks(conn)} 条")


if __name__ == "__main__":
    main()