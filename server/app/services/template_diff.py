"""模板版本 Diff 与字段字典（B4）。

纯函数实现，不访问数据库：
- `build_diff(base, target)` 对比同一 template_id 的两个版本；
- `build_dictionary(rows)` 汇总团队全部模板字段并检测类型/单位/统计口径冲突。

调用方（handlers/templates.py）负责加载数据与权限校验。
"""
from . import metrics

FIELD_PROPERTIES = (
    ("label", "名称"),
    ("type", "类型"),
    ("required", "必填"),
    ("unit", "单位"),
    ("statType", "统计口径"),
    ("options", "选项"),
    ("analysisCategory", "分析分类"),
    ("placeholderText", "提示文案"),
    ("parentKey", "所属分组"),
    ("validation", "校验范围"),
)

META_PROPERTIES = (
    ("name", "名称"),
    ("entryMode", "录入模式"),
    ("effectiveFrom", "生效日期"),
    ("status", "状态"),
    ("scope", "适用范围"),
)

_TYPE_TEXT = {
    "text": "单行文本",
    "textarea": "多行文本",
    "integer": "整数",
    "decimal": "小数",
    "money": "金额",
    "select": "单选",
    "multiselect": "多选",
    "date": "日期",
    "group": "分组",
}
_STAT_TEXT = {"none": "不统计", "sum": "求和", "count": "计数", "avg": "平均"}
_STATUS_TEXT = {"draft": "草稿", "published": "已发布", "archived": "已归档"}
_ENTRY_TEXT = {"single": "单条", "multiple": "多条"}


def _field_key(field):
    if not isinstance(field, dict):
        return ""
    return str(field.get("fieldKey") or "").strip()


def _field_map(fields):
    out = {}
    for field in fields or []:
        key = _field_key(field)
        if key and key not in out:
            out[key] = field
    return out


def _field_value(field, key):
    if key == "statType":
        return metrics.stat_type(field)
    if key == "options":
        return [str(item) for item in (field.get("options") or []) if str(item)]
    if key == "validation":
        value = field.get("validation")
        if not isinstance(value, dict):
            return {}
        return {
            k: value[k] for k in ("min", "max")
            if value.get(k) is not None
        }
    if key == "required":
        return bool(field.get("required"))
    if key == "type":
        return field.get("type") or "text"
    return field.get(key) or ""


def _field_text(key, value):
    if key == "type":
        return _TYPE_TEXT.get(value, value)
    if key == "statType":
        return _STAT_TEXT.get(value, value)
    if key == "required":
        return "是" if value else "否"
    if key == "options":
        return "、".join(value) if value else "（无）"
    if key == "validation":
        if not value:
            return "（无）"
        parts = []
        if "min" in value:
            parts.append("最小 %s" % value["min"])
        if "max" in value:
            parts.append("最大 %s" % value["max"])
        return "，".join(parts) or "（无）"
    return "" if value in (None, "") else str(value)


def _meta_value(row, key):
    if key == "entryMode":
        return row.get("entry_mode") or "single"
    if key == "effectiveFrom":
        return row.get("effective_from") or ""
    if key == "status":
        return row.get("status") or ""
    if key == "scope":
        scope = row.get("scope")
        return scope if isinstance(scope, dict) else {"type": "all"}
    return row.get(key) or ""


def _scope_text(scope):
    if not isinstance(scope, dict) or not scope.get("type") or scope["type"] == "all":
        return "全员"
    if scope["type"] == "members":
        return "指定成员（%d 人）" % len(scope.get("memberIds") or [])
    if scope["type"] == "roles":
        values = [str(item) for item in (scope.get("roles") or [])]
        return "指定角色：" + ("、".join(values) if values else "无")
    return "全员"


def _meta_text(key, value):
    if key == "entryMode":
        return _ENTRY_TEXT.get(value, value)
    if key == "status":
        return _STATUS_TEXT.get(value, value)
    if key == "scope":
        return _scope_text(value)
    return "" if value in (None, "") else str(value)


def _brief(field):
    key = _field_key(field)
    field_type = _field_value(field, "type")
    stat_type = _field_value(field, "statType")
    return {
        "fieldKey": key,
        "label": field.get("label") or key,
        "type": field_type,
        "typeText": _TYPE_TEXT.get(field_type, field_type),
        "required": bool(field.get("required")),
        "unit": field.get("unit") or "",
        "statType": stat_type,
        "statTypeText": _STAT_TEXT.get(stat_type, stat_type),
    }


def _version_brief(row):
    status = row.get("status") or ""
    return {
        "id": row.get("id"),
        "templateId": row.get("template_id"),
        "version": int(row.get("version") or 1),
        "name": row.get("name") or "",
        "status": status,
        "statusText": _STATUS_TEXT.get(status, status),
        "effectiveFrom": row.get("effective_from") or "",
        "entryMode": row.get("entry_mode") or "single",
        "fieldCount": len(row.get("fields") or []),
    }


def build_diff(base, target):
    """返回结构化差异；调用方需保证两个版本属于同一 team + template_id。"""
    base_fields = _field_map(base.get("fields"))
    target_fields = _field_map(target.get("fields"))

    added = [_brief(target_fields[key]) for key in sorted(target_fields) if key not in base_fields]
    removed = [_brief(base_fields[key]) for key in sorted(base_fields) if key not in target_fields]

    modified = []
    unchanged = 0
    for key in sorted(set(base_fields) & set(target_fields)):
        changes = []
        for prop, label in FIELD_PROPERTIES:
            before = _field_value(base_fields[key], prop)
            after = _field_value(target_fields[key], prop)
            if before == after:
                continue
            changes.append({
                "property": prop,
                "label": label,
                "base": before,
                "target": after,
                "baseText": _field_text(prop, before),
                "targetText": _field_text(prop, after),
            })
        if changes:
            modified.append({
                "fieldKey": key,
                "label": target_fields[key].get("label")
                or base_fields[key].get("label") or key,
                "changes": changes,
            })
        else:
            unchanged += 1

    meta = []
    for prop, label in META_PROPERTIES:
        before = _meta_value(base, prop)
        after = _meta_value(target, prop)
        meta.append({
            "property": prop,
            "label": label,
            "base": before,
            "target": after,
            "baseText": _meta_text(prop, before),
            "targetText": _meta_text(prop, after),
            "changed": before != after,
        })

    return {
        "teamId": base.get("team_id"),
        "templateId": base.get("template_id"),
        "base": _version_brief(base),
        "target": _version_brief(target),
        "meta": meta,
        "added": added,
        "removed": removed,
        "modified": modified,
        "unchangedCount": unchanged,
        "summary": {
            "added": len(added),
            "removed": len(removed),
            "modified": len(modified),
            "unchanged": unchanged,
        },
    }


def _sorted(values):
    return sorted(str(item) for item in values if str(item))


def build_dictionary(rows):
    """汇总团队全部模板字段，按 fieldKey 聚合使用情况与冲突。"""
    buckets = {}
    template_ids = set()
    for row in rows or []:
        template_id = row.get("template_id")
        if template_id:
            template_ids.add(template_id)
        for field in row.get("fields") or []:
            key = _field_key(field)
            if not key:
                continue
            label = str(field.get("label") or key)
            field_type = _field_value(field, "type")
            unit = str(field.get("unit") or "")
            stat_type = _field_value(field, "statType")
            category = str(field.get("analysisCategory") or "")

            bucket = buckets.setdefault(key, {
                "labels": set(),
                "types": set(),
                "units": set(),
                "statTypes": set(),
                "analysisCategories": set(),
                "versions": [],
            })
            bucket["labels"].add(label)
            bucket["types"].add(field_type)
            bucket["statTypes"].add(stat_type)
            if unit:
                bucket["units"].add(unit)
            if category:
                bucket["analysisCategories"].add(category)
            bucket["versions"].append({
                "templateId": template_id,
                "version": int(row.get("version") or 1),
                "status": row.get("status") or "",
                "name": row.get("name") or "",
                "label": label,
                "type": field_type,
                "unit": unit,
                "statType": stat_type,
                "required": bool(field.get("required")),
            })

    fields = []
    conflict_fields = 0
    conflict_total = 0
    for key in sorted(buckets):
        bucket = buckets[key]
        labels = _sorted(bucket["labels"])
        types = _sorted(bucket["types"])
        units = _sorted(bucket["units"])
        stat_types = _sorted(bucket["statTypes"])
        categories = _sorted(bucket["analysisCategories"])

        conflicts = []
        if len(types) > 1:
            conflicts.append({
                "property": "type", "label": "字段类型", "values": types,
                "message": "字段类型不一致：%s" % " / ".join(types),
            })
        if len(labels) > 1:
            conflicts.append({
                "property": "label", "label": "名称", "values": labels,
                "message": "名称不一致：%s" % " / ".join(labels),
            })
        if len(units) > 1:
            conflicts.append({
                "property": "unit", "label": "单位", "values": units,
                "message": "单位不一致：%s" % " / ".join(units),
            })
        if len(stat_types) > 1:
            conflicts.append({
                "property": "statType", "label": "统计口径", "values": stat_types,
                "message": "统计口径不一致：%s" % " / ".join(stat_types),
            })
        if len(categories) > 1:
            conflicts.append({
                "property": "analysisCategory", "label": "分析分类",
                "values": categories,
                "message": "分析分类不一致：%s" % " / ".join(categories),
            })
        if conflicts:
            conflict_fields += 1
            conflict_total += len(conflicts)

        versions = sorted(
            bucket["versions"],
            key=lambda item: (str(item.get("templateId") or ""), -int(item.get("version") or 0)),
        )
        fields.append({
            "fieldKey": key,
            "labels": labels,
            "types": types,
            "units": units,
            "statTypes": stat_types,
            "analysisCategories": categories,
            "usageCount": len(versions),
            "templateCount": len({item["templateId"] for item in versions}),
            "conflicts": conflicts,
            "versions": versions,
        })

    return {
        "templateCount": len(template_ids),
        "fieldCount": len(fields),
        "conflictFieldCount": conflict_fields,
        "conflictCount": conflict_total,
        "fields": fields,
    }
