<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import TemplateFieldsEditor from '../components/TemplateFieldsEditor.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type {
  TemplateFieldDictionary,
  TemplateRow,
  TemplateVersionDiff,
} from '../api/types'
import { today } from '../utils/date'
import {
  FIELD_TYPES,
  STAT_TYPES,
  parseFieldsText,
  serializeFields,
  validateFields,
  type TemplateField,
} from '../utils/templateFields'

const ws = useWorkspaceStore()
const rows = ref<TemplateRow[]>([])
const loading = ref(false)
const saving = ref(false)

const dialog = reactive({
  visible: false,
  id: '',
  templateId: '',
  name: '',
  version: 1,
  description: '',
  entryMode: 'single',
  effectiveFrom: '',
  fieldsText: '[]',
})

const fieldTab = ref<'designer' | 'json'>('designer')
const designerFields = ref<TemplateField[]>([])
const designerErrors = ref<string[]>([])

function syncDesigner() {
  const parsed = parseFieldsText(dialog.fieldsText)
  designerFields.value = parsed.fields
  designerErrors.value = parsed.errors
}

function onDesignerChange(fields: TemplateField[]) {
  designerFields.value = fields
  designerErrors.value = validateFields(fields)
  // 始终回写源码，避免设计器有校验错误时 JSON 仍停留在旧内容
  dialog.fieldsText = serializeFields(fields)
}

function onFieldTabChange(name: string | number) {
  if (name === 'designer') syncDesigner()
}

async function load() {
  if (!ws.currentTeamId) {
    rows.value = []
    return
  }
  loading.value = true
  try {
    rows.value = await callApi<TemplateRow[]>('listTemplates', { teamId: ws.currentTeamId })
  } catch (e: any) {
    ElMessage.error(e?.message || '模板加载失败')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (!ws.spaces.length) {
    try {
      await ws.loadSpaces()
    } catch {
      return
    }
  }
  await load()
})

watch(() => ws.currentTeamId, load)

function openCreate() {
  dialog.id = ''
  dialog.templateId = ''
  dialog.name = ''
  dialog.version = 1
  dialog.description = ''
  dialog.entryMode = 'single'
  dialog.effectiveFrom = today()
  dialog.fieldsText = '[]'
  fieldTab.value = 'designer'
  syncDesigner()
  dialog.visible = true
}

function openEdit(row: TemplateRow) {
  dialog.id = row.id
  dialog.templateId = row.template_id
  dialog.name = row.name
  dialog.version = row.version
  dialog.description = row.description || ''
  dialog.entryMode = row.entry_mode || 'single'
  dialog.effectiveFrom = row.effective_from || ''
  dialog.fieldsText = JSON.stringify(row.fields || [], null, 2)
  fieldTab.value = 'designer'
  syncDesigner()
  dialog.visible = true
}

async function openNewVersion(row: TemplateRow) {
  try {
    const version = await callApi<number>('nextVersion', {
      teamId: ws.currentTeamId,
      templateId: row.template_id,
    })
    dialog.id = ''
    dialog.templateId = row.template_id
    dialog.name = row.name
    dialog.version = version
    dialog.description = row.description || ''
    dialog.entryMode = row.entry_mode || 'single'
    dialog.effectiveFrom = today()
    dialog.fieldsText = JSON.stringify(row.fields || [], null, 2)
    fieldTab.value = 'designer'
    syncDesigner()
    dialog.visible = true
  } catch (e: any) {
    ElMessage.error(e?.message || '获取版本失败')
  }
}

async function saveDraft() {
  let fields: TemplateField[]
  if (fieldTab.value === 'designer') {
    const errors = validateFields(designerFields.value)
    if (errors.length) {
      ElMessage.warning(errors[0])
      return
    }
    fields = designerFields.value
  } else {
    const parsed = parseFieldsText(dialog.fieldsText)
    if (parsed.errors.length) {
      ElMessage.warning(parsed.errors[0])
      return
    }
    fields = parsed.fields
  }
  if (!dialog.templateId.trim() || !dialog.name.trim()) {
    ElMessage.warning('请填写模板标识与名称')
    return
  }
  saving.value = true
  try {
    if (dialog.id) {
      await callApi('updateTemplateRow', {
        id: dialog.id,
        patch: {
          name: dialog.name.trim(),
          description: dialog.description,
          entry_mode: dialog.entryMode,
          effective_from: dialog.effectiveFrom || null,
          fields,
        },
      })
    } else {
      await callApi('createDraft', {
        payload: {
          team_id: ws.currentTeamId,
          template_id: dialog.templateId.trim(),
          version: Number(dialog.version) || 1,
          name: dialog.name.trim(),
          description: dialog.description,
          entry_mode: dialog.entryMode,
          effective_from: dialog.effectiveFrom || null,
          fields,
          scope: { type: 'all' },
        },
      })
    }
    dialog.visible = false
    ElMessage.success('草稿已保存')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function publish(row: TemplateRow) {
  try {
    await ElMessageBox.confirm(`发布「${row.name}」v${row.version}？发布后旧版本会自动归档。`, '发布模板', {
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await callApi('publishTemplate', { id: row.id, today: today() })
    ElMessage.success('已发布')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '发布失败')
  }
}

async function archive(row: TemplateRow) {
  try {
    await ElMessageBox.confirm(`停用「${row.name}」v${row.version}？`, '停用模板', { type: 'warning' })
  } catch {
    return
  }
  try {
    await callApi('updateTemplateRow', { id: row.id, patch: { status: 'archived' } })
    ElMessage.success('已停用')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '停用失败')
  }
}

async function removeDraft(row: TemplateRow) {
  try {
    await ElMessageBox.confirm('删除该草稿？此操作不可恢复。', '删除草稿', { type: 'warning' })
  } catch {
    return
  }
  try {
    await callApi('deleteTemplateRow', { id: row.id })
    ElMessage.success('已删除')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '删除失败')
  }
}

interface TemplateGroup {
  templateId: string
  name: string
  versions: TemplateRow[]
}

const diff = reactive({
  visible: false,
  loading: false,
  templateId: '',
  baseId: '',
  targetId: '',
  result: null as TemplateVersionDiff | null,
})

const dictionary = reactive({
  visible: false,
  loading: false,
  result: null as TemplateFieldDictionary | null,
})

const templateGroups = computed<TemplateGroup[]>(() => {
  const map: Record<string, TemplateGroup> = {}
  rows.value.forEach((row) => {
    if (!map[row.template_id]) {
      map[row.template_id] = { templateId: row.template_id, name: row.name, versions: [] }
    }
    map[row.template_id].versions.push(row)
  })
  return Object.values(map).map((group) => {
    const versions = group.versions.slice().sort((a, b) => Number(b.version) - Number(a.version))
    return { ...group, name: versions[0]?.name || group.name, versions }
  }).sort((a, b) => a.templateId.localeCompare(b.templateId))
})

const diffVersions = computed(
  () => templateGroups.value.find((group) => group.templateId === diff.templateId)?.versions || [],
)

const TYPE_TEXT = Object.fromEntries(FIELD_TYPES.map((item) => [item.value, item.label])) as Record<string, string>
const STAT_TEXT = Object.fromEntries(STAT_TYPES.map((item) => [item.value, item.label])) as Record<string, string>

function typeText(values: string[]): string {
  return (values || []).map((value) => TYPE_TEXT[value] || value).join(' / ') || '—'
}

function statText(values: string[]): string {
  return (values || []).map((value) => STAT_TEXT[value] || value).join(' / ') || '—'
}

function joined(values: string[]): string {
  return (values || []).filter(Boolean).join(' / ') || '—'
}

function onDiffTemplateChange() {
  const versions = diffVersions.value
  diff.targetId = versions[0]?.id || ''
  diff.baseId = versions[1]?.id || versions[0]?.id || ''
  diff.result = null
}

function openDiff() {
  if (!ws.currentTeamId) {
    ElMessage.warning('请先选择团队')
    return
  }
  if (!rows.value.length) {
    ElMessage.warning('暂无模板可对比')
    return
  }
  diff.visible = true
  if (!templateGroups.value.some((group) => group.templateId === diff.templateId)) {
    const group = templateGroups.value.find((item) => item.versions.length >= 2)
      || templateGroups.value[0]
    diff.templateId = group?.templateId || ''
    onDiffTemplateChange()
  }
}

async function runDiff() {
  if (!diff.baseId || !diff.targetId) {
    ElMessage.warning('请选择两个版本')
    return
  }
  if (diff.baseId === diff.targetId) {
    ElMessage.warning('请选择两个不同版本')
    return
  }
  diff.loading = true
  try {
    diff.result = await callApi<TemplateVersionDiff>('diffTemplateVersions', {
      baseId: diff.baseId,
      targetId: diff.targetId,
    })
  } catch (e: any) {
    ElMessage.error(e?.message || '版本对比失败')
  } finally {
    diff.loading = false
  }
}

async function loadDictionary() {
  if (!ws.currentTeamId) return
  dictionary.loading = true
  try {
    dictionary.result = await callApi<TemplateFieldDictionary>('getTemplateFieldDictionary', {
      teamId: ws.currentTeamId,
    })
  } catch (e: any) {
    ElMessage.error(e?.message || '字段字典加载失败')
  } finally {
    dictionary.loading = false
  }
}

async function openDictionary() {
  if (!ws.currentTeamId) {
    ElMessage.warning('请先选择团队')
    return
  }
  dictionary.visible = true
  await loadDictionary()
}
</script>

<template>
  <div class="page">
    <PageHeader title="模板中心" description="草稿编辑、版本发布、版本对比与字段字典">
      <el-button @click="openDiff">版本对比</el-button>
      <el-button @click="openDictionary">字段字典</el-button>
      <el-button type="primary" @click="openCreate">新建模板</el-button>
    </PageHeader>

    <el-card shadow="never">
      <el-table :data="rows" v-loading="loading" size="small" empty-text="暂无模板">
        <el-table-column prop="name" label="名称" min-width="180" />
        <el-table-column prop="template_id" label="模板标识" min-width="150" />
        <el-table-column prop="version" label="版本" width="80" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'published' ? 'success' : row.status === 'draft' ? 'info' : 'warning'">
              {{ row.status === 'published' ? '已发布' : row.status === 'draft' ? '草稿' : '已归档' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="字段数" width="90">
          <template #default="{ row }">{{ (row.fields || []).length }}</template>
        </el-table-column>
        <el-table-column prop="effective_from" label="生效日期" min-width="110" />
        <el-table-column label="操作" min-width="240">
          <template #default="{ row }">
            <template v-if="row.status === 'draft'">
              <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button link type="success" @click="publish(row)">发布</el-button>
              <el-button link type="danger" @click="removeDraft(row)">删除</el-button>
            </template>
            <template v-else-if="row.status === 'published'">
              <el-button link type="primary" @click="openNewVersion(row)">新版本</el-button>
              <el-button link type="warning" @click="archive(row)">停用</el-button>
            </template>
            <template v-else>
              <el-button link type="primary" @click="openNewVersion(row)">基于此版本新建</el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialog.visible" :title="dialog.id ? '编辑草稿' : '新建模板草稿'" width="960px">
      <el-form label-width="96px">
        <el-form-item label="模板标识">
          <el-input v-model="dialog.templateId" :disabled="!!dialog.id" placeholder="如 daily_report" />
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="dialog.name" maxlength="128" />
        </el-form-item>
        <el-form-item label="版本号">
          <el-input-number v-model="dialog.version" :min="1" :disabled="!!dialog.id" />
        </el-form-item>
        <el-form-item label="录入模式">
          <el-select v-model="dialog.entryMode">
            <el-option label="单条" value="single" />
            <el-option label="多条" value="multiple" />
          </el-select>
        </el-form-item>
        <el-form-item label="生效日期">
          <el-date-picker v-model="dialog.effectiveFrom" type="date" value-format="YYYY-MM-DD" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="dialog.description" type="textarea" :rows="2" maxlength="512" />
        </el-form-item>
        <el-form-item label="字段定义">
          <el-tabs v-model="fieldTab" class="field-tabs" @tab-change="onFieldTabChange">
            <el-tab-pane label="字段设计器" name="designer">
              <el-alert
                v-if="designerErrors.length"
                :title="designerErrors.join('；')"
                type="warning"
                :closable="false"
                show-icon
                class="field-errors"
              />
              <TemplateFieldsEditor
                :model-value="designerFields"
                @update:model-value="onDesignerChange"
              />
            </el-tab-pane>
            <el-tab-pane label="JSON 源码" name="json">
              <el-input
                v-model="dialog.fieldsText"
                type="textarea"
                :rows="10"
                placeholder='[{"fieldKey":"amount","label":"金额","type":"decimal","required":true}]'
              />
            </el-tab-pane>
          </el-tabs>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveDraft">保存草稿</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="diff.visible" title="模板版本对比" size="760px">
      <el-form label-width="90px" class="diff-form">
        <el-form-item label="模板">
          <el-select v-model="diff.templateId" @change="onDiffTemplateChange">
            <el-option
              v-for="group in templateGroups"
              :key="group.templateId"
              :label="`${group.name}（${group.templateId}）`"
              :value="group.templateId"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="基线版本">
          <el-select v-model="diff.baseId">
            <el-option
              v-for="row in diffVersions"
              :key="row.id"
              :label="`v${row.version} · ${row.status}`"
              :value="row.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="目标版本">
          <el-select v-model="diff.targetId">
            <el-option
              v-for="row in diffVersions"
              :key="row.id"
              :label="`v${row.version} · ${row.status}`"
              :value="row.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="diff.loading" @click="runDiff">开始对比</el-button>
        </el-form-item>
      </el-form>

      <template v-if="diff.result">
        <div class="diff-summary">
          <el-tag type="success">新增 {{ diff.result.summary.added }}</el-tag>
          <el-tag type="danger">删除 {{ diff.result.summary.removed }}</el-tag>
          <el-tag type="warning">修改 {{ diff.result.summary.modified }}</el-tag>
          <span class="muted">未变 {{ diff.result.summary.unchanged }}</span>
        </div>

        <div class="diff-title">版本信息</div>
        <el-table :data="diff.result.meta" size="small">
          <el-table-column prop="label" label="属性" width="100" />
          <el-table-column prop="baseText" label="基线" />
          <el-table-column prop="targetText" label="目标" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.changed ? 'warning' : 'info'" size="small">
                {{ row.changed ? '已变更' : '未变' }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>

        <div class="diff-grid">
          <div>
            <div class="diff-title">新增字段（{{ diff.result.summary.added }}）</div>
            <el-table :data="diff.result.added" size="small" empty-text="无新增字段">
              <el-table-column prop="fieldKey" label="字段" min-width="110" />
              <el-table-column prop="label" label="名称" min-width="110" />
              <el-table-column prop="typeText" label="类型" width="90" />
            </el-table>
          </div>
          <div>
            <div class="diff-title">删除字段（{{ diff.result.summary.removed }}）</div>
            <el-table :data="diff.result.removed" size="small" empty-text="无删除字段">
              <el-table-column prop="fieldKey" label="字段" min-width="110" />
              <el-table-column prop="label" label="名称" min-width="110" />
              <el-table-column prop="typeText" label="类型" width="90" />
            </el-table>
          </div>
        </div>

        <div class="diff-title">修改字段（{{ diff.result.summary.modified }}）</div>
        <el-table :data="diff.result.modified" size="small" empty-text="无修改字段">
          <el-table-column prop="fieldKey" label="字段" width="130" />
          <el-table-column label="变更内容">
            <template #default="{ row }">
              <div v-for="change in row.changes" :key="change.property" class="diff-change">
                <span class="muted">{{ change.label }}：</span>
                {{ change.baseText }} → {{ change.targetText }}
              </div>
            </template>
          </el-table-column>
        </el-table>
      </template>
      <el-empty v-else description="选择两个版本后开始对比" />
    </el-drawer>

    <el-drawer v-model="dictionary.visible" title="字段字典" size="820px">
      <div v-if="dictionary.result" class="diff-summary">
        <el-tag>模板 {{ dictionary.result.templateCount }}</el-tag>
        <el-tag>字段 {{ dictionary.result.fieldCount }}</el-tag>
        <el-tag :type="dictionary.result.conflictFieldCount ? 'warning' : 'success'">
          冲突字段 {{ dictionary.result.conflictFieldCount }}
        </el-tag>
        <span class="muted">冲突项 {{ dictionary.result.conflictCount }}</span>
      </div>
      <el-table
        v-loading="dictionary.loading"
        :data="dictionary.result?.fields || []"
        size="small"
        empty-text="暂无字段"
      >
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="dict-versions">
              <el-tag
                v-for="item in row.versions"
                :key="`${item.templateId}-${item.version}`"
                size="small"
              >
                {{ item.templateId }} v{{ item.version }} · {{ item.label }}
                <span v-if="item.unit">（{{ item.unit }}）</span>
                · {{ item.statType }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="fieldKey" label="字段标识" min-width="130" />
        <el-table-column label="名称" min-width="120">
          <template #default="{ row }">{{ joined(row.labels) }}</template>
        </el-table-column>
        <el-table-column label="类型" width="110">
          <template #default="{ row }">{{ typeText(row.types) }}</template>
        </el-table-column>
        <el-table-column label="单位" width="100">
          <template #default="{ row }">{{ joined(row.units) }}</template>
        </el-table-column>
        <el-table-column label="统计口径" width="120">
          <template #default="{ row }">{{ statText(row.statTypes) }}</template>
        </el-table-column>
        <el-table-column label="使用" width="120">
          <template #default="{ row }">{{ row.templateCount }} 模板 / {{ row.usageCount }} 版本</template>
        </el-table-column>
        <el-table-column label="冲突" min-width="220">
          <template #default="{ row }">
            <el-tag
              v-for="conflict in row.conflicts"
              :key="conflict.property"
              type="warning"
              size="small"
              class="conflict-tag"
            >{{ conflict.message }}</el-tag>
            <span v-if="!row.conflicts.length" class="muted">无</span>
          </template>
        </el-table-column>
      </el-table>
    </el-drawer>
  </div>
</template>

<style scoped>
.field-tabs {
  width: 100%;
}

.field-errors {
  margin-bottom: 10px;
}

.diff-form {
  max-width: 520px;
}

.diff-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.diff-title {
  margin: 18px 0 8px;
  font-size: 14px;
  font-weight: 600;
}

.diff-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.diff-change {
  line-height: 1.7;
  font-size: 12px;
}

.dict-versions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 12px;
}

.conflict-tag {
  margin: 2px 6px 2px 0;
}
</style>
