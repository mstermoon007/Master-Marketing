#!/usr/bin/env python3
"""P14 套餐到期提醒只读核查脚本。

只执行 SELECT，不写库、不改配置，可在授权后对生产做只读核查。

核查内容：
1. 调度心跳：`p13_subscription_remind` 等作业的 `next_run_at` / `tz` / `expected_run_at`；
2. 未来 7 天内到期的空间订阅（提醒目标预测）；
3. `subscription_expiry` 通知记录的状态分布与最近记录；
4. 按 `(user_id, scope_key, period_key)` 检查是否存在重复提醒（应被唯一键拦住）；
5. 打印需在服务器侧人工核对的配置项（脚本无法读取进程环境变量）。

用法：
    python3 scripts/p14_readonly_check.py \
      --db-url mysql://readonly_user:pass@host:3306/jinribao
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql  # noqa: E402
from pymysql.cursors import DictCursor  # noqa: E402

JOB_IDS = (
    "p6_daily_remind", "p6_missing_remind", "p6_due_remind",
    "p13_subscription_remind", "p10_retention", "p16_virtual_payment_sync",
)
REMIND_DAYS = 7


def _parse_url(url: str) -> dict:
    parsed = urlparse(url)
    database = unquote(parsed.path.lstrip("/"))
    if not parsed.hostname or not database:
        raise RuntimeError("--db-url 格式应为 mysql://user:pass@host:port/dbname")
    return {
        "host": parsed.hostname,
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or "root"),
        "password": unquote(parsed.password or ""),
        "database": database,
    }


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _days_left(expires_at: str, now: datetime) -> int | None:
    try:
        moment = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment - now).days


def _print_heartbeats(cur) -> None:
    cur.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'scheduler_heartbeats'"
    )
    available = {row["COLUMN_NAME"] for row in cur.fetchall()}
    fields = [name for name in (
        "job_id", "next_run_at", "tz", "expected_run_at", "last_status",
        "last_run_at", "consecutive_failures", "zero_archive_days",
    ) if name in available]
    if "job_id" not in fields:
        print("\n[1] 调度心跳：表不存在或缺 job_id 列")
        return

    marks = ", ".join(["%s"] * len(JOB_IDS))
    cur.execute(
        "SELECT %s FROM `scheduler_heartbeats` WHERE `job_id` IN (%s) ORDER BY `job_id`"
        % (", ".join("`%s`" % name for name in fields), marks),
        JOB_IDS,
    )
    rows = cur.fetchall()
    print("\n[1] 调度心跳（重点看 p13_subscription_remind 的 next_run_at/tz）")
    if not rows:
        print("    无心跳记录")
        return
    for row in rows:
        print("    " + " ".join("%s=%s" % (name, row.get(name)) for name in fields))


def _print_expiring(cur, now: datetime) -> None:
    cutoff = _iso(now + timedelta(days=REMIND_DAYS))
    cur.execute(
        "SELECT workspace_id, plan_code, status, expires_at "
        "FROM `workspace_subscriptions` "
        "WHERE `status` IN ('active', 'trial') AND `expires_at` IS NOT NULL "
        "AND `expires_at` <= %s ORDER BY `expires_at` ASC",
        (cutoff,),
    )
    rows = cur.fetchall()
    print("\n[2] 未来 %d 天内到期的订阅（提醒目标预测）：%d 条" % (REMIND_DAYS, len(rows)))
    for row in rows:
        left = _days_left(row["expires_at"], now)
        print("    workspace={workspace_id} plan={plan_code} status={status} "
              "expires={expires_at} 剩余={left}天".format(left=left, **row))


def _print_reminder_logs(cur) -> None:
    cur.execute(
        "SELECT `status`, COUNT(*) AS c FROM `notification_logs` "
        "WHERE `notify_type` = 'subscription_expiry' GROUP BY `status`"
    )
    print("\n[3] subscription_expiry 通知状态分布")
    rows = cur.fetchall()
    if not rows:
        print("    暂无提醒记录")
    for row in rows:
        print("    status=%s count=%s" % (row["status"], row["c"]))

    cur.execute(
        "SELECT `user_id`, `scope_key`, `period_key`, COUNT(*) AS c "
        "FROM `notification_logs` WHERE `notify_type` = 'subscription_expiry' "
        "GROUP BY `user_id`, `scope_key`, `period_key` HAVING c > 1 LIMIT 20"
    )
    duplicates = cur.fetchall()
    print("\n[4] 重复提醒检查（应为 0 行）")
    if not duplicates:
        print("    未发现重复")
    for row in duplicates:
        print("    user=%s scope=%s period=%s count=%s" % (
            row["user_id"], row["scope_key"], row["period_key"], row["c"]))

    cur.execute(
        "SELECT `created_at`, `period_key`, `scope_key`, `status`, `error_message` "
        "FROM `notification_logs` WHERE `notify_type` = 'subscription_expiry' "
        "ORDER BY `created_at` DESC LIMIT 10"
    )
    print("\n[5] 最近 10 条 subscription_expiry 记录")
    for row in cur.fetchall():
        print("    {created_at} period={period_key} scope={scope_key} "
              "status={status} err={error_message}".format(**row))


def main() -> None:
    parser = argparse.ArgumentParser(description="P14 套餐到期提醒只读核查（仅 SELECT）")
    parser.add_argument("--db-url", required=True,
                        help="mysql://user:pass@host:port/dbname")
    args = parser.parse_args()
    cfg = _parse_url(args.db_url)
    now = datetime.now(timezone.utc)

    print("只读模式：仅执行 SELECT，不写库。库=%s@%s:%s" % (
        cfg["database"], cfg["host"], cfg["port"]))
    print("当前 UTC 时间：%s" % _iso(now))

    conn = pymysql.connect(
        host=cfg["host"], port=cfg["port"], user=cfg["user"],
        password=cfg["password"], database=cfg["database"], charset="utf8mb4",
        autocommit=True, cursorclass=DictCursor,
    )
    try:
        with conn.cursor() as cur:
            _print_heartbeats(cur)
            _print_expiring(cur, now)
            _print_reminder_logs(cur)
    finally:
        conn.close()

    print("\n[6] 需在服务器侧人工核对的配置（脚本无法读取进程环境变量）")
    print("    WX_TMPL_SUBSCRIPTION_EXPIRY：订阅消息模板 ID，未配置则提醒只落库不发送")
    print("    PLATFORM_ADMIN_UIDS：平台管理员 openid 白名单")
    print("    SUBSCRIPTION_REMIND_TIME：提醒时间（默认 10:00，须与心跳 next_run_at 一致）")
    print("    SCHEDULER_TZ：调度时区（应为 Asia/Shanghai）")


if __name__ == "__main__":
    main()
