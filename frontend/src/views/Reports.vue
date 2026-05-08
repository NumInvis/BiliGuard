<template>
  <div class="reports-page">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>举报记录</span>
          <div class="header-stats">
            <el-tag type="success">成功: {{ stats.success }}</el-tag>
            <el-tag type="danger">失败: {{ stats.failed }}</el-tag>
            <el-tag>总计: {{ stats.total }}</el-tag>
          </div>
        </div>
      </template>

      <el-table :data="reports" v-loading="loading">
        <el-table-column prop="target_type" label="类型" width="80">
          <template #default="{ row }">
            <el-tag :type="row.target_type === 'comment' ? 'primary' : 'warning'">
              {{ row.target_type === 'comment' ? '评论' : '视频' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="author_name" label="被举报者" width="120" />
        <el-table-column prop="content" label="内容">
          <template #default="{ row }">
            <div class="content-preview">{{ row.content }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="reason_text" label="举报理由" width="120" />
        <el-table-column prop="success" label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.success ? 'success' : 'danger'">
              {{ row.success ? '成功' : '失败' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="180">
          <template #default="{ row }">
            {{ formatTime(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button link type="danger" @click="deleteReport(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          @change="fetchReports"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '@/api/http'
import dayjs from 'dayjs'

interface Report {
  id: string
  target_type: string
  target_id: string
  content: string | null
  author_uid: string
  author_name: string
  reason: number
  reason_text: string
  account_uid: string
  success: boolean
  response_code: number | null
  response_message: string | null
  created_at: string
}

const reports = ref<Report[]>([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const stats = ref({ total: 0, success: 0, failed: 0, today: 0, success_rate: 0 })

const fetchReports = async () => {
  loading.value = true
  try {
    const { data } = await http.get('/reports', {
      params: { page: page.value, page_size: pageSize.value }
    })
    reports.value = data.items || []
    total.value = data.total || 0
  } catch (error: any) {
    console.error('获取举报记录失败:', error)
    ElMessage.error(error.response?.data?.detail || '获取举报记录失败')
  } finally {
    loading.value = false
  }
}

const fetchStats = async () => {
  try {
    const { data } = await http.get('/reports/stats')
    stats.value = data
  } catch (error: any) {
    console.error('获取统计失败:', error)
  }
}

const deleteReport = async (row: Report) => {
  if (!row.id) {
    ElMessage.error('数据异常：记录ID缺失')
    return
  }
  try {
    await ElMessageBox.confirm('确定要删除该举报记录吗？', '提示', {
      type: 'warning'
    })
    await http.delete(`/reports/${row.id}`)
    ElMessage.success('删除成功')
    // 并行刷新避免中间状态不一致
    await Promise.all([fetchReports(), fetchStats()])
  } catch (error: any) {
    if (error !== 'cancel') {
      console.error('删除举报记录失败:', error)
      ElMessage.error(error.response?.data?.detail || '删除失败')
    }
  }
}

const formatTime = (time: string) => {
  return dayjs(time).format('YYYY-MM-DD HH:mm:ss')
}

onMounted(() => {
  fetchReports()
  fetchStats()
})
</script>

<style scoped lang="scss">
.reports-page {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;

    .header-stats {
      display: flex;
      gap: 10px;
    }
  }

  .content-preview {
    max-width: 300px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .pagination {
    margin-top: 20px;
    display: flex;
    justify-content: flex-end;
  }
}
</style>
