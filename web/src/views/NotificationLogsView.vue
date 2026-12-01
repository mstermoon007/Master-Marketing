<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import { useWorkspaceStore } from '../stores/workspace'
import type { NotificationLogPage, NotificationLogRow } from '../api/types'
import { daysAgo, formatDateTime, today } from '../utils/date'

const ws = useWorkspaceStore()
const rows = ref<NotificationLogRow[]>([])
const total = ref(0)
const page = ref(0)
const pageSize = ref(20)
const loading = ref(false)

const filters = reactive({
  range: [daysAgo(6), today()] as string[],
  notifyType: '',
  status: '',
})

const typeOptions = [
  { value: 'daily_remind', label: '填报提醒' },
  { value: 'due_remind', label: '截止提醒' },
  { value: 'missing_remind', label: '未提交提醒' },
  { value: 'anomaly_alert', label: '异常预警' },
]

const statusOptions = [
  { value: 'sent', label: '已发送' },
  { value: 'skipped', label: '已跳过' },
  { value: 'failed', label: '失败' },
  { value: 'pending', label: '发送中' },
]

async function load() {
  if (!ws.currentWorkspaceId) return
  loading.value = true
  try {
    const data = await callApi<NotificationLogPage>('listNotificationLogs', {
      workspaceId: ws.currentWorkspaceId,
      notifyType: filters.notifyType || undefined,
      status: filters.status || undefined,
      from: filters.range?.[0] || undefined,
      to: filters.range?.[1] || undefined,
      page: page.value,
      pageSize: pageSize.value,
    })
    rows.value = data.items
    total.value = data.total
  } catch (e: any) {
    ElMessage.error(e?.message || '通知记录加载失败')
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

watch(() => ws.currentWorkspaceId, () => {
  page.value = 0
  load()
})

function search() {
  page.value = 0
  load()
}

function onPageChange(value: number) {
  page.value = value - 1
  load()
}

function statusType(status: string): 'success' | 'warning' | 'danger' | 'info' {
  if (status === 'sent') return 'success'
  if (status === 'skipped') return 'warning'
  if (status === 'failed') return 'danger'
  return 'info'
}

function payloadText(payload: unknown): string {
  if (!payload) return ''
  try {
    return typeof payload === 'string' ? payload : JSON.stringify(payload)
  } catch {
    return ''
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="通知记录" description="微信订阅消息投递结果与跳过原因">
      <el-button :loading="loading" @click="search">刷新</el-button>
    </PageHeader>

    <el-card shadow="never">
      <div class="toolbar">
        <el-date-picker
          v-model="filters.range"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
        />
        <el-select v-model="filters.notifyType" placeholder="全部类型" clearable style="width: 160px">
          <el-option v-for="item in typeOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-select v-model="filters.status" placeholder="全部状态" clearable style="width: 140px">
          <el-option v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" size="small" empty-text="暂无通知记录">
        <el-table-column label="时间" min-width="170">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="typeText" label="类型" width="120" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ row.statusText }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="user_id" label="接收人" min-width="170" show-overflow-tooltip />
        <el-table-column prop="period_key" label="周期" min-width="120" />
        <el-table-column label="原因" min-width="200">
          <template #default="{ row }">
            <span class="muted">{{ row.error_message || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="内容" min-width="200">
          <template #default="{ row }">
            <span class="muted">{{ payloadText(row.payload) }}</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="pager">
        <el-pagination
          layout="total, prev, pager, next"
          :total="total"
          :page-size="pageSize"
          :current-page="page + 1"
          @current-change="onPageChange"
        />
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}
</style>
