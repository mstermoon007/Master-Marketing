"""B4 模板版本 Diff 与字段字典。"""
import pytest

from app.handlers import templates as templates_handler
from app.handlers.common import BusinessError
from app.services import template_diff


def _field(key, label, field_type="text", **extra):
    data = {"fieldKey": key, "label": label, "type": field_type}
    data.update(extra)
    return data


def _version(version, fields, **extra):
    data = {
        "id": "id-%s" % version,
        "team_id": "T1",
        "template_id": "daily",
        "version": version,
        "name": "日报",
        "status": "published",
        "entry_mode": "single",
        "effective_from": "2026-11-01",
        "scope": {"type": "all"},
        "fields": fields,
    }
    data.update(extra)
    return data


def test_diff_added_removed_modified_and_meta():
    base = _version(1, [
        _field("amount", "金额", "decimal", unit="元", statType="sum",
               validation={"min": 0}),
        _field("note", "备注", "text"),
        _field("name", "姓名", "text", required=True),
    ])
    target = _version(2, [
        _field("amount", "金额（元）", "money", unit="元", statType="avg",
               validation={"min": 0, "max": 100}),
        _field("name", "姓名", "text", required=True),
        _field("visits", "到访", "integer", unit="次", statType="sum"),
    ], name="日报 v2", entry_mode="multiple", effective_from="2026-11-05",
        status="draft", scope={"type": "members", "memberIds": ["u1", "u2"]})

    result = template_diff.build_diff(base, target)

    assert result["templateId"] == "daily"
    assert result["summary"] == {"added": 1, "removed": 1, "modified": 1, "unchanged": 1}
    assert result["added"][0]["fieldKey"] == "visits"
    assert result["removed"][0]["fieldKey"] == "note"

    modified = result["modified"][0]
    assert modified["fieldKey"] == "amount"
    props = {item["property"]: item for item in modified["changes"]}
    assert props["label"]["baseText"] == "金额"
    assert props["label"]["targetText"] == "金额（元）"
    assert props["type"]["baseText"] == "小数"
    assert props["type"]["targetText"] == "金额"
    assert props["statType"]["targetText"] == "平均"
    assert props["validation"]["targetText"] == "最小 0，最大 100"

    meta = {item["property"]: item for item in result["meta"]}
    assert meta["name"]["changed"] is True
    assert meta["entryMode"]["targetText"] == "多条"
    assert meta["status"]["targetText"] == "草稿"
    assert meta["scope"]["targetText"] == "指定成员（2 人）"


def test_dictionary_detects_conflicts_and_usage():
    rows = [
        _version(2, [
            _field("amount", "金额", "decimal", unit="元", statType="sum"),
            _field("visits", "到访", "integer", unit="次", statType="sum"),
        ]),
        _version(1, [
            _field("amount", "金额（元）", "money", unit="万元", statType="avg"),
        ]),
        {
            "template_id": "weekly", "version": 1, "status": "draft", "name": "周报",
            "fields": [
                _field("amount", "金额", "decimal", unit="元", statType="sum"),
                _field("visits", "到访（次）", "integer", unit="次", statType="sum"),
                _field("", "空字段"),
            ],
        },
    ]

    result = template_diff.build_dictionary(rows)

    assert result["templateCount"] == 2
    assert result["fieldCount"] == 2
    assert result["conflictFieldCount"] == 2
    assert [item["fieldKey"] for item in result["fields"]] == ["amount", "visits"]

    amount = result["fields"][0]
    assert amount["usageCount"] == 3
    assert amount["templateCount"] == 2
    assert amount["types"] == ["decimal", "money"]
    assert amount["units"] == ["万元", "元"]
    assert amount["statTypes"] == ["avg", "sum"]
    assert {item["property"] for item in amount["conflicts"]} == {
        "type", "label", "unit", "statType",
    }

    visits = result["fields"][1]
    assert visits["usageCount"] == 2
    assert [item["property"] for item in visits["conflicts"]] == ["label"]


def test_diff_requires_two_ids():
    with pytest.raises(BusinessError, match="两个模板版本"):
        templates_handler.diff_template_versions(None, "u1", {"baseId": "a"})


def test_diff_rejects_different_templates(monkeypatch):
    rows = {
        "a": _version(1, []),
        "b": dict(_version(1, []), id="b", template_id="weekly"),
    }
    monkeypatch.setattr(templates_handler.db, "get_doc",
                        lambda conn, table, doc_id: rows.get(doc_id))
    with pytest.raises(BusinessError, match="同一模板"):
        templates_handler.diff_template_versions(
            None, "u1", {"baseId": "a", "targetId": "b"},
        )


def test_diff_requires_manager(monkeypatch):
    row = _version(1, [])
    monkeypatch.setattr(templates_handler.db, "get_doc",
                        lambda conn, table, doc_id: row)
    monkeypatch.setattr(templates_handler, "require_manager",
                        lambda conn, uid, team_id: (_ for _ in ()).throw(
                            BusinessError("你不是该团队管理员")))
    with pytest.raises(BusinessError, match="管理员"):
        templates_handler.diff_template_versions(
            None, "u1", {"baseId": "a", "targetId": "b"},
        )


def test_dictionary_requires_team_id():
    with pytest.raises(BusinessError, match="team_id"):
        templates_handler.get_template_field_dictionary(None, "u1", {})
