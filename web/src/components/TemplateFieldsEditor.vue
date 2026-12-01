<script setup lang="ts">
import { computed } from 'vue'
import type { TemplateField } from '../utils/templateFields'
import { FIELD_TYPES, STAT_TYPES, createField } from '../utils/templateFields'

const props = defineProps<{ modelValue: TemplateField[] }>()
const emit = defineEmits<{ 'update:modelValue': [TemplateField[]] }>()

const rows = computed(() => props.modelValue || [])
const groupOptions = computed(() =>
  rows.value
    .filter((field) => field.type === 'group' && field.fieldKey)
    .map((field) => ({ value: field.fieldKey, label: field.label || field.fieldKey })),
)

function update(next: TemplateField[]) {
  emit('update:modelValue', next)
}

function patch(index: number, key: keyof TemplateField, value: unknown) {
  update(rows.value.map((row, i) => (i === index ? { ...row, [key]: value } : row)))
}

function patchOptions(index: number, value: string) {
  const options = String(value || '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
  patch(index, 'options', options)
}

function addField() {
  update([...rows.value, createField()])
}

function removeField(index: number) {
  update(rows.value.filter((_, i) => i !== index))
}

function moveField(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= rows.value.length) return
  const next = rows.value.slice()
  const current = next[index]
  next[index] = next[target]
  next[target] = current
  update(next)
}
</script>

<template>
  <div class="field-editor">
    <div class="toolbar">
      <el-button size="small" type="primary" plain @click="addField">添加字段</el-button>
      <span class="muted">字段标识需唯一；单选/多选必须填写选项</span>
    </div>

    <el-table :data="rows" size="small" border empty-text="暂无字段，请先添加">
      <el-table-column label="排序" width="80">
        <template #default="{ $index }">
          <el-button link size="small" :disabled="$index === 0" @click="moveField($index, -1)">↑</el-button>
          <el-button
            link
            size="small"
            :disabled="$index === rows.length - 1"
            @click="moveField($index, 1)"
          >↓</el-button>
        </template>
      </el-table-column>
      <el-table-column label="字段标识" min-width="130">
        <template #default="{ row, $index }">
          <el-input
            :model-value="row.fieldKey"
            size="small"
            placeholder="如 visits"
            @update:model-value="patch($index, 'fieldKey', $event)"
          />
        </template>
      </el-table-column>
      <el-table-column label="名称" min-width="120">
        <template #default="{ row, $index }">
          <el-input
            :model-value="row.label"
            size="small"
            placeholder="如 到访人数"
            @update:model-value="patch($index, 'label', $event)"
          />
        </template>
      </el-table-column>
      <el-table-column label="类型" width="120">
        <template #default="{ row, $index }">
          <el-select
            :model-value="row.type"
            size="small"
            @change="patch($index, 'type', $event)"
          >
            <el-option v-for="item in FIELD_TYPES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="必填" width="70">
        <template #default="{ row, $index }">
          <el-switch
            :model-value="Boolean(row.required)"
            size="small"
            @change="patch($index, 'required', $event)"
          />
        </template>
      </el-table-column>
      <el-table-column label="单位" width="90">
        <template #default="{ row, $index }">
          <el-input
            :model-value="row.unit || ''"
            size="small"
            placeholder="元/次"
            @update:model-value="patch($index, 'unit', $event)"
          />
        </template>
      </el-table-column>
      <el-table-column label="统计" width="110">
        <template #default="{ row, $index }">
          <el-select
            :model-value="row.statType || 'none'"
            size="small"
            @change="patch($index, 'statType', $event)"
          >
            <el-option v-for="item in STAT_TYPES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="选项（逗号分隔）" min-width="160">
        <template #default="{ row, $index }">
          <el-input
            v-if="row.type === 'select' || row.type === 'multiselect'"
            :model-value="(row.options || []).join(',')"
            size="small"
            placeholder="选项A,选项B"
            @update:model-value="patchOptions($index, $event)"
          />
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column label="所属分组" width="140">
        <template #default="{ row, $index }">
          <el-select
            :model-value="row.parentKey || ''"
            size="small"
            clearable
            placeholder="不分组"
            @change="patch($index, 'parentKey', $event)"
          >
            <el-option v-for="item in groupOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="70" fixed="right">
        <template #default="{ $index }">
          <el-button link type="danger" size="small" @click="removeField($index)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.field-editor {
  width: 100%;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.toolbar .muted {
  font-size: 12px;
}
</style>
