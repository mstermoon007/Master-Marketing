"""个人填报统计（B2）。

口径约束：
- 应提交口径一律复用 services.expected（任务优先、无任务回退模板、workdays_only）；
- 数值字段按模板 statType 处理，缺失值跳过、不补零；
- 提交率分母为 0 时返回 null；
- 只统计 JWT 身份本人，不接收客户端 user_id。
"""
from datetime import date as date_cls

from .. import db
from . import expected, metrics


def _iter_days(from_day, to_day):
    cursor = date_cls.fromisoformat(from_day)
    last = date_cls.fromisoformat(to_day)
    while cursor <= last:
        yield cursor.strftime("%Y-%m-%d")
        cursor = date_cls.fromordinal(cursor.toordinal() + 1)


def _rate_text(rate):
    return "数据不足" if rate is None else "%.1f%%" % (rate * 100)


def _numeric_fields(templates):
    fields = {}
    for template in templates:
        for field in template.get("fields") or []:
            if not isinstance(field, dict):
                continue
            key = field.get("fieldKey")
            if not key or key in fields:
                continue
            method = metrics.stat_type(field)
            if method not in ("sum", "avg"):
                continue
            fields[key] = {
                "fieldKey": key,
                "label": field.get("label") or key,
                "unit": field.get("unit") or "",
                "method": method,
            }
    return fields


def _entry_rows(conn, team_id, uid, from_day, to_day):
    rows = db.query(
        conn,
        "SELECT * FROM `daily_entries` WHERE team_id = %s AND user_id = %s "
        "AND entry_date BETWEEN %s AND %s ORDER BY entry_date ASC, id ASC",
        (team_id, uid, from_day, to_day),
    )
    return db.rows_to_dicts(rows, "daily_entries")


def _field_day_values(entries, fields):
    """按日聚合本人已提交明细：sum 求和、avg 返回当日均值，无有效值返回 None。"""
    acc = {key: {} for key in fields}
    for entry in entries:
        if entry.get("status") != "submitted":
            continue
        day = entry.get("entry_date")
        for row in entry.get("form_data") or []:
            values = row.get("values") if isinstance(row, dict) else None
            if not isinstance(values, dict):
                continue
            for key in fields:
                raw = values.get(key)
                if raw is None or raw == "":
                    continue
                num = metrics.as_number(raw)
                if num is None:
                    continue
                bucket = acc[key].setdefault(day, {"sum": 0.0, "count": 0})
                bucket["sum"] += num
                bucket["count"] += 1

    out = []
    for key in sorted(fields):
        meta = fields[key]
        points = []
        for day in sorted(acc[key]):
            bucket = acc[key][day]
            if meta["method"] == "avg":
                value = bucket["sum"] / bucket["count"] if bucket["count"] else None
            else:
                value = bucket["sum"]
            points.append({
                "date": day,
                "value": None if value is None else round(value, 2),
            })
        out.append(dict(meta, days=points))
    return out


def _compute_for(members, templates, tasks, rows, uid, from_day, to_day, today):
    by_day = {}
    for entry in rows:
        by_day.setdefault(entry.get("entry_date"), entry)

    daily = []
    flags = []
    expected_days = 0
    submitted_days = 0
    overdue_days = 0
    backfill_count = 0

    for day in _iter_days(from_day, to_day):
        day_members, source = expected.expected_for_day(members, tasks, templates, day)
        is_expected = any(m.get("user_id") == uid for m in day_members)
        entry = by_day.get(day)
        submitted = bool(entry and entry.get("status") == "submitted")

        if is_expected:
            expected_days += 1
            if submitted:
                submitted_days += 1
                created = str(entry.get("created_at") or "")
                if created and created[:10] > day:
                    backfill_count += 1
            elif day < today:
                overdue_days += 1

        flags.append((day, is_expected, submitted))
        rate = None
        if is_expected:
            rate = 1.0 if submitted else 0.0
        daily.append({
            "date": day,
            "expected": is_expected,
            "submitted": submitted,
            "rate": rate,
            "rateText": _rate_text(rate) if is_expected else "无需提交",
            "source": source,
        })

    current_streak = 0
    for day, is_expected, submitted in reversed(flags):
        if day > today or not is_expected:
            continue
        if not submitted:
            break
        current_streak += 1

    longest_streak = 0
    run = 0
    for _day, is_expected, submitted in flags:
        if not is_expected:
            continue
        if submitted:
            run += 1
            longest_streak = max(longest_streak, run)
        else:
            run = 0

    rate = (submitted_days / expected_days) if expected_days else None
    return {
        "userId": uid,
        "from": from_day,
        "to": to_day,
        "today": today,
        "expectedDays": expected_days,
        "submittedDays": submitted_days,
        "submitRate": None if rate is None else round(rate, 4),
        "submitRateText": _rate_text(rate),
        "overdueDays": overdue_days,
        "backfillCount": backfill_count,
        "currentStreak": current_streak,
        "longestStreak": longest_streak,
        "daily": daily,
        "numericFields": _field_day_values(rows, _numeric_fields(templates)),
    }


def compute_stats(conn, uid, team_id, from_day, to_day):
    members = expected.load_active_members(conn, team_id)
    templates = expected.load_published_templates(conn, team_id, to_day)
    tasks = expected.load_tasks(conn, team_id, from_day, to_day)
    stats = _compute_for(
        members, templates, tasks,
        _entry_rows(conn, team_id, uid, from_day, to_day),
        uid, from_day, to_day, expected.local_today(),
    )
    stats["teamId"] = team_id
    return stats


def compute_members_stats(conn, team_id, from_day, to_day):
    """批量计算全团队个人统计：成员/模板/任务/明细各取一次，避免逐人查询。"""
    members = expected.load_active_members(conn, team_id)
    templates = expected.load_published_templates(conn, team_id, to_day)
    tasks = expected.load_tasks(conn, team_id, from_day, to_day)
    rows = db.rows_to_dicts(db.query(
        conn,
        "SELECT * FROM `daily_entries` WHERE team_id = %s "
        "AND entry_date BETWEEN %s AND %s ORDER BY entry_date ASC, id ASC",
        (team_id, from_day, to_day),
    ), "daily_entries")
    grouped = {}
    for entry in rows:
        grouped.setdefault(entry.get("user_id"), []).append(entry)

    today = expected.local_today()
    out = []
    for member in members:
        uid = member.get("user_id")
        if not uid:
            continue
        stats = _compute_for(
            members, templates, tasks, grouped.get(uid, []),
            uid, from_day, to_day, today,
        )
        stats["teamId"] = team_id
        stats["name"] = member.get("name") or uid
        stats["role"] = member.get("role") or ""
        out.append(stats)
    out.sort(key=lambda item: (str(item.get("name") or ""), str(item.get("userId") or "")))
    return out
