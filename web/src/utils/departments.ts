import type { DepartmentNode } from '../api/types'

export interface DepartmentOption {
  label: string
  value: string
}

/** 将部门树扁平化为下拉选项，按层级用全角空格缩进。 */
export function flattenDepartmentOptions(nodes: DepartmentNode[]): DepartmentOption[] {
  const out: DepartmentOption[] = []
  const walk = (list: DepartmentNode[], depth: number) => {
    list.forEach((node) => {
      out.push({ label: `${'　'.repeat(depth)}${node.name}`, value: node.id })
      walk(node.children || [], depth + 1)
    })
  }
  walk(nodes, 0)
  return out
}
