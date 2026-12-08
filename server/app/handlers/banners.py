"""首页 Banner 管理（P12）。

- 固定 3 个位置，管理端按 slot 幂等保存；
- 权限：至少管理一个工作空间（团队 owner/manager 或空间 owner/admin），
  与 Web 扫码登录的准入边界一致；
- `trackBannerEvent` 不校验身份，供小程序匿名上报曝光/点击，失败静默。
"""
import re
from datetime import date as date_cls
from datetime import timedelta

from ..services import expected, home_banners
from .common import BusinessError, audit, require_date
from .web import managed_workspaces

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$")
_PAGE_RE = re.compile(r"^/pages/[A-Za-z0-9_\-/]+$")
_ID_RE = re.compile(r"^[0-9a-f]{24}$")

_MAX_STATS_DAYS = 366


def _require_banner_admin(conn, uid):
    if not managed_workspaces(conn, uid):
        raise BusinessError("仅团队创建人及以上权限人员可管理首页 Banner")


def _text(value, field, max_len, required=False):
    text = str(value or "").strip()
    if required and not text:
        raise BusinessError(field + "不能为空")
    if len(text) > max_len:
        raise BusinessError(field + "不能超过 %d 个字符" % max_len)
    return text


def _int_in(value, field, lo, hi, default=0):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    if number < lo or number > hi:
        raise BusinessError("%s需在 %d..%d 之间" % (field, lo, hi))
    return number


def _to_flag(value) -> int:
    return 1 if value in (True, 1, "1", "true", "True") else 0


def _iso_or_none(value, field):
    text = str(value or "").strip()
    if not text:
        return None
    if not _ISO_RE.fullmatch(text):
        raise BusinessError(field + "需为 ISO8601 UTC 时间")
    return text


def _clean_banner(payload):
    slot = _int_in(payload.get("slot"), "位置", 1, 3, default=0)
    title = _text(payload.get("title"), "标题", 64, required=True)
    description = _text(payload.get("description"), "描述", 255) or None
    image_url = _text(payload.get("image_url"), "图片地址", 512) or None
    if image_url and not image_url.lower().startswith("https://"):
        raise BusinessError("图片地址必须是 HTTPS")

    link_type = str(payload.get("link_type") or "none").strip()
    if link_type not in home_banners.LINK_TYPES:
        raise BusinessError("跳转类型不合法")
    link_value = _text(payload.get("link_value"), "跳转值", 512) or None
    if link_type == "page":
        if not link_value or not _PAGE_RE.fullmatch(link_value):
            raise BusinessError("站内页面地址需以 /pages/ 开头")
    elif link_type == "web":
        if not link_value or not link_value.lower().startswith("https://"):
            raise BusinessError("外部链接必须是 HTTPS")
    elif link_type == "contact":
        if not link_value:
            raise BusinessError("联系方式不能为空")
    else:
        link_value = None

    status = str(payload.get("status") or "active").strip()
    if status not in home_banners.STATUSES:
        raise BusinessError("状态不合法")

    start_at = _iso_or_none(payload.get("start_at"), "开始时间")
    end_at = _iso_or_none(payload.get("end_at"), "结束时间")
    if start_at and end_at and start_at > end_at:
        raise BusinessError("结束时间必须晚于开始时间")

    return {
        "slot": slot,
        "title": title,
        "description": description,
        "image_url": image_url,
        "link_type": link_type,
        "link_value": link_value,
        "sort": _int_in(payload.get("sort"), "排序", -9999, 9999, default=0),
        "status": status,
        "is_ad": _to_flag(payload.get("is_ad")),
        "start_at": start_at,
        "end_at": end_at,
    }


def list_home_banners(conn, uid, _payload):
    _require_banner_admin(conn, uid)
    return {"banners": home_banners.list_admin_banners(conn)}


def save_home_banner(conn, uid, payload):
    _require_banner_admin(conn, uid)
    values = _clean_banner(payload)
    saved = home_banners.save_banner(conn, uid, values)
    audit(
        conn, uid, None, "banner_save", "home_banners",
        (saved or {}).get("id"),
        {"slot": values["slot"], "status": values["status"], "isAd": bool(values["is_ad"])},
    )
    return {"banner": saved}


def get_banner_stats(conn, uid, payload):
    _require_banner_admin(conn, uid)
    today = expected.local_today()
    from_day = str(payload.get("from") or "").strip()
    to_day = str(payload.get("to") or "").strip()
    if not from_day:
        from_day = (date_cls.fromisoformat(today) - timedelta(days=6)).strftime("%Y-%m-%d")
    if not to_day:
        to_day = today
    require_date(from_day, "开始日期")
    require_date(to_day, "结束日期")
    if from_day > to_day:
        raise BusinessError("开始日期不能晚于结束日期")
    if (date_cls.fromisoformat(to_day) - date_cls.fromisoformat(from_day)).days > _MAX_STATS_DAYS:
        raise BusinessError("统计区间不能超过 %d 天" % _MAX_STATS_DAYS)

    banner_id = str(payload.get("bannerId") or "").strip().lower() or None
    if banner_id and not _ID_RE.fullmatch(banner_id):
        raise BusinessError("Banner ID 不合法")
    return home_banners.query_stats(conn, from_day, to_day, banner_id)


def track_banner_event(conn, _uid, payload):
    """匿名曝光/点击上报：任何异常都不向客户端抛错。"""
    tracked = home_banners.record_event(
        conn, payload.get("bannerId"), payload.get("event"))
    return {"tracked": tracked}


HANDLERS = {
    "listHomeBanners": list_home_banners,
    "saveHomeBanner": save_home_banner,
    "getBannerStats": get_banner_stats,
    "trackBannerEvent": track_banner_event,
}
