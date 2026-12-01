import type { FieldDef } from '../api/types'

export type TemplateField = FieldDef

export const FIELD_TYPES = [
  { value: 'text', label: '单行文本' },
  { value: 'textarea', label: '多行文本' },
  { value: 'integer', label: '整数' },
  { value: 'decimal', label: '小数' },
  { value: 'money', label: '金额' },
  { value: 'select', label: '单选' },
  { value: 'multiselect', label: '多选' },
  { value: 'date', label: '日期' },
  { value: 'group', label: '分组' },
]

export const STAT_TYPES = [
  { value: 'none', label: '不统计' },
  { value: 'sum', label: '求和' },
  { value: 'count', label: '计数' },
  { value: 'avg', label: '平均' },
]

const FIELD_TYPE_VALUES = new Set(FIELD_TYPES.map((item) => item.value))
const STAT_TYPE_VALUES = new Set(STAT_TYPES.map((item) => item.value))

export function createField(): TemplateField {
  return {
    fieldKey: '',
    label: '',
    type: 'text',
    required: false,
    statType: 'none',
    options: [],
  }
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

export function normalizeFields(input: unknown): TemplateField[] {
  if (!Array.isArray(input)) return []
  return input.filter((item) => item && typeof item === 'object').map((item: any) => {
    const type = FIELD_TYPE_VALUES.has(item.type) ? item.type : 'text'
    const options = Array.isArray(item.options)
      ? item.options.map((opt: unknown) => asString(opt)).filter(Boolean)
      : []
    const field: TemplateField = {
      ...item,
      fieldKey: asString(item.fieldKey),
      label: asString(item.label),
      type,
      required: Boolean(item.required),
      options,
    }
    // 不主动补 statType：历史模板可能用 aggregate 配置，补 'none' 会覆盖既有统计语义
    if (item.statType !== undefined) {
      field.statType = STAT_TYPE_VALUES.has(item.statType) ? item.statType : 'none'
    }
    if (item.unit !== undefined) field.unit = asString(item.unit)
    if (item.analysisCategory !== undefined) field.analysisCategory = asString(item.analysisCategory)
    if (item.placeholderText !== undefined) field.placeholderText = asString(item.placeholderText)
    if (item.parentKey !== undefined) field.parentKey = asString(item.parentKey)
    return field
  })
}

export function validateFields(fields: TemplateField[]): string[] {
  const errors: string[] = []
  const seen = new Set<string>()
  const groupKeys = new Set(
    fields.filter((field) => field.type === 'group').map((field) => field.fieldKey).filter(Boolean),
  )

  fields.forEach((field, index) => {
    const label = field.label || field.fieldKey || `第 ${index + 1} 个字段`
    if (!field.fieldKey) {
      errors.push(`${label}：字段标识不能为空`)
    } else if (seen.has(field.fieldKey)) {
      errors.push(`${label}：字段标识重复`)
    } else {
      seen.add(field.fieldKey)
    }
    if (!field.type || !FIELD_TYPE_VALUES.has(field.type)) {
      errors.push(`${label}：字段类型不合法`)
    }
    if ((field.type === 'select' || field.type === 'multiselect') && !(field.options || []).length) {
      errors.push(`${label}：单选/多选必须填写选项`)
    }
    if (field.parentKey && !groupKeys.has(field.parentKey)) {
      errors.push(`${label}：所属分组不存在`)
    }
  })
  return errors
}

export function parseFieldsText(text: string): { fields: TemplateField[]; errors: string[] } {
  let raw: unknown
  try {
    raw = JSON.parse(text || '[]')
  } catch {
    return { fields: [], errors: ['字段定义必须是合法的 JSON 数组'] }
  }
  if (!Array.isArray(raw)) {
    return { fields: [], errors: ['字段定义必须是数组'] }
  }
  const fields = normalizeFields(raw)
  return { fields, errors: validateFields(fields) }
}

export function serializeFields(fields: TemplateField[]): string {
  return JSON.stringify(fields, null, 2)
}
