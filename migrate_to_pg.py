"""
把本地 SQLite 数据迁移到云端 PostgreSQL

用法（本地执行）：
    set DATABASE_URL=postgresql://...
    python migrate_to_pg.py

会迁移全部表数据，并把作品原文件写入 submission_files，最后重置自增序列。
"""
import os
import sqlite3
import sys

import psycopg2

from config import DB_PATH

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
TABLES = [
    "users", "courses", "skills", "tasks", "task_skills",
    "submissions", "submission_files", "evaluations", "final_evaluations",
]


def main():
    if not DATABASE_URL:
        print("请先设置 DATABASE_URL 环境变量")
        return 1
    if not os.path.exists(DB_PATH):
        print("本地数据库不存在：", DB_PATH)
        return 1

    src = sqlite3.connect(DB_PATH)
    src.row_factory = sqlite3.Row
    dst = psycopg2.connect(DATABASE_URL)
    dst.autocommit = False
    cur = dst.cursor()

    total = 0
    for table in TABLES:
        try:
            rows = src.execute("SELECT * FROM %s" % table).fetchall()
        except sqlite3.OperationalError:
            print("  跳过（源库无此表）：", table)
            continue

        cols = [d[1] for d in src.execute("PRAGMA table_info(%s)" % table).fetchall()]
        if not rows:
            print("  空表：", table)
            continue

        col_sql = ",".join('"%s"' % c for c in cols)
        ph = ",".join(["%s"] * len(cols))
        sql = 'INSERT INTO "%s" (%s) VALUES (%s) ON CONFLICT DO NOTHING' % (table, col_sql, ph)

        data = [tuple(r) for r in rows]
        cur.executemany(sql, data)
        total += len(data)
        print("  %-18s %d 行" % (table, len(data)))

    # 迁移作品原文件（只处理还没有落库的记录）
    if "file_path" in [d[1] for d in src.execute("PRAGMA table_info(submissions)").fetchall()]:
        subs = src.execute(
            "SELECT id, file_path, file_name FROM submissions WHERE file_path IS NOT NULL AND file_path <> ''"
        ).fetchall()
        moved = 0
        for s in subs:
            p = s["file_path"]
            if not os.path.exists(p):
                continue
            with open(p, "rb") as f:
                blob = f.read()
            cur.execute(
                "INSERT INTO submission_files(submission_id,file_name,data,updated_at) "
                "VALUES(%s,%s,%s,now()) ON CONFLICT DO NOTHING",
                (s["id"], s["file_name"] or os.path.basename(p), psycopg2.Binary(blob))
            )
            moved += 1
        print("  作品文件迁移：%d 个" % moved)

    # 先把数据落盘，再做序列重置，避免重置失败把已插入的数据一起回滚
    dst.commit()

    dst.autocommit = True
    for table in TABLES:
        if table == "submission_files":
            continue
        try:
            cur.execute(
                "SELECT setval(pg_get_serial_sequence(%s,'id'), "
                "COALESCE((SELECT MAX(id) FROM " + table + "), 1), true)",
                (table,)
            )
            print("  序列已重置：", table)
        except Exception as e:
            print("  序列重置跳过：%s (%s)" % (table, type(e).__name__))

    # 复核实际落库行数
    print("云端实际行数：")
    for table in TABLES:
        cur.execute("SELECT COUNT(*) FROM " + table)
        print("  %-18s %d" % (table, cur.fetchone()[0]))

    cur.close()
    dst.close()
    src.close()
    print("迁移完成，源数据 %d 行" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
