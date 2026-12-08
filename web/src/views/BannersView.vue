<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { callApi } from '../api/client'
import PageHeader from '../components/PageHeader.vue'
import type { BannerStats, HomeBanner } from '../api/types'
import { daysAgo, today } from '../utils/date'

interface BannerForm {
  id: string
  slot: number
  title: string
  description: string
  image_url: string
  link_type: string
  link_value: string
  sort: number
  status: string
  is_ad: number
  startLocal: string
  endLocal: string
}

const SLOTS = [1, 2, 3]
const LINK_TYPES = [
  { value: 'none', label: '不跳转' },
  { value: 'page', label: '站内页面' },
  { value: 'web', label: '外部网页' },
  { value: 'contact', label: '联系方式' },
]

function emptyForm(slot: number): BannerForm {
  return {
    id: '',
    slot,
    title: '',
    description: '',
    image_url: '',
    link_type: 'none',
    link_value: '',
    sort: slot * 10,
    status: 'inactive',
    is_ad: 0,
    startLocal: '',
    endLocal: '',
  }
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function toLocalInput(iso: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function toIso(local: string): string | null {
  if (!local) return null
  const date = new Date(local.replace(' ', 'T'))
  if (Number.isNaN(date.getTime())) return null
  return date.toISOString()
}

function fromBanner(banner: HomeBanner): BannerForm {
  return {
    id: banner.id,
    slot: banner.slot,
    title: banner.title || '',
    description: banner.description || '',
    image_url: banner.image_url || '',
    link_type: banner.link_type || 'none',
    link_value: banner.link_value || '',
    sort: Number(banner.sort) || 0,
    status: banner.status || 'inactive',
    is_ad: banner.is_ad ? 1 : 0,
    startLocal: toLocalInput(banner.start_at),
    endLocal: toLocalInput(banner.end_at),
  }
}

const forms = reactive<Record<number, BannerForm>>({
  1: emptyForm(1),
  2: emptyForm(2),
  3: emptyForm(3),
})
const saving = reactive<Record<number, boolean>>({ 1: false, 2: false, 3: false })
const loading = ref(false)

const stats = ref<BannerStats | null>(null)
const statsLoading = ref(false)
const statsRange = ref<[string, string]>([daysAgo(6), today()])

async function load() {
  loading.value = true
  try {
    const data = await callApi<{ banners: HomeBanner[] }>('listHomeBanners')
    const bySlot = new Map<number, HomeBanner>()
    for (const banner of data.banners) bySlot.set(banner.slot, banner)
    for (const slot of SLOTS) {
      const banner = bySlot.get(slot)
      forms[slot] = banner ? fromBanner(banner) : emptyForm(slot)
    }
  } catch (e: any) {
    ElMessage.error(e?.message || 'Banner 配置加载失败')
  } finally {
    loading.value = false
  }
}

async function save(slot: number) {
  const form = forms[slot]
  if (!form.title.trim()) {
    ElMessage.warning('标题不能为空')
    return
  }
  saving[slot] = true
  try {
    const data = await callApi<{ banner: HomeBanner }>('saveHomeBanner', {
      slot,
      title: form.title.trim(),
      description: form.description.trim(),
      image_url: form.image_url.trim(),
      link_type: form.link_type,
      link_value: form.link_type === 'none' ? '' : form.link_value.trim(),
      sort: form.sort,
      status: form.status,
      is_ad: form.is_ad,
      start_at: toIso(form.startLocal),
      end_at: toIso(form.endLocal),
    })
    forms[slot] = fromBanner(data.banner)
    ElMessage.success(`位置 ${slot} 已保存`)
    loadStats()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving[slot] = false
  }
}

async function loadStats() {
  if (!statsRange.value?.length) return
  statsLoading.value = true
  try {
    stats.value = await callApi<BannerStats>('getBannerStats', {
      from: statsRange.value[0],
      to: statsRange.value[1],
    })
  } catch (e: any) {
    ElMessage.error(e?.message || '统计加载失败')
  } finally {
    statsLoading.value = false
  }
}

function bannerLabel(bannerId: string): string {
  for (const slot of SLOTS) {
    if (forms[slot].id && forms[slot].id === bannerId) {
      return `位置 ${slot} · ${forms[slot].title || '未命名'}`
    }
  }
  return bannerId.slice(0, 8)
}

function ctrText(ctr: number | null | undefined): string {
  if (ctr == null) return '—'
  return `${(ctr * 100).toFixed(2)}%`
}

onMounted(async () => {
  await load()
  await loadStats()
})
</script>

<template>
  <div class="page">
    <PageHeader title="首页 Banner" description="固定 3 个图片位，支持上下线、排序与定时展示">
      <el-button :loading="loading" @click="load">刷新配置</el-button>
    </PageHeader>

    <div class="banner-grid" v-loading="loading">
      <el-card v-for="slot in SLOTS" :key="slot" shadow="never" class="banner-card">
        <template #header>
          <div class="card-head">
            <span class="card-title">位置 {{ slot }}</span>
            <el-tag :type="forms[slot].status === 'active' ? 'success' : 'info'" size="small">
              {{ forms[slot].status === 'active' ? '展示中' : '已下线' }}
            </el-tag>
          </div>
        </template>

        <div class="preview" :class="'tone-' + slot">
          <img v-if="forms[slot].image_url" class="preview-image" :src="forms[slot].image_url" alt="" />
          <div class="preview-copy">
            <div class="preview-title">{{ forms[slot].title || '横幅标题' }}</div>
            <div class="preview-desc">{{ forms[slot].description || '横幅描述' }}</div>
          </div>
          <span v-if="forms[slot].is_ad" class="preview-ad">广告</span>
        </div>

        <el-form label-position="top" size="small" class="form">
          <el-form-item label="标题" required>
            <el-input v-model="forms[slot].title" maxlength="64" show-word-limit />
          </el-form-item>
          <el-form-item label="描述">
            <el-input v-model="forms[slot].description" type="textarea" :rows="2" maxlength="255" />
          </el-form-item>
          <el-form-item label="图片地址（HTTPS，可空）">
            <el-input v-model="forms[slot].image_url" placeholder="https://..." />
          </el-form-item>
          <el-form-item label="跳转类型">
            <el-select v-model="forms[slot].link_type" class="full">
              <el-option v-for="item in LINK_TYPES" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="跳转值">
            <el-input
              v-model="forms[slot].link_value"
              :disabled="forms[slot].link_type === 'none'"
              :placeholder="forms[slot].link_type === 'page' ? '/pages/report/report' : '跳转地址或联系方式'"
            />
          </el-form-item>
          <div class="inline">
            <el-form-item label="排序">
              <el-input-number v-model="forms[slot].sort" :min="-9999" :max="9999" controls-position="right" />
            </el-form-item>
            <el-form-item label="状态">
              <el-switch
                v-model="forms[slot].status"
                active-value="active"
                inactive-value="inactive"
                active-text="上线"
                inactive-text="下线"
              />
            </el-form-item>
            <el-form-item label="广告">
              <el-switch v-model="forms[slot].is_ad" :active-value="1" :inactive-value="0" />
            </el-form-item>
          </div>
          <div class="inline">
            <el-form-item label="开始时间">
              <el-date-picker
                v-model="forms[slot].startLocal"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                placeholder="立即生效"
              />
            </el-form-item>
            <el-form-item label="结束时间">
              <el-date-picker
                v-model="forms[slot].endLocal"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                placeholder="长期有效"
              />
            </el-form-item>
          </div>
          <el-button type="primary" :loading="saving[slot]" @click="save(slot)">保存位置 {{ slot }}</el-button>
        </el-form>
      </el-card>
    </div>

    <el-card shadow="never" class="stats-card">
      <template #header>
        <div class="card-head">
          <span class="card-title">曝光与点击</span>
          <div class="stats-tools">
            <el-date-picker
              v-model="statsRange"
              type="daterange"
              value-format="YYYY-MM-DD"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
            />
            <el-button :loading="statsLoading" @click="loadStats">查询</el-button>
          </div>
        </div>
      </template>

      <div class="metric-row">
        <div class="metric">
          <div class="metric-num">{{ stats?.totals.impressions ?? 0 }}</div>
          <div class="metric-label muted">曝光</div>
        </div>
        <div class="metric">
          <div class="metric-num">{{ stats?.totals.clicks ?? 0 }}</div>
          <div class="metric-label muted">点击</div>
        </div>
        <div class="metric">
          <div class="metric-num">{{ ctrText(stats?.totals.ctr) }}</div>
          <div class="metric-label muted">点击率</div>
        </div>
      </div>

      <el-table :data="stats?.items || []" v-loading="statsLoading" size="small" empty-text="所选区间暂无数据">
        <el-table-column prop="date" label="日期" width="120" />
        <el-table-column label="Banner" min-width="200">
          <template #default="{ row }">{{ bannerLabel(row.bannerId) }}</template>
        </el-table-column>
        <el-table-column prop="impressions" label="曝光" width="100" />
        <el-table-column prop="clicks" label="点击" width="100" />
        <el-table-column label="点击率" width="110">
          <template #default="{ row }">{{ ctrText(row.ctr) }}</template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.banner-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.card-title {
  font-weight: 600;
}

.preview {
  position: relative;
  height: 118px;
  border-radius: 14px;
  padding: 18px;
  overflow: hidden;
  display: flex;
  align-items: center;
  color: #fff;
  margin-bottom: 16px;
  background: linear-gradient(135deg, #006f70, #0a9c9e);
}

.preview.tone-2 {
  background: linear-gradient(135deg, #1f4f8f, #2f7bd6);
}

.preview.tone-3 {
  background: linear-gradient(135deg, #7a3d8f, #b45bd4);
}

.preview-image {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.preview-copy {
  position: relative;
  z-index: 1;
  max-width: 72%;
}

.preview-title {
  font-size: 16px;
  font-weight: 600;
}

.preview-desc {
  margin-top: 6px;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.82);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.preview-ad {
  position: absolute;
  top: 10px;
  right: 10px;
  z-index: 1;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 6px;
  background: rgba(0, 0, 0, 0.32);
}

.full {
  width: 100%;
}

.inline {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.form :deep(.el-form-item) {
  margin-bottom: 12px;
}

.stats-tools {
  display: flex;
  align-items: center;
  gap: 10px;
}

.metric-row {
  display: flex;
  gap: 28px;
  margin-bottom: 16px;
}

.metric-num {
  font-size: 24px;
  font-weight: 600;
}

.metric-label {
  margin-top: 4px;
  font-size: 12px;
}
</style>
