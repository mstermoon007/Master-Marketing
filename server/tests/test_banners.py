"""P12 首页 Banner：管理权限、配置校验、统计聚合与匿名上报。"""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.handlers import BusinessError, banners
from app.services import home_banners, org

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _admin(monkeypatch):
    monkeypatch.setattr(org, "has_any_workspace_admin", lambda conn, uid: True)
    monkeypatch.setattr(banners, "audit", lambda *a, **k: None)


def _payload(**overrides):
    data = {
        "slot": 1,
        "title": "快速填报",
        "description": "按模板填写当日成果",
        "image_url": "https://cdn.example.com/banner.png",
        "link_type": "page",
        "link_value": "/pages/report/report",
        "sort": 10,
        "status": "active",
        "is_ad": 0,
        "start_at": None,
        "end_at": None,
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------- 权限

def test_banner_admin_requires_workspace_admin(monkeypatch):
    monkeypatch.setattr(org, "has_any_workspace_admin", lambda conn, uid: False)
    with pytest.raises(BusinessError, match="工作空间 owner/admin"):
        banners.list_home_banners(None, "openid-member", {})
    with pytest.raises(BusinessError, match="工作空间 owner/admin"):
        banners.save_home_banner(None, "openid-member", _payload())
    with pytest.raises(BusinessError, match="工作空间 owner/admin"):
        banners.get_banner_stats(None, "openid-member", {})


def test_banner_admin_rejects_team_manager(monkeypatch):
    """只有团队管理身份时，不得写入全局 Banner。"""
    monkeypatch.setattr(org, "has_any_workspace_admin", lambda conn, uid: False)
    monkeypatch.setattr(home_banners, "save_banner",
                        lambda *a: pytest.fail("团队 manager 不应保存全局 Banner"))
    with pytest.raises(BusinessError, match="工作空间 owner/admin"):
        banners.save_home_banner(None, "openid-team-manager", _payload())


def test_list_returns_admin_view(monkeypatch):
    monkeypatch.setattr(
        home_banners, "list_admin_banners", lambda conn: [{"id": "b1", "slot": 1}])
    assert banners.list_home_banners(None, "openid-owner", {}) == {
        "banners": [{"id": "b1", "slot": 1}]}


# ---------------------------------------------------------------- 配置校验

def _save(monkeypatch, payload):
    monkeypatch.setattr(
        home_banners, "save_banner",
        lambda conn, uid, values: {"id": "b1", **values})
    return banners.save_home_banner(None, "openid-owner", payload)


def test_save_rejects_invalid_slot(monkeypatch):
    with pytest.raises(BusinessError, match="位置"):
        _save(monkeypatch, _payload(slot=4))


def test_save_rejects_blank_title(monkeypatch):
    with pytest.raises(BusinessError, match="标题"):
        _save(monkeypatch, _payload(title="   "))


def test_save_rejects_non_https_image(monkeypatch):
    with pytest.raises(BusinessError, match="HTTPS"):
        _save(monkeypatch, _payload(image_url="http://insecure.example.com/a.png"))


def test_save_rejects_invalid_page_link(monkeypatch):
    with pytest.raises(BusinessError, match="/pages/"):
        _save(monkeypatch, _payload(link_value="https://evil.example.com"))


@pytest.mark.parametrize("link_type,link_value", [
    ("web", "https://example.com/landing"),
    ("contact", "support@example.com"),
])
def test_save_rejects_unsupported_link_types(monkeypatch, link_type, link_value):
    monkeypatch.setattr(
        home_banners, "save_banner",
        lambda *a: pytest.fail("不支持的跳转类型不应写入数据库"))
    with pytest.raises(BusinessError, match="跳转类型仅支持 none 或 page"):
        banners.save_home_banner(
            None, "openid-owner", _payload(link_type=link_type, link_value=link_value))


def test_save_rejects_page_link_without_value(monkeypatch):
    with pytest.raises(BusinessError, match="/pages/"):
        _save(monkeypatch, _payload(link_type="page", link_value=""))


def test_save_contract_limits_link_type_to_none_and_page():
    """契约固化：跳转类型仅 none/page，防止文档与实现再次漂移。"""
    assert home_banners.LINK_TYPES == ("none", "page")


def test_save_accepts_page_link(monkeypatch):
    result = _save(monkeypatch, _payload())
    assert result["banner"]["link_type"] == "page"
    assert result["banner"]["link_value"] == "/pages/report/report"


def test_save_rejects_reversed_schedule(monkeypatch):
    with pytest.raises(BusinessError, match="结束时间"):
        _save(monkeypatch, _payload(
            start_at="2026-12-10T00:00:00.000Z",
            end_at="2026-12-09T00:00:00.000Z",
        ))


def test_save_normalizes_values(monkeypatch):
    result = _save(monkeypatch, _payload(
        description="  ", image_url="", link_type="none", link_value="ignored",
        is_ad=True, status="inactive"))
    banner = result["banner"]
    assert banner["description"] is None
    assert banner["image_url"] is None
    assert banner["link_value"] is None
    assert banner["is_ad"] == 1
    assert banner["status"] == "inactive"


# ---------------------------------------------------------------- 统计

def test_stats_rejects_reversed_range(monkeypatch):
    with pytest.raises(BusinessError, match="不能晚于"):
        banners.get_banner_stats(None, "openid-owner", {
            "from": "2026-12-08", "to": "2026-12-01"})


def test_stats_rejects_oversized_range(monkeypatch):
    with pytest.raises(BusinessError, match="366"):
        banners.get_banner_stats(None, "openid-owner", {
            "from": "2024-01-01", "to": "2026-12-08"})


def test_stats_aggregates_by_banner_and_day(monkeypatch):
    captured = {}

    def fake_query(conn, sql, args=None):
        captured["sql"] = sql
        captured["args"] = args
        return [
            {"banner_id": "a" * 24, "stat_date": "2026-12-07",
             "impressions": 10, "clicks": 1},
            {"banner_id": "a" * 24, "stat_date": "2026-12-08",
             "impressions": 30, "clicks": 9},
            {"banner_id": "b" * 24, "stat_date": "2026-12-08",
             "impressions": 5, "clicks": 0},
        ]

    monkeypatch.setattr(home_banners.db, "query", fake_query)
    data = home_banners.query_stats(
        None, "2026-12-07", "2026-12-08", "a" * 24)

    assert "`stat_date` >= %s" in captured["sql"]
    assert captured["args"] == ("2026-12-07", "2026-12-08", "a" * 24)
    assert data["totals"] == {"impressions": 45, "clicks": 10, "ctr": 0.2222}
    by_id = {row["bannerId"]: row for row in data["byBanner"]}
    assert by_id["a" * 24]["ctr"] == 0.25
    assert by_id["b" * 24]["ctr"] == 0.0
    assert data["items"][1]["date"] == "2026-12-08"


# ---------------------------------------------------------------- 匿名上报

def test_track_event_is_anonymous_and_returns_tracked(monkeypatch):
    monkeypatch.setattr(
        main.home_banner_service, "record_event",
        lambda conn, banner_id, event: banner_id == "a" * 24 and event == "click")

    class _Conn:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(main.db, "connection", lambda: _Conn())
    resp = client.post("/marketing/banner-events",
                       json={"bannerId": "a" * 24, "event": "click"})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "data": {"tracked": True}}


def test_track_event_swallows_errors(monkeypatch):
    def boom(conn, banner_id, event):
        raise RuntimeError("db down")

    class _Conn:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(main.home_banner_service, "record_event", boom)
    monkeypatch.setattr(main.db, "connection", lambda: _Conn())
    resp = client.post("/marketing/banner-events",
                       json={"bannerId": "a" * 24, "event": "impression"})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "data": {"tracked": False}}


def test_record_event_ignores_unknown_event_and_bad_id(monkeypatch):
    monkeypatch.setattr(
        home_banners.db, "one",
        lambda *a, **k: pytest.fail("非法参数不应查库"))
    assert home_banners.record_event(None, "fallback-1", "impression") is False
    assert home_banners.record_event(None, "a" * 24, "unknown") is False
