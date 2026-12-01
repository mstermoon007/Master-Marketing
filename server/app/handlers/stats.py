"""个人统计（B2）：getMyStats。

只读本人数据；团队访问由 require_member 判定，跨团队请求直接拒绝。
"""
from datetime import date as date_cls

from ..services import personal
from .common import BusinessError, require_date, require_member

_MAX_STATS_DAYS = 366


def get_my_stats(conn, uid, p):
    team_id = p.get("teamId")
    if not team_id:
        raise BusinessError("参数错误：team_id 缺失")
    from_day = require_date(p.get("from"), "开始日期")
    to_day = require_date(p.get("to"), "结束日期")
    if to_day < from_day:
        raise BusinessError("结束日期不能早于开始日期")
    span = (date_cls.fromisoformat(to_day) - date_cls.fromisoformat(from_day)).days + 1
    if span > _MAX_STATS_DAYS:
        raise BusinessError("统计周期不能超过 %d 天" % _MAX_STATS_DAYS)
    require_member(conn, uid, team_id)
    return personal.compute_stats(conn, uid, team_id, from_day, to_day)


HANDLERS = {
    "getMyStats": get_my_stats,
}
