export interface WorkspaceBrief {
  id: string
  workspace_code: string
  name: string
}

export interface TeamSummary {
  team_id: string
  name: string
  workspace_id: string
  department_id: string | null
  role?: string
}

export interface SpaceSummary {
  workspace: WorkspaceBrief & { owner_uid?: string; config?: Record<string, unknown> }
  role: string
  teams: TeamSummary[]
}

export interface DepartmentNode {
  id: string
  workspace_id: string
  parent_id: string | null
  name: string
  depth: number
  leader_uid?: string | null
  status: string
  children?: DepartmentNode[]
}

export interface WorkspaceMember {
  id: string
  workspace_id: string
  user_id: string
  name: string
  role: string
  status: string
  joined_at: string
}

export interface TeamMemberRow {
  id: string
  team_id: string
  user_id: string
  name: string
  role: string
  status: string
  department_id?: string | null
  joined_at: string
  left_at?: string | null
}

export interface FieldDef {
  fieldKey: string
  label?: string
  type?: string
  unit?: string
  required?: boolean
  options?: string[]
  statType?: string
  analysisCategory?: string
  placeholderText?: string
  parentKey?: string
  validation?: { min?: number; max?: number }
}

export interface TemplateRow {
  id: string
  team_id: string
  template_id: string
  version: number
  name: string
  description?: string
  entry_mode?: string
  status: string
  fields?: FieldDef[]
  scope?: Record<string, unknown>
  effective_from?: string
  created_at?: string
  published_at?: string
}

export interface TemplateVersionBrief {
  id: string
  templateId: string
  version: number
  name: string
  status: string
  statusText: string
  effectiveFrom: string
  entryMode: string
  fieldCount: number
}

export interface TemplateMetaChange {
  property: string
  label: string
  base: unknown
  target: unknown
  baseText: string
  targetText: string
  changed: boolean
}

export interface TemplateFieldChange {
  property: string
  label: string
  base: unknown
  target: unknown
  baseText: string
  targetText: string
}

export interface TemplateFieldBrief {
  fieldKey: string
  label: string
  type: string
  typeText: string
  required: boolean
  unit: string
  statType: string
  statTypeText: string
}

export interface TemplateModifiedField {
  fieldKey: string
  label: string
  changes: TemplateFieldChange[]
}

export interface TemplateVersionDiff {
  teamId: string
  templateId: string
  base: TemplateVersionBrief
  target: TemplateVersionBrief
  meta: TemplateMetaChange[]
  added: TemplateFieldBrief[]
  removed: TemplateFieldBrief[]
  modified: TemplateModifiedField[]
  unchangedCount: number
  summary: {
    added: number
    removed: number
    modified: number
    unchanged: number
  }
}

export interface FieldDictionaryConflict {
  property: string
  label: string
  values: string[]
  message: string
}

export interface FieldDictionaryVersion {
  templateId: string
  version: number
  status: string
  name: string
  label: string
  type: string
  unit: string
  statType: string
  required: boolean
}

export interface FieldDictionaryEntry {
  fieldKey: string
  labels: string[]
  types: string[]
  units: string[]
  statTypes: string[]
  analysisCategories: string[]
  usageCount: number
  templateCount: number
  conflicts: FieldDictionaryConflict[]
  versions: FieldDictionaryVersion[]
}

export interface TemplateFieldDictionary {
  teamId: string
  templateCount: number
  fieldCount: number
  conflictFieldCount: number
  conflictCount: number
  fields: FieldDictionaryEntry[]
}

export interface ReportTaskRow {
  id: string
  team_id: string
  title: string
  template_id: string
  template_version: number
  start_date: string
  end_date?: string | null
  due_time?: string | null
  status: string
  statusText?: string
  scopeText?: string
  dateText?: string
  dueText?: string
  templateName?: string
}

export interface EntryRow {
  id: string
  team_id: string
  user_id: string
  entry_date: string
  template_id?: string
  template_version?: number
  form_data?: Array<{ rowId?: string; values: Record<string, unknown> }>
  status: string
}

export interface DailyPoint {
  date: string
  expectedCount: number
  submittedCount: number
  rate: number | null
  rateText: string
}

export interface OverviewTeam {
  team_id: string
  name: string
  department_id: string | null
  expectedCount: number
  submittedCount: number
  rate: number | null
  rateText: string
}

export interface WorkspaceOverview {
  workspace: WorkspaceBrief
  role: string
  today: string
  todayExpected: number
  todaySubmitted: number
  todayRate: number | null
  todayRateText: string
  missingCount: number
  activeTaskCount: number
  anomalyCount: number
  trend: DailyPoint[]
  teams: OverviewTeam[]
}

export interface RuntimeMonitor {
  workspaceId: string
  windowDays: number
  since: string
  analysis: {
    total: number
    success: number
    failed: number
    running: number
    successRate: number | null
    avgDurationMs: number | null
  }
  notifications: {
    total: number
    sent: number
    skipped: number
    failed: number
    pending: number
    byType: Array<{
      type: string
      typeText: string
      sent: number
      skipped: number
      failed: number
      pending: number
    }>
  }
  scheduler: {
    enabled: boolean
    running: boolean
    source: 'process' | 'heartbeat' | 'none'
    stale: boolean
    lastHeartbeatAt: string | null
    timezone: string
    dailyRemindTime: string
    missingRemindTime: string
    remindBeforeMinutes: number
    jobs: Array<{ id: string; name: string; nextRun: string | null }>
  }
}

export interface AuditRow {
  id: string
  team_id: string | null
  workspace_id: string | null
  actor: string
  action: string
  target_type: string | null
  target_id: string | null
  detail?: unknown
  created_at: string
}

export interface AuditPage {
  items: AuditRow[]
  total: number
  page: number
  pageSize: number
}

export interface HomeBanner {
  id: string
  slot: number
  title: string
  description: string | null
  image_url: string | null
  link_type: string
  link_value: string | null
  sort: number
  status: string
  is_ad: number
  start_at: string | null
  end_at: string | null
  created_at?: string | null
  updated_at?: string | null
}

export interface BannerStatItem {
  bannerId: string
  date: string
  impressions: number
  clicks: number
  ctr: number | null
}

export interface BannerStatTotal {
  bannerId?: string
  impressions: number
  clicks: number
  ctr: number | null
}

export interface BannerStats {
  from: string
  to: string
  items: BannerStatItem[]
  totals: BannerStatTotal
  byBanner: BannerStatTotal[]
}

export interface PlanSummary {
  code: string
  name: string
  seatLimit: number | null
  features: string[]
  priceMonth: number
  priceMonthFen: number
  productConfigured: boolean
  sort: number
}

export interface WorkspaceSubscriptionView {
  status: string
  source: string
  seatLimit: number | null
  startedAt: string
  expiresAt: string | null
  trialEndsAt: string | null
  note: string | null
  updatedAt: string
}

export interface WorkspaceBilling {
  workspaceId: string
  plan: {
    code: string
    name: string
    seatLimit: number | null
    features: string[]
    priceMonth: number
    status: string
  } | null
  subscription: WorkspaceSubscriptionView | null
  status: string
  seatLimit: number | null
  seatsUsed: number
  seatRemaining: number | null
  features: string[]
  expired: boolean
  expiresInDays: number | null
  expiringSoon: boolean
}

export interface BillingPayment {
  mode: 'short_series_goods'
  env: 0
  months: number[]
  enabled: boolean
}

export interface BillingResponse {
  billing: WorkspaceBilling
  plans: PlanSummary[]
  platformAdmin: boolean
  payment: BillingPayment
}

export interface BillingPlanRow extends PlanSummary {
  status: string
  usageCount: number
}

export interface BillingPlansResponse {
  plans: BillingPlanRow[]
  features: string[]
}

export interface WorkspaceSubscriptionRow {
  workspaceId: string
  workspaceCode: string
  workspaceName: string
  planCode: string
  planName: string
  status: string
  source: string | null
  seatLimit: number | null
  seatsUsed: number
  startedAt: string | null
  expiresAt: string | null
  expiresInDays: number | null
  expiringSoon: boolean
}

export interface WorkspaceSubscriptionPage {
  items: WorkspaceSubscriptionRow[]
  total: number
  page: number
  pageSize: number
}

export interface BillingOrderRow {
  id: string
  orderNo: string
  workspaceId: string
  workspaceCode: string | null
  workspaceName: string | null
  planCode: string
  planName: string
  productId: string
  months: number
  unitPriceFen: number
  totalAmountFen: number
  paidAmountFen: number | null
  refundAmountFen: number | null
  status: 'pending' | 'delivered' | 'refunded' | 'closed'
  providerStatus: number | null
  orderType: number | null
  wxOrderId: string | null
  refundException: string | null
  syncError: string | null
  paidAt: string | null
  deliveredAt: string | null
  refundedAt: string | null
  closedAt: string | null
  lastQueryAt: string | null
  nextQueryAt: string | null
  providerNotifiedAt: string | null
  refundProcessingAt: string | null
  createdBy: string
  createdAt: string
  updatedAt: string
}

export interface BillingOrderPage {
  items: BillingOrderRow[]
  total: number
  page: number
  pageSize: number
}

export interface NotificationLogRow {
  id: string
  workspace_id: string
  team_id: string | null
  user_id: string
  notify_type: string
  typeText: string
  status: string
  statusText: string
  period_key: string
  template_id?: string | null
  error_message?: string | null
  payload?: unknown
  created_at: string
  sent_at?: string | null
}

export interface NotificationLogPage {
  items: NotificationLogRow[]
  total: number
  page: number
  pageSize: number
}

export interface AnalysisTaskRow {
  id: string
  teamId: string
  analysisType: string
  from: string
  to: string
  status: string
  statusText: string
  metricVersion?: number
  ruleVersion?: number
  retryCount?: number
  errorMessage?: string
  createdAt?: string
  finishedAt?: string
}

export interface AnalysisFinding {
  id: string
  ruleCode: string
  level: string
  levelText: string
  findingCode: string
  title: string
  detail?: unknown
  dataRefs?: unknown
}

export interface AnalysisTaskView {
  task: AnalysisTaskRow
  result: {
    id: string | null
    dataSnapshotTime: string | null
    metricVersion?: number
    ruleVersion?: number
    executionId?: string | null
    summary?: Record<string, unknown> | null
    reportText?: string
    createdAt?: string | null
  }
  findings: AnalysisFinding[]
  reused: boolean
}

export interface AnalysisOverview {
  latest: AnalysisTaskView | null
  tasks: AnalysisTaskRow[]
  taskCount: number
  findingCount: number
  metrics: Array<Record<string, unknown>>
  rules: Array<Record<string, unknown>>
}

export interface ComparisonTeam {
  teamId: string
  teamName: string
  departmentId: string | null
  taskId?: string | null
  status: string
  expectedCount: number | null
  submittedCount: number | null
  submitRate: number | null
  submitRateText: string
  findings: { critical: number; warning: number; info: number }
  errorMessage?: string
}

export interface ComparisonSummary {
  period: { from: string; to: string }
  totals: {
    teamCount: number
    succeededCount: number
    failedCount: number
    expectedCount: number
    submittedCount: number
    submitRate: number | null
    submitRateText: string
  }
  teams: ComparisonTeam[]
  metricVersion: number
  ruleVersion: number
}

export interface AnalysisComparison {
  id: string
  workspaceId: string
  departmentId: string | null
  teamIds: string[]
  from: string
  to: string
  metricVersion: number
  ruleVersion: number
  status: string
  statusText: string
  summary: ComparisonSummary | null
  dataSnapshotTime: string | null
  executionId: string | null
  errorMessage: string
  createdAt: string
  finishedAt: string | null
  reused: boolean
}
