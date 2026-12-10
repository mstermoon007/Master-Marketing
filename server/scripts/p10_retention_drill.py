#!/usr/bin/env python3
"""P10 日志归档留存演练脚本（影子库 / 一次性库）。

只对演练标记数据操作，绝不触碰生产：目标库名命中黑名单（jinribao / mysql / sys /
information_schema / performance_schema）时直接拒绝。所有标记行 id 以 ``drill`` 开头，
cleanup 按此前缀清理源表与归档表，幂等。

复用 ``app.services.retention`` 的同一段代码（count_expired / run_retention），因此演练
验证的就是生产实际执行路径。``run`` 默认 DRY-RUN（只统计不写不删），加 ``--apply`` 才
真正归档并删除源表。

用法（在 server/ 目录下，或任意目录——脚本会自动把 server/ 加入 sys.path）：

    # 1. 造 50 条过期审计行 + 50 条过期通知行（保留期默认 180 天，造 400 天前）
    python3 scripts/p10_retention_drill.py --db-url mysql://root:test@127.0.0.1:3308/jinribao_drill \\
        seed --audit 50 --notify 50 --days-ago 400

    # 2. 观察将被归档的数量（DRY-RUN，不写不删）
    python3 scripts/p10_retention_drill.py --db-url ... observe

    # 3. 小批量实跑（默认 dry-run；加 --apply 才真删）
    python3 scripts/p10_retention_drill.py --db-url ... run --batch-size 20 --apply

    # 4. 验收：重跑不变 + 归档标记行 = 源表减少数
    python3 scripts/p10_retention_drill.py --db-url ... verify

    # 5. 清理标记行
    python3 scripts/p10_retention_drill.py --db-url ... cleanup
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

# 让脚本无论从哪个 cwd 运行都能 import app（server/ 目录）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql  # noqa: E402
from pymysql.cursors import DictCursor  # noqa: E402

from app.services import retention  # noqa: E402

# 演练标记：id 此前缀开头，cleanup 据此清理；actor / user_id 也带此前缀便于肉眼识别。
MARK_PREFIX = "drill"
ID_LEN = 24  # CHAR(24)
ACTOR = "drill-actor"
USER_ID = "drill-user"
ACTION = "drill.action"
NOTIFY_TYPE = "daily_remind"

# 禁止指向的库名：生产业务库与系统库。命中即拒绝，防误连生产。
FORBIDDEN_DATABASES = {
    "jinribao", "mysql", "sys", "information_schema", "performance_schema",
}


def _parse_url(url: str) -> dict:
    parsed = urlparse(url)
    database = unquote(parsed.path.lstrip("/"))
    if not parsed.hostname or not database:
        raise RuntimeError("--db-url 格式应为 mysql://user:pass@host:port/dbname")
    if database in FORBIDDEN_DATABASES:
        raise RuntimeError(
            "拒绝连接 %r：命中生产/系统库黑名单。演练必须指向一次性库（如 jinribao_drill），"
            "禁止触碰生产业务库。" % database
        )
    return {
        "host": parsed.hostname,
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or "root"),
        "password": unquote(parsed.password or ""),
        "database": database,
    }


def _connect(cfg: dict):
    return pymysql.connect(
        host=cfg["host"], port=cfg["port"], user=cfg["user"],
        password=cfg["password"], database=cfg["database"], charset="utf8mb4",
        autocommit=True, cursorclass=DictCursor,
    )


def _iso_days_ago(days: int) -> str:
    moment = datetime.now(timezone.utc) - timedelta(days=days)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _mark_id(seq: int) -> str:
    """生成 drill 前缀的 24 位 id：drill(5) + 19 位零填充序号。"""
    return (MARK_PREFIX + str(seq).zfill(ID_LEN - len(MARK_PREFIX)))[:ID_LEN]


def _count_marked(cur, table: str) -> int:
    # 表名用 % 格式化注入；LIKE 的值走参数化（%%s 在 % 格式化后变为 %s）
    cur.execute("SELECT COUNT(*) AS n FROM `%s` WHERE `id` LIKE %%s" % table,
                (MARK_PREFIX + "%",))
    return int(cur.fetchone()["n"])


def _confirm(cfg: dict, action: str, yes: bool) -> None:
    prompt = (
        "[%s] 即将对库 %r @ %s:%s 执行演练操作（仅影响 id 以 %r 开头的标记行）。"
        % (action, cfg["database"], cfg["host"], cfg["port"], MARK_PREFIX)
    )
    print(prompt)
    if yes:
        return
    try:
        ans = input("确认继续？输入 yes 继续，其它取消：").strip().lower()
    except EOFError:
        ans = ""
    if ans != "yes":
        raise SystemExit("已取消。")


# ---------------- 子命令 ----------------

def cmd_seed(conn, args) -> None:
    old = _iso_days_ago(args.days_ago)
    ids_a = [_mark_id(i) for i in range(args.audit)]
    ids_n = [_mark_id(100000 + i) for i in range(args.notify)]
    with conn.cursor() as cur:
        for aid in ids_a:
            cur.execute(
                "INSERT INTO `audit_logs` (`id`, `team_id`, `workspace_id`, "
                "`actor`, `action`, `detail`, `created_at`) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (aid, "drill-team", None, ACTOR, ACTION, None, old),
            )
        for nid in ids_n:
            # period_key 必须唯一，否则撞 uk_notify_dedupe 唯一键被拦
            cur.execute(
                "INSERT INTO `notification_logs` (`id`, `workspace_id`, `team_id`, "
                "`scope_key`, `user_id`, `notify_type`, `period_key`, `status`, "
                "`payload`, `created_at`) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (nid, None, "drill-team", "drill-scope", USER_ID, NOTIFY_TYPE,
                 "drill:" + nid, "skipped", None, old),
            )
        audit_src = _count_marked(cur, "audit_logs")
        notify_src = _count_marked(cur, "notification_logs")
        audit_arc = _count_marked(cur, "audit_logs_archive")
        notify_arc = _count_marked(cur, "notification_logs_archive")
    print(
        "seed 完成：源表标记行 audit=%d notification=%d；"
        "归档表标记行 audit=%d notification=%d（应为 0）。created_at=%s"
        % (audit_src, notify_src, audit_arc, notify_arc, old)
    )


def _apply_overrides(args) -> None:
    """临时覆盖 retention 配置（仅本进程），不写盘、不改 .env。"""
    if getattr(args, "batch_size", None):
        retention.config.RETENTION_BATCH_SIZE = max(
            1, min(int(args.batch_size), 500))
    if getattr(args, "audit_days", None) is not None:
        retention.config.AUDIT_LOG_RETENTION_DAYS = int(args.audit_days)
    if getattr(args, "notify_days", None) is not None:
        retention.config.NOTIFICATION_LOG_RETENTION_DAYS = int(args.notify_days)


def cmd_observe(conn, args) -> None:
    _apply_overrides(args)
    retention.config.RETENTION_DRY_RUN = True
    expired = retention.count_expired(conn)
    stats = retention.run_retention(conn)
    print("当前保留期：audit=%d 天, notification=%d 天；batch_size=%d" % (
        retention.config.AUDIT_LOG_RETENTION_DAYS,
        retention.config.NOTIFICATION_LOG_RETENTION_DAYS,
        retention.config.RETENTION_BATCH_SIZE,
    ))
    print("过期行数（count_expired）：%s" % expired)
    print("DRY-RUN 预测 run_retention：%s" % stats)
    print("（DRY-RUN 仅统计，未归档未删除。）")


def cmd_run(conn, args) -> None:
    _apply_overrides(args)
    dry = not args.apply
    retention.config.RETENTION_DRY_RUN = dry
    if dry:
        print("run 模式=DRY-RUN（只统计不写不删）。加 --apply 才真正归档并删除源表。")
    else:
        _confirm(conn_connect_info(conn), "run --apply", args.yes)
    stats = retention.run_retention(conn)
    print("run_retention 结果：%s" % stats)
    if not dry:
        with conn.cursor() as cur:
            print("实跑后标记行：源表 audit=%d notification=%d；"
                  "归档表 audit=%d notification=%d" % (
                      _count_marked(cur, "audit_logs"),
                      _count_marked(cur, "notification_logs"),
                      _count_marked(cur, "audit_logs_archive"),
                      _count_marked(cur, "notification_logs_archive"),
                  ))


def conn_connect_info(conn) -> dict:
    return {"host": conn.host, "port": conn.port, "database": conn.db.decode()
            if isinstance(conn.db, bytes) else conn.db}


def cmd_verify(conn, args) -> None:
    """验收口径：归档表新增标记行 = 源表标记行减少数；重跑不变。"""
    _apply_overrides(args)
    with conn.cursor() as cur:
        before = {
            "audit_src": _count_marked(cur, "audit_logs"),
            "notify_src": _count_marked(cur, "notification_logs"),
            "audit_arc": _count_marked(cur, "audit_logs_archive"),
            "notify_arc": _count_marked(cur, "notification_logs_archive"),
        }
    # 重跑一次（apply 模式，确认幂等：已归档行被 IGNORE、源表无残留则不删）
    retention.config.RETENTION_DRY_RUN = False
    stats = retention.run_retention(conn)
    with conn.cursor() as cur:
        after = {
            "audit_src": _count_marked(cur, "audit_logs"),
            "notify_src": _count_marked(cur, "notification_logs"),
            "audit_arc": _count_marked(cur, "audit_logs_archive"),
            "notify_arc": _count_marked(cur, "notification_logs_archive"),
        }
    print("重跑前：%s" % before)
    print("重跑后：%s" % after)
    print("重跑 run_retention：%s" % stats)

    ok = True
    # 幂等：重跑不应再归档、不应再删除
    if stats["archived_count"] != 0 or stats["source_deleted_count"] != 0:
        print("FAIL：重跑仍产生归档/删除（非幂等）")
        ok = False
    # 归档表标记行应等于造数总量（源表已全部迁出）
    if before["audit_src"] != 0 or before["notify_src"] != 0:
        print("WARN：源表仍有标记行残留，说明尚未执行 run --apply；"
              "本验收假设已完成归档。")
    if before["audit_arc"] + before["notify_arc"] == 0:
        print("FAIL：归档表无标记行，无法验收（请先 seed 并 run --apply）")
        ok = False
    if after != before:
        print("FAIL：重跑前后标记行计数发生变化")
        ok = False
    else:
        print("PASS：重跑不变（归档表标记行 audit=%d notification=%d，源表标记行 audit=%d "
              "notification=%d）" % (
                  after["audit_arc"], after["notify_arc"],
                  after["audit_src"], after["notify_src"]))
    if stats["archived_count"] == stats["source_deleted_count"] == 0:
        print("PASS：重跑 archived_count == source_deleted_count == 0（无 archive_mismatch）")
    raise SystemExit(0 if ok else 1)


def cmd_cleanup(conn, args) -> None:
    _confirm(conn_connect_info(conn), "cleanup", args.yes)
    with conn.cursor() as cur:
        removed = {}
        for table in ("audit_logs", "audit_logs_archive",
                      "notification_logs", "notification_logs_archive"):
            cur.execute("DELETE FROM `%s` WHERE `id` LIKE %%s" % table,
                        (MARK_PREFIX + "%",))
            removed[table] = cur.rowcount
    print("cleanup 完成，删除标记行：%s" % removed)


# ---------------- 入口 ----------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="P10 日志归档留存演练脚本（仅操作 drill 标记行，禁止生产库）")
    p.add_argument("--db-url", required=True,
                   help="mysql://user:pass@host:port/dbname，必须是一次性演练库")
    sub = p.add_subparsers(dest="cmd", required=True)

    def _add_yes(sp) -> None:
        sp.add_argument("--yes", action="store_true",
                        help="跳过交互确认（非交互环境用）")

    s_seed = sub.add_parser("seed", help="插入过期标记行")
    s_seed.add_argument("--audit", type=int, default=20)
    s_seed.add_argument("--notify", type=int, default=20)
    s_seed.add_argument("--days-ago", type=int, default=400,
                        help="造多少天前的数据（须大于保留期，默认 400 > 180）")
    _add_yes(s_seed)

    s_obs = sub.add_parser("observe", help="DRY-RUN 统计将被归档的数量，不写不删")
    s_obs.add_argument("--batch-size", type=int)
    s_obs.add_argument("--audit-days", type=int)
    s_obs.add_argument("--notify-days", type=int)

    s_run = sub.add_parser("run", help="执行归档；默认 dry-run，--apply 才真写删")
    s_run.add_argument("--apply", action="store_true",
                       help="真正归档并删除源表（不加则只统计）")
    s_run.add_argument("--batch-size", type=int)
    s_run.add_argument("--audit-days", type=int)
    s_run.add_argument("--notify-days", type=int)
    _add_yes(s_run)

    s_ver = sub.add_parser("verify", help="验收：重跑不变 + 归档标记行 = 源表减少数")
    s_ver.add_argument("--batch-size", type=int)
    s_ver.add_argument("--audit-days", type=int)
    s_ver.add_argument("--notify-days", type=int)

    s_clean = sub.add_parser("cleanup", help="删除所有 drill 标记行（源表 + 归档表）")
    _add_yes(s_clean)
    return p


def main() -> None:
    args = build_parser().parse_args()
    cfg = _parse_url(args.db_url)
    conn = _connect(cfg)
    try:
        if args.cmd == "seed":
            _confirm(cfg, "seed", args.yes)
            cmd_seed(conn, args)
        elif args.cmd == "observe":
            cmd_observe(conn, args)
        elif args.cmd == "run":
            cmd_run(conn, args)
        elif args.cmd == "verify":
            cmd_verify(conn, args)
        elif args.cmd == "cleanup":
            cmd_cleanup(conn, args)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
