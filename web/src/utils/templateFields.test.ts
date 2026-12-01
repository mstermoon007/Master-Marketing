import { describe, expect, it } from 'vitest'
import { normalizeFields, parseFieldsText, serializeFields, validateFields } from './templateFields'

describe('templateFields', () => {
  it('normalizes valid fields and keeps statistics attributes', () => {
    const fields = normalizeFields([
      { fieldKey: 'visits', label: '到访', type: 'integer', required: 1, statType: 'sum', unit: '次' },
    ])
    expect(fields).toHaveLength(1)
    expect(fields[0].required).toBe(true)
    expect(fields[0].statType).toBe('sum')
    expect(validateFields(fields)).toEqual([])
  })

  it('does not inject statType into legacy fields relying on aggregate', () => {
    const fields = normalizeFields([
      { fieldKey: 'amount', label: '金额', type: 'money', aggregate: { enabled: true, method: 'sum' } },
    ])
    expect(fields[0].statType).toBeUndefined()
    expect((fields[0] as any).aggregate).toEqual({ enabled: true, method: 'sum' })
  })

  it('rejects duplicate field keys', () => {
    const fields = normalizeFields([
      { fieldKey: 'a', label: 'A', type: 'text' },
      { fieldKey: 'a', label: 'B', type: 'text' },
    ])
    expect(validateFields(fields).some((item) => item.includes('重复'))).toBe(true)
  })

  it('requires options for select and multiselect', () => {
    const fields = normalizeFields([{ fieldKey: 'channel', label: '渠道', type: 'select' }])
    expect(validateFields(fields).some((item) => item.includes('选项'))).toBe(true)
  })

  it('rejects parentKey that does not exist', () => {
    const fields = normalizeFields([
      { fieldKey: 'a', label: 'A', type: 'text', parentKey: 'missing-group' },
    ])
    expect(validateFields(fields).some((item) => item.includes('分组'))).toBe(true)
  })

  it('parses JSON text and reports malformed input', () => {
    const ok = parseFieldsText(serializeFields(normalizeFields([
      { fieldKey: 'note', label: '备注', type: 'textarea' },
    ])))
    expect(ok.errors).toEqual([])
    expect(ok.fields[0].type).toBe('textarea')

    const bad = parseFieldsText('{')
    expect(bad.fields).toEqual([])
    expect(bad.errors[0]).toContain('JSON')
  })
})
