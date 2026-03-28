<template>
  <div class="messages-page">
    <!-- 顶部统计 -->
    <el-row :gutter="16" class="stat-row">
      <el-col :span="6">
        <el-card shadow="never" class="stat-card">
          <div class="stat-item">
            <el-icon class="stat-icon total"><ChatDotRound /></el-icon>
            <div>
              <div class="stat-num">{{ stats.total }}</div>
              <div class="stat-label">全部消息</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card warning">
          <div class="stat-item">
            <el-icon class="stat-icon matched"><Warning /></el-icon>
            <div>
              <div class="stat-num">{{ stats.matched }}</div>
              <div class="stat-label">命中关键词</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card danger">
          <div class="stat-item">
            <el-icon class="stat-icon blacklisted"><UserFilled /></el-icon>
            <div>
              <div class="stat-num">{{ stats.blacklisted }}</div>
              <div class="stat-label">黑名单命中</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card success">
          <div class="stat-item">
            <el-icon class="stat-icon reported"><CircleCheck /></el-icon>
            <div>
              <div class="stat-num">{{ stats.reported }}</div>
              <div class="stat-label">已举报</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 主内容 -->
    <el-card>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="title">消息监控</span>
            <el-tag v-if="selectedRows.length > 0" type="warning" class="select-tag">
              已选 {{ selectedRows.length }} 条
            </el-tag>
          </div>
          <div class="header-right">
            <!-- 批量操作 -->
            <template v-if="selectedRows.length > 0">
              <el-button type="danger" @click="openBatchReportDialog" :loading="batchReporting">
                <el-icon><Flag /></el-icon>
                批量举报({{ selectedRows.length }})
              </el-button>
              <el-button type="info" @click="batchIgnore" :loading="batchIgnoring">
                <el-icon><Remove /></el-icon>
                批量忽略
              </el-button>
              <el-divider direction="vertical" />
            </template>

            <!-- 筛选 -->
            <el-select v-model="filterStatus" @change="onFilterChange" placeholder="状态" style="width:120px; margin-right:8px" clearable>
              <el-option label="全部" value="" />
              <el-option label="待处理" value="pending" />
              <el-option label="已命中" value="matched" />
              <el-option label="已举报" value="reported" />
              <el-option label="已忽略" value="ignored" />
            </el-select>
            <el-select v-model="filterSource" @change="onFilterChange" placeholder="来源" style="width:130px; margin-right:8px" clearable>
              <el-option label="全部来源" value="" />
              <el-option label="视频评论" value="video_comment" />
              <el-option label="动态内容" value="dynamic" />
              <el-option label="动态评论" value="dynamic_comment" />
              <el-option label="直播弹幕" value="live_danmaku" />
              <el-option label="视频弹幕" value="video_danmaku" />
            </el-select>
            <!-- 仅显示命中 -->
            <el-checkbox v-model="filterMatchedOnly" @change="onFilterChange" style="margin-right:8px">
              仅命中
            </el-checkbox>
            <el-input
              v-model="searchQuery"
              placeholder="搜索内容/作者/关键词"
              style="width: 200px; margin-right: 8px"
              clearable
              @input="onSearchInput"
              @clear="onFilterChange"
            >
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-button @click="fetchMessages" :loading="loading">
              <el-icon><Refresh /></el-icon>
            </el-button>
            <!-- 重新扫描历史数据 -->
            <el-tooltip content="对历史消息重新运行关键词/黑名单匹配">
              <el-button type="warning" plain @click="rescanMessages" :loading="rescanning">
                重新扫描
              </el-button>
            </el-tooltip>
          </div>
        </div>
      </template>

      <el-table
        ref="tableRef"
        :data="messages"
        v-loading="loading"
        @selection-change="handleSelectionChange"
        @sort-change="handleSortChange"
        row-key="id"
        class="messages-table"
      >
        <el-table-column type="selection" width="50" :selectable="isSelectable" />

        <el-table-column label="类型" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.is_blacklisted" type="danger" size="small">黑名单</el-tag>
            <el-tag v-else-if="row.is_matched" type="warning" size="small">关键词</el-tag>
            <el-tag v-else type="info" size="small">普通</el-tag>
          </template>
        </el-table-column>

        <el-table-column label="状态" width="90" prop="status" sortable="custom">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ statusText(row.status) }}</el-tag>
          </template>
        </el-table-column>

        <el-table-column prop="author_name" label="评论者" width="120" sortable="custom">
          <template #default="{ row }">
            <el-link type="primary" :href="`https://space.bilibili.com/${row.author_uid}`" target="_blank">
              {{ row.author_name || '未知' }}
            </el-link>
          </template>
        </el-table-column>

        <el-table-column prop="content" label="内容" min-width="200">
          <template #default="{ row }">
            <div class="content-cell">
              <span class="content-text" :title="row.content">{{ row.content }}</span>
              <div v-if="row.matched_keywords" class="matched-kw">
                <el-icon><CollectionTag /></el-icon>
                {{ row.matched_keywords }}
              </div>
              <div v-if="row.source_url" class="source-link">
                <el-link :href="row.source_url" target="_blank" type="primary" size="small">
                  <el-icon><Link /></el-icon> 查看原帖
                </el-link>
              </div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="来源" width="155" prop="source" sortable="custom" show-overflow-tooltip>
          <template #default="{ row }">
            <el-link
              v-if="row.source === 'video_comment' && row.source_id"
              type="primary"
              :href="`https://www.bilibili.com/video/av${row.source_id}`"
              target="_blank"
            >
              <el-icon><VideoPlay /></el-icon>
              {{ row.source_title || ('av' + row.source_id) }}
            </el-link>
            <el-link
              v-else-if="(row.source === 'dynamic' || row.source === 'dynamic_comment') && row.source_id"
              type="primary"
              :href="`https://t.bilibili.com/${row.source_id}`"
              target="_blank"
            >
              <el-icon><List /></el-icon>
              {{ row.source === 'dynamic_comment' ? '动态评论' : '动态' }}
            </el-link>
            <el-link
              v-else-if="row.source === 'live_danmaku' && row.source_id"
              type="primary"
              :href="`https://live.bilibili.com/${row.source_id}`"
              target="_blank"
            >
              <el-icon><VideoCamera /></el-icon>
              直播弹幕
            </el-link>
            <el-link
              v-else-if="row.source === 'video_danmaku' && row.source_id"
              type="primary"
              :href="`https://www.bilibili.com/video/av${row.source_id}`"
              target="_blank"
            >
              <el-icon><Film /></el-icon>
              视频弹幕
            </el-link>
            <span v-else class="text-gray">-</span>
          </template>
        </el-table-column>

        <el-table-column prop="posted_at" label="时间" width="155" sortable="custom">
          <template #default="{ row }">
            {{ formatTime(row.posted_at || row.created_at) }}
          </template>
        </el-table-column>

        <el-table-column label="操作" width="230" fixed="right">
          <template #default="{ row }">
            <!-- 跳转评论 -->
            <el-button link type="primary" size="small" @click="openComment(row)">
              <el-icon><Link /></el-icon>查看
            </el-button>

            <!-- 举报（未被忽略时显示） -->
            <template v-if="row.status !== 'ignored'">
              <el-button
                link
                type="danger"
                size="small"
                @click="openReportDialog(row)"
                :loading="row._reporting"
              >
                <el-icon><Flag /></el-icon>举报
              </el-button>
            </template>

            <!-- 忽略/取消忽略 -->
            <el-button
              v-if="row.status !== 'ignored'"
              link
              type="info"
              size="small"
              @click="ignoreMessage(row)"
              :loading="row._ignoring"
            >
              忽略
            </el-button>
            <el-button
              v-else
              link
              type="warning"
              size="small"
              @click="unignoreMessage(row)"
            >
              恢复
            </el-button>

            <!-- 拉黑 -->
            <el-popconfirm
              :title="`确认将 ${row.author_name}（UID:${row.author_uid}）加入黑名单？`"
              confirm-button-type="danger"
              @confirm="blacklistFromMessage(row)"
            >
              <template #reference>
                <el-button link type="danger" size="small">拉黑</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100, 200]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="fetchMessages"
          @size-change="fetchMessages"
        />
      </div>
    </el-card>

    <!-- 批量举报对话框 -->
    <el-dialog v-model="batchReportDialogVisible" title="批量举报" width="480px" destroy-on-close>
      <div style="margin-bottom: 16px;">
        <el-alert
          :title="`已选 ${selectedRows.length} 条内容，请选择举报理由后提交`"
          type="warning"
          :closable="false"
          show-icon
        />
      </div>
      <el-form label-width="90px">
        <el-form-item label="举报理由" required>
          <el-select v-model="batchReason" style="width:100%">
            <el-option v-for="r in reportReasons" :key="r.code" :label="r.text" :value="r.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="补充说明">
          <el-input
            v-model="batchNote"
            type="textarea"
            :rows="2"
            placeholder="可选，补充违规说明"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchReportDialogVisible = false">取消</el-button>
        <el-button type="danger" @click="submitBatchReport" :loading="batchReporting">
          <el-icon><Flag /></el-icon>
          确认举报 ({{ selectedRows.length }})
        </el-button>
      </template>
    </el-dialog>

    <!-- 举报对话框 -->
    <el-dialog v-model="reportDialogVisible" title="举报内容" width="500px" destroy-on-close>
      <div v-if="reportTarget" class="report-dialog-content">
        <div class="report-content-preview">
          <div class="author">
            <el-icon><User /></el-icon>
            {{ reportTarget.author_name }}（UID: {{ reportTarget.author_uid }}）
          </div>
          <div class="content">{{ reportTarget.content }}</div>
        </div>

        <el-form label-width="90px" style="margin-top:20px">
          <el-form-item label="举报理由" required>
            <el-select v-model="reportReason" style="width:100%">
              <el-option
                v-for="r in reportReasons"
                :key="r.code"
                :label="r.text"
                :value="r.code"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="补充说明">
            <el-input v-model="reportNote" type="textarea" :rows="2" placeholder="可选，补充违规说明" />
          </el-form-item>
        </el-form>
      </div>

      <template #footer>
        <el-button @click="reportDialogVisible = false">取消</el-button>
        <el-button type="danger" @click="submitReport" :loading="singleReporting">
          <el-icon><Flag /></el-icon>
          提交举报
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, onUnmounted, computed } from 'vue'
import { ElMessage, ElMessageBox, ElTable } from 'element-plus'
import http from '@/api/http'
import dayjs from 'dayjs'

// -------------------- 类型 --------------------
interface ReportReason {
  code: number
  text: string
  category: string
}

interface MessageRow {
  id: string
  status: string
  source: string
  source_id: string
  source_title: string
  source_url?: string
  author_uid: string
  author_name: string
  content: string
  matched_keywords: string
  is_matched: boolean
  is_blacklisted: boolean
  rpid: string
  posted_at: string
  created_at: string
  _reporting?: boolean
  _ignoring?: boolean
}

// -------------------- 状态 --------------------
const messages = ref<MessageRow[]>([])
const loading = ref(false)
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(50)

const filterStatus = ref('')
const filterSource = ref('')
const filterMatchedOnly = ref(false)
const searchQuery = ref('')
const sortField = ref('')
const sortOrder = ref('')  // 'asc' | 'desc' | ''

const selectedRows = ref<MessageRow[]>([])
const batchReason = ref(10022)
const batchNote = ref('')
const batchReporting = ref(false)
const batchIgnoring = ref(false)
const batchReportDialogVisible = ref(false)
const rescanning = ref(false)

const reportDialogVisible = ref(false)
const reportTarget = ref<MessageRow | null>(null)
const reportReason = ref(10022)
const reportNote = ref('')
const singleReporting = ref(false)

const reportReasons = ref<ReportReason[]>([])

const stats = reactive({
  total: 0,
  matched: 0,
  blacklisted: 0,
  reported: 0,
})

let searchDebounceTimer: ReturnType<typeof setTimeout> | null = null
const tableRef = ref<InstanceType<typeof ElTable> | null>(null)

// -------------------- 工具函数 --------------------
const formatTime = (time: string) => {
  if (!time) return '-'
  return dayjs(time).format('MM-DD HH:mm:ss')
}

const statusText = (status: string) => {
  const map: Record<string, string> = {
    pending: '待处理',
    matched: '命中',
    reported: '已举报',
    ignored: '已忽略',
  }
  return map[status] || status
}

const statusTagType = (status: string) => {
  const map: Record<string, string> = {
    pending: 'info',
    matched: 'warning',
    reported: 'success',
    ignored: '',
  }
  return (map[status] || 'info') as any
}

const isSelectable = (row: MessageRow) => row.status !== 'ignored'

// -------------------- 数据获取 --------------------
const onFilterChange = () => {
  currentPage.value = 1
  fetchMessages()
}

const fetchMessages = async () => {
  loading.value = true
  try {
    const params: Record<string, any> = {
      page: currentPage.value,
      page_size: pageSize.value,
    }
    if (filterStatus.value) params.status = filterStatus.value
    if (filterSource.value) params.source = filterSource.value
    if (filterMatchedOnly.value) params.matched_only = true
    if (searchQuery.value.trim()) params.keyword = searchQuery.value.trim()
    if (sortField.value) {
      params.sort_by = sortField.value
      params.sort_order = sortOrder.value || 'desc'
    }

    const { data } = await http.get('/messages', { params })
    messages.value = (data.items || []).map((m: any) => ({
      ...m,
      _reporting: false,
      _ignoring: false,
    }))
    total.value = data.total || 0

    // 同步统计（使用专用接口，不依赖列表接口的 total）
    await fetchStats()
  } catch (error) {
    ElMessage.error('获取消息失败')
  } finally {
    loading.value = false
  }
}

const fetchStats = async () => {
  try {
    const { data } = await http.get('/messages/stats')
    stats.total = data.total || 0
    stats.matched = data.matched || 0
    stats.blacklisted = data.blacklisted || 0
    stats.reported = data.reported || 0
  } catch (_) {}
}

const fetchReportReasons = async () => {
  try {
    const { data } = await http.get('/messages/reasons')
    reportReasons.value = data.items || []
    // 默认举报理由设为第一个（或"其他"）
    const other = reportReasons.value.find(r => r.category === 'other')
    if (other) {
      reportReason.value = other.code
      batchReason.value = other.code
    }
  } catch (_) {
    // 使用默认理由
    reportReasons.value = [
      { code: 10022, text: '其他', category: 'other' },
      { code: 7, text: '人身攻击', category: 'abuse' },
      { code: 10018, text: '违规推广/广告', category: 'spam' },
      { code: 10017, text: '虚假不实信息', category: 'fake' },
      { code: 2, text: '违法违禁', category: 'illegal' },
    ]
  }
}

// -------------------- 排序 --------------------
const handleSortChange = ({ prop, order }: { prop: string; order: string | null }) => {
  // Element Plus 排序列 prop 映射到后端字段
  const propMap: Record<string, string> = {
    author_name: 'author_name',
    status: 'status',
    source: 'source',
    posted_at: 'posted_at',
  }
  if (prop && propMap[prop]) {
    sortField.value = propMap[prop]
    sortOrder.value = order === 'ascending' ? 'asc' : order === 'descending' ? 'desc' : ''
  } else {
    sortField.value = ''
    sortOrder.value = ''
  }
  currentPage.value = 1
  fetchMessages()
}

// -------------------- 防抖搜索 --------------------
const onSearchInput = () => {
  if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
  searchDebounceTimer = setTimeout(() => {
    currentPage.value = 1
    fetchMessages()
  }, 500)
}

// -------------------- 重新扫描 --------------------
const rescanMessages = async () => {
  rescanning.value = true
  try {
    const { data } = await http.post('/messages/rescan')
    ElMessage.success(data.message || '重新扫描完成')
    fetchMessages()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '扫描失败')
  } finally {
    rescanning.value = false
  }
}

// -------------------- 选择 --------------------
const handleSelectionChange = (rows: MessageRow[]) => {
  selectedRows.value = rows
}

// -------------------- 举报 --------------------
const openReportDialog = (row: MessageRow) => {
  reportTarget.value = row
  reportReason.value = reportReasons.value.find(r => r.category === 'other')?.code ?? 10022
  reportNote.value = ''
  reportDialogVisible.value = true
}

const submitReport = async () => {
  if (!reportTarget.value) return
  singleReporting.value = true
  try {
    await http.post(`/messages/${reportTarget.value.id}/report`, {
      reason: reportReason.value,
      note: reportNote.value,
    })
    ElMessage.success('举报已提交')
    reportDialogVisible.value = false
    fetchMessages()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '举报失败')
  } finally {
    singleReporting.value = false
  }
}

const openBatchReportDialog = () => {
  if (!selectedRows.value.length) return
  batchReason.value = reportReasons.value.find(r => r.category === 'other')?.code ?? 10022
  batchNote.value = ''
  batchReportDialogVisible.value = true
}

const submitBatchReport = async () => {
  batchReporting.value = true
  try {
    const { data } = await http.post('/messages/batch/report', {
      message_ids: selectedRows.value.map(r => r.id),
      reason: batchReason.value,
      note: batchNote.value,
    })
    ElMessage.success(data.message || '批量举报完成')
    batchReportDialogVisible.value = false
    selectedRows.value = []
    tableRef.value?.clearSelection()
    fetchMessages()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '批量举报失败')
  } finally {
    batchReporting.value = false
  }
}

// -------------------- 忽略 --------------------
const ignoreMessage = async (row: MessageRow) => {
  row._ignoring = true
  try {
    await http.post(`/messages/${row.id}/ignore`)
    row.status = 'ignored'
    ElMessage.success('已忽略')
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  } finally {
    row._ignoring = false
  }
}

const unignoreMessage = async (row: MessageRow) => {
  try {
    await http.post(`/messages/${row.id}/unignore`)
    row.status = row.is_matched || row.is_blacklisted ? 'matched' : 'pending'
    ElMessage.success('已恢复')
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

const batchIgnore = async () => {
  if (!selectedRows.value.length) return
  batchIgnoring.value = true
  try {
    const { data } = await http.post('/messages/batch/ignore', {
      message_ids: selectedRows.value.map(r => r.id),
    })
    ElMessage.success(data.message || '批量忽略完成')
    selectedRows.value = []
    tableRef.value?.clearSelection()
    fetchMessages()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '批量忽略失败')
  } finally {
    batchIgnoring.value = false
  }
}

// -------------------- 拉黑 --------------------
const blacklistFromMessage = async (row: MessageRow) => {
  try {
    await http.post(`/blacklist/from-message/${row.id}`)
    ElMessage.success(`已将 ${row.author_name} 加入黑名单`)
    fetchMessages()
  } catch (error: any) {
    if (error.response?.status === 409) {
      ElMessage.warning('该用户已在黑名单中')
    } else {
      ElMessage.error(error.response?.data?.detail || '拉黑失败')
    }
  }
}

// -------------------- 跳转 --------------------
const openComment = (row: MessageRow) => {
  if (row.source === 'video_comment' && row.source_id) {
    const url = row.rpid
      ? `https://www.bilibili.com/video/av${row.source_id}/#reply${row.rpid}`
      : `https://www.bilibili.com/video/av${row.source_id}`
    window.open(url, '_blank')
  } else if (row.source === 'dynamic' && row.source_id) {
    window.open(`https://t.bilibili.com/${row.source_id}`, '_blank')
  } else {
    ElMessage.info('没有可跳转的链接')
  }
}

onMounted(async () => {
  await fetchReportReasons()
  fetchMessages()
})

onUnmounted(() => {
  if (searchDebounceTimer) {
    clearTimeout(searchDebounceTimer)
    searchDebounceTimer = null
  }
})
</script>

<style scoped lang="scss">
.messages-page {
  .stat-row {
    margin-bottom: 16px;
  }

  .stat-card {
    border-left: 4px solid #dcdfe6;
    &.warning { border-left-color: #e6a23c; }
    &.danger  { border-left-color: #f56c6c; }
    &.success { border-left-color: #67c23a; }

    .stat-item {
      display: flex;
      align-items: center;
      gap: 16px;

      .stat-icon {
        font-size: 36px;
        opacity: 0.6;
        &.total      { color: #409eff; }
        &.matched    { color: #e6a23c; }
        &.blacklisted{ color: #f56c6c; }
        &.reported   { color: #67c23a; }
      }

      .stat-num {
        font-size: 28px;
        font-weight: bold;
        line-height: 1;
      }
      .stat-label {
        font-size: 12px;
        color: #909399;
        margin-top: 4px;
      }
    }
  }

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;

    .header-left {
      display: flex;
      align-items: center;
      gap: 12px;
      .title { font-size: 16px; font-weight: 600; }
      .select-tag { cursor: default; }
    }

    .header-right {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
    }
  }

  .messages-table {
    .content-cell {
      .content-text {
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
        font-size: 13px;
      }
      .matched-kw {
        margin-top: 4px;
        font-size: 11px;
        color: #e6a23c;
        display: flex;
        align-items: center;
        gap: 4px;
      }
      .source-link {
        margin-top: 4px;
        font-size: 12px;
      }
    }
    .text-gray { color: #c0c4cc; font-size: 12px; }
  }

  .pagination-wrapper {
    margin-top: 16px;
    display: flex;
    justify-content: flex-end;
  }

  .report-dialog-content {
    .report-content-preview {
      background: #f5f7fa;
      border-radius: 6px;
      padding: 12px 16px;
      border-left: 3px solid #e6a23c;

      .author {
        font-size: 13px;
        color: #606266;
        margin-bottom: 8px;
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .content {
        font-size: 14px;
        color: #303133;
        word-break: break-all;
        max-height: 80px;
        overflow-y: auto;
      }
    }
  }
}
</style>
