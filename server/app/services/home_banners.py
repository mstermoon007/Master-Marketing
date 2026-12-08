"""首页 3 图 Banner：公开只读查询 + 管理端配置 + 曝光/点击统计。

- 固定 3 个位置，数据库唯一键 `uk_home_banner_slot` 兜底；
- 公开查询只返回启用中且处于上下线时间窗口内的记录，按 sort 升序；
- 公开字段不含 `created_by` 等运营字段；
- 统计只按「Banner + 业务日期（东八区）」累加，不落任何用户标识。
"""
import re
from typing import Any, Dict, Optional

from .. import db
from . import expected

PUBLIC_COLUMNS = (
    "id", "slot", "title", "description", "image_url",
    "link_type", "link_value", "is_ad",
)

ADMIN_COLUMNS = (
    "id", "slot", "title", "description", "image_url", "link_type", "link_value",
    "sort", "status", "is_ad", "start_at", "end_at", "created_at", "updated_at",
)

LINK_TYPES = ("none", "page")
STATUSES = ("active", "inactive")

_ID_RE = re.compile(r"^[0-9a-f]{24}$")
_EVENT_INCREMENTS = {"impression": (1, 0), "click": (0, 1)}

_FILTER_SQL = """
    SELECT id, slot, title, description, image_url, link_type, link_value, is_ad
    FROM `home_banners`
    WHERE `status` = 'active'
      AND (`start_at` IS NULL OR `start_at` = '' OR `start_at` <= %s)
      AND (`end_at` IS NULL OR `end_at` = '' OR `end_at` >= %s)
    ORDER BY `sort` ASC, `slot` ASC
    LIMIT %s
"""

_LIST_ADMIN_SQL = """
    SELECT id, slot, title, description, image_url, link_type, link_value,
           sort, status, is_ad, start_at, end_at, created_at, updated_at
    FROM `home_banners`
    ORDER BY `slot` ASC
"""

_UPSERT_BANNER_SQL = """
    INSERT INTO `home_banners`
      (`id`, `slot`, `title`, `description`, `image_url`, `link_type`, `link_value`,
       `sort`, `status`, `is_ad`, `start_at`, `end_at`,
       `created_by`, `created_at`, `updated_at`)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE
      `title` = VALUES(`title`),
      `description` = VALUES(`description`),
      `image_url` = VALUES(`image_url`),
      `link_type` = VALUES(`link_type`),
      `link_value` = VALUES(`link_value`),
      `sort` = VALUES(`sort`),
      `status` = VALUES(`status`),
      `is_ad` = VALUES(`is_ad`),
      `start_at` = VALUES(`start_at`),
      `end_at` = VALUES(`end_at`),
      `updated_at` = VALUES(`updated_at`)
"""

_STATS_UPSERT_SQL = """
    INSERT INTO `banner_daily_stats`
      (`id`, `banner_id`, `stat_date`, `impressions`, `clicks`, `created_at`, `updated_at`)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE
      `impressions` = `impressions` + VALUES(`impressions`),
      `clicks` = `clicks` + VALUES(`clicks`),
      `updated_at` = VALUES(`updated_at`)
"""


def list_public_banners(conn, now: Optional[str] = None, limit: int = 3) -> list:
    """返回首页可展示的 Banner；历史不支持类型仅在读时降级，不回写数据库。"""
    moment = now or db.now_iso()
    size = max(1, min(int(limit), 3))
    rows = db.query(conn, _FILTER_SQL, (moment, moment, size))
    items = []
    for row in rows:
        item = {col: row.get(col) for col in PUBLIC_COLUMNS}
        if item["link_type"] not in LINK_TYPES:
            item["link_type"] = "none"
            item["link_value"] = None
        items.append(item)
    return items


def list_admin_banners(conn) -> list:
    """管理端视图：返回全部 3 个位置（含下线），不含 created_by。"""
    rows = db.query(conn, _LIST_ADMIN_SQL)
    return [{col: row.get(col) for col in ADMIN_COLUMNS} for row in rows]


def get_banner_by_slot(conn, slot: int) -> Optional[dict]:
    row = db.one(
        conn,
        "SELECT id, slot, title, description, image_url, link_type, link_value, "
        "sort, status, is_ad, start_at, end_at, created_at, updated_at "
        "FROM `home_banners` WHERE `slot` = %s LIMIT 1",
        (slot,),
    )
    return {col: row.get(col) for col in ADMIN_COLUMNS} if row else None


def save_banner(conn, uid: str, values: dict) -> Optional[dict]:
    """按 slot 幂等写入：存在则更新，不存在则插入。"""
    now = db.now_iso()
    db.execute(conn, _UPSERT_BANNER_SQL, (
        db.gen_id(),
        values["slot"],
        values["title"],
        values["description"],
        values["image_url"],
        values["link_type"],
        values["link_value"],
        values["sort"],
        values["status"],
        values["is_ad"],
        values["start_at"],
        values["end_at"],
        uid,
        now,
        now,
    ))
    return get_banner_by_slot(conn, values["slot"])


def record_event(conn, banner_id, event_type, stat_date: Optional[str] = None) -> bool:
    """曝光/点击累加。非法参数或 Banner 不存在时静默返回 False。"""
    increments = _EVENT_INCREMENTS.get(str(event_type or "").strip())
    normalized_id = str(banner_id or "").strip().lower()
    if not increments or not _ID_RE.fullmatch(normalized_id):
        return False

    banner = db.one(
        conn,
        "SELECT `id` FROM `home_banners` WHERE `id` = %s AND `status` = 'active' LIMIT 1",
        (normalized_id,),
    )
    if not banner:
        return False

    now = db.now_iso()
    db.execute(conn, _STATS_UPSERT_SQL, (
        db.gen_id(),
        normalized_id,
        stat_date or expected.local_today(),
        increments[0],
        increments[1],
        now,
        now,
    ))
    return True


def _ctr(impressions: int, clicks: int) -> Optional[float]:
    if impressions <= 0:
        return None
    return round(clicks / impressions, 4)


def query_stats(conn, from_day: str, to_day: str, banner_id: Optional[str] = None) -> dict:
    """按日返回统计明细、合计与分 Banner 汇总。"""
    sql = (
        "SELECT `banner_id`, `stat_date`, `impressions`, `clicks` "
        "FROM `banner_daily_stats` "
        "WHERE `stat_date` >= %s AND `stat_date` <= %s"
    )
    args = [from_day, to_day]
    if banner_id:
        sql += " AND `banner_id` = %s"
        args.append(banner_id)
    sql += " ORDER BY `stat_date` ASC, `banner_id` ASC"

    rows = db.query(conn, sql, tuple(args))
    items = []
    totals: Dict[str, Any] = {"impressions": 0, "clicks": 0}
    by_banner: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        impressions = int(row.get("impressions") or 0)
        clicks = int(row.get("clicks") or 0)
        banner_key = str(row.get("banner_id") or "")
        items.append({
            "bannerId": banner_key,
            "date": row.get("stat_date"),
            "impressions": impressions,
            "clicks": clicks,
            "ctr": _ctr(impressions, clicks),
        })
        totals["impressions"] += impressions
        totals["clicks"] += clicks
        bucket: Dict[str, Any] = by_banner.setdefault(
            banner_key, {"bannerId": banner_key, "impressions": 0, "clicks": 0})
        bucket["impressions"] += impressions
        bucket["clicks"] += clicks

    totals["ctr"] = _ctr(totals["impressions"], totals["clicks"])
    for bucket in by_banner.values():
        bucket["ctr"] = _ctr(bucket["impressions"], bucket["clicks"])

    return {
        "from": from_day,
        "to": to_day,
        "items": items,
        "totals": totals,
        "byBanner": list(by_banner.values()),
    }
