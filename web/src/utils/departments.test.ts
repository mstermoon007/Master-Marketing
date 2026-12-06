import { describe, expect, it } from 'vitest'
import type { DepartmentNode } from '../api/types'
import { flattenDepartmentOptions } from './departments'

function node(id: string, name: string, children?: DepartmentNode[]): DepartmentNode {
  return {
    id,
    workspace_id: 'W',
    parent_id: null,
    name,
    depth: 0,
    status: 'active',
    children,
  }
}

describe('flattenDepartmentOptions', () => {
  it('按层级缩进并保持父子顺序', () => {
    const options = flattenDepartmentOptions([
      node('a', '总部', [node('b', '华东', [node('c', '上海')])]),
      node('d', '华南'),
    ])

    expect(options.map((item) => [item.value, item.label])).toEqual([
      ['a', '总部'],
      ['b', '　华东'],
      ['c', '　　上海'],
      ['d', '华南'],
    ])
  })

  it('空树返回空数组', () => {
    expect(flattenDepartmentOptions([])).toEqual([])
  })
})
