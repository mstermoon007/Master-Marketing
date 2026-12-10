"""首页 3 图 Banner：公开接口契约与服务层字段裁剪。"""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import home_banners

client = TestClient(main.app)


class _FakeConn:
    def __enter__(self):
        return object()

    def __exit__(self, *_args):
        return False


def test_public_endpoint_is_readable_without_login(monkeypatch):
    rows = [{
        "id": "a" * 24, "slot": 1, "title": "快速填报", "description": "说明",
        "image_url": None, "link_type": "page", "link_value": "/pages/report/report",
        "is_ad": 0,
    }]
    monkeypatch.setattr(main.db, "connection", lambda: _FakeConn())
    monkeypatch.setattr(home_banners, "list_public_banners", lambda _conn: rows)

    resp = client.get("/marketing/home-banners")

    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "data": {"banners": rows}}


def test_public_endpoint_contract_shape(monkeypatch):
    """契约固化：响应体为 data.banners（不是 data 数组），公开字段不含运营字段。"""
    rows = [{
        "id": "a" * 24, "slot": 1, "title": "快速填报", "description": "说明",
        "image_url": None, "link_type": "page", "link_value": "/pages/report/report",
        "is_ad": 0,
    }]
    monkeypatch.setattr(main.db, "connection", lambda: _FakeConn())
    monkeypatch.setattr(home_banners, "list_public_banners", lambda _conn: rows)

    body = client.get("/marketing/home-banners").json()

    assert set(body) == {"ok", "data"}
    assert set(body["data"]) == {"banners"}
    assert body["data"]["banners"] == rows


def test_link_type_contract_is_none_or_page():
    """契约固化：跳转类型仅 none/page，web/contact 未实现。"""
    assert home_banners.LINK_TYPES == ("none", "page")


def test_service_only_returns_public_fields_and_caps_at_three(monkeypatch):
    captured = {}

    def fake_query(_conn, sql, args):
        captured["sql"] = sql
        captured["args"] = args
        return [{
            "id": "b" * 24, "slot": 1, "title": "广告位", "description": "说明",
            "image_url": "https://api.example.com/banner.png", "link_type": "none",
            "link_value": None, "is_ad": 1, "created_by": "openid-secret",
        }]

    monkeypatch.setattr(home_banners.db, "query", fake_query)
    rows = home_banners.list_public_banners(object(), now="2026-12-08T00:00:00.000Z", limit=9)

    assert rows == [{
        "id": "b" * 24, "slot": 1, "title": "广告位", "description": "说明",
        "image_url": "https://api.example.com/banner.png", "link_type": "none",
        "link_value": None, "is_ad": 1,
    }]
    assert captured["args"][2] == 3
    assert "`status` = 'active'" in captured["sql"]
    assert "`start_at`" in captured["sql"] and "`end_at`" in captured["sql"]


@pytest.mark.parametrize("legacy_type,legacy_value", [
    ("web", "https://example.com/legacy"),
    ("contact", "support@example.com"),
])
def test_public_service_degrades_legacy_link_types_without_writing(
        monkeypatch, legacy_type, legacy_value):
    row = {
        "id": "c" * 24, "slot": 1, "title": "历史 Banner", "description": "说明",
        "image_url": None, "link_type": legacy_type, "link_value": legacy_value,
        "is_ad": 0,
    }
    monkeypatch.setattr(home_banners.db, "query", lambda *a: [row])
    monkeypatch.setattr(
        home_banners.db, "execute",
        lambda *a, **k: pytest.fail("公开读取不应自动改写历史 Banner"))

    banners = home_banners.list_public_banners(object())

    assert banners == [{
        **row,
        "link_type": "none",
        "link_value": None,
    }]
