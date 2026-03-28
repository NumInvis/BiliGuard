<template>
  <div class="keywords-page">
    <!-- 顶部统计 -->
    <el-row :gutter="12" class="stat-row">
      <el-col :span="6">
        <el-card shadow="never" class="stat-card">
          <div class="stat-inner">
            <div class="stat-num">{{ stats.total }}</div>
            <div class="stat-label">全部关键词</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card active">
          <div class="stat-inner">
            <div class="stat-num">{{ stats.active }}</div>
            <div class="stat-label">已启用</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card hit">
          <div class="stat-inner">
            <div class="stat-num">{{ stats.totalHits }}</div>
            <div class="stat-label">累计命中</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card regex">
          <div class="stat-inner">
            <div class="stat-num">{{ stats.regex }}</div>
            <div class="stat-label">正则表达式</div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card>
      <template #header>
        <div class="card-header">
          <span class="title">关键词管理</span>
          <div class="header-right">
            <!-- 分类筛选 -->
            <el-select v-model="filterCategory" placeholder="全部分类" clearable style="width:130px; margin-right:8px" @change="fetchKeywords">
              <el-option label="全部分类" value="" />
              <el-option v-for="c in categories" :key="c.value" :label="c.label" :value="c.value" />
            </el-select>
            <!-- 启用/禁用筛选 -->
            <el-select v-model="filterActive" placeholder="全部状态" clearable style="width:110px; margin-right:8px" @change="fetchKeywords">
              <el-option label="全部" value="" />
              <el-option label="已启用" value="true" />
              <el-option label="已禁用" value="false" />
            </el-select>
            <el-button type="primary" @click="openAddDialog()">
              <el-icon><Plus /></el-icon>
              添加关键词
            </el-button>
          </div>
        </div>
      </template>

      <el-table :data="filteredKeywords" v-loading="loading" row-key="id">
        <el-table-column label="关键词" min-width="150">
          <template #default="{ row }">
            <div class="kw-cell">
              <code class="kw-text">{{ row.text }}</code>
              <el-tag v-if="row.is_regex" type="warning" size="small" style="margin-left:6px">正则</el-tag>
              <el-tag v-if="row.is_case_sensitive" type="info" size="small" style="margin-left:4px">区分大小写</el-tag>
            </div>
            <div v-if="row.description" class="kw-desc">{{ row.description }}</div>
          </template>
        </el-table-column>

        <el-table-column label="分类" width="110">
          <template #default="{ row }">
            <el-tag :type="categoryTagType(row.category)" size="small">
              {{ categoryLabel(row.category) }}
            </el-tag>
          </template>
        </el-table-column>

        <el-table-column label="优先级" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.priority >= 8" type="danger" size="small">P{{ row.priority }}</el-tag>
            <el-tag v-else-if="row.priority >= 5" type="warning" size="small">P{{ row.priority }}</el-tag>
            <span v-else class="text-gray">P{{ row.priority }}</span>
          </template>
        </el-table-column>

        <el-table-column label="命中次数" width="100" align="right" sortable :sort-method="(a,b) => b.hit_count - a.hit_count">
          <template #default="{ row }">
            <span :class="{'hit-count': row.hit_count > 0}">{{ row.hit_count }}</span>
          </template>
        </el-table-column>

        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-switch
              v-model="row.is_active"
              @change="toggleKeyword(row)"
              :loading="row._toggling"
            />
          </template>
        </el-table-column>

        <el-table-column prop="created_at" label="创建时间" width="120">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>

        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEditDialog(row)">编辑</el-button>
            <el-popconfirm
              :title="`确认删除关键词「${row.text}」？`"
              @confirm="deleteKeyword(row)"
            >
              <template #reference>
                <el-button link type="danger">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 添加/编辑对话框 -->
    <el-dialog
      v-model="dialogVisible"
      :title="editTarget ? '编辑关键词' : '添加关键词'"
      width="520px"
      destroy-on-close
    >
      <el-form :model="form" label-width="120px" ref="formRef">
        <el-form-item label="关键词" required>
          <el-input
            v-model="form.text"
            placeholder="请输入关键词"
            :disabled="!!editTarget"
          />
        </el-form-item>

        <el-form-item label="分类">
          <el-select v-model="form.category" style="width:100%">
            <el-option v-for="c in categories" :key="c.value" :label="c.label" :value="c.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="匹配模式">
          <el-checkbox v-model="form.is_regex">正则表达式</el-checkbox>
          <el-checkbox v-model="form.is_case_sensitive" style="margin-left:20px">区分大小写</el-checkbox>
        </el-form-item>

        <el-form-item label="优先级">
          <el-slider v-model="form.priority" :min="1" :max="10" :step="1" show-stops style="width:280px" />
          <span class="priority-hint">{{ form.priority }} — {{ priorityLabel(form.priority) }}</span>
        </el-form-item>

        <el-form-item label="描述">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            placeholder="可选，描述这个关键词的用途"
          />
        </el-form-item>
      </el-form>

      <!-- 正则测试 -->
      <div v-if="form.is_regex" class="regex-test">
        <div class="regex-test-title">正则测试</div>
        <el-input v-model="regexTestInput" placeholder="输入测试文本" @input="testRegex" />
        <div v-if="regexTestResult !== null" class="regex-result" :class="regexTestResult ? 'match' : 'no-match'">
          {{ regexTestResult ? '✓ 匹配' : '✗ 不匹配' }}
        </div>
      </div>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitKeyword" :loading="submitting">
          {{ editTarget ? '保存' : '添加' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import http from '@/api/http'
import dayjs from 'dayjs'

interface Keyword {
  id: string
  text: string
  category: string
  is_regex: boolean
  is_case_sensitive: boolean
  is_active: boolean
  hit_count: number
  priority: number
  description: string
  created_at: string
  _toggling?: boolean
}

// -------- 分类配置 --------
const categories = [
  { value: 'political', label: '政治敏感', type: 'danger' },
  { value: 'pornography', label: '色情低俗', type: 'danger' },
  { value: 'violence', label: '暴力血腥', type: 'warning' },
  { value: 'gambling', label: '赌博诈骗', type: 'warning' },
  { value: 'abuse', label: '人身攻击', type: 'warning' },
  { value: 'spam', label: '垃圾广告', type: 'info' },
  { value: 'other', label: '其他', type: 'info' },
]

const categoryLabel = (val: string) => categories.find(c => c.value === val)?.label || val
const categoryTagType = (val: string) => (categories.find(c => c.value === val)?.type || 'info') as any

const priorityLabel = (p: number) => {
  if (p >= 9) return '最高优先级'
  if (p >= 7) return '高优先级'
  if (p >= 5) return '中优先级'
  if (p >= 3) return '低优先级'
  return '最低优先级'
}

// -------- 状态 --------
const keywords = ref<Keyword[]>([])
const loading = ref(false)
const filterCategory = ref('')
const filterActive = ref('')

const dialogVisible = ref(false)
const editTarget = ref<Keyword | null>(null)
const submitting = ref(false)
const formRef = ref()
const regexTestInput = ref('')
const regexTestResult = ref<boolean | null>(null)

const form = reactive({
  text: '',
  category: 'other',
  is_regex: false,
  is_case_sensitive: false,
  priority: 5,
  description: '',
})

// -------- 计算属性 --------
const filteredKeywords = computed(() => {
  return keywords.value.filter(kw => {
    if (filterCategory.value && kw.category !== filterCategory.value) return false
    if (filterActive.value === 'true' && !kw.is_active) return false
    if (filterActive.value === 'false' && kw.is_active) return false
    return true
  })
})

const stats = computed(() => ({
  total: keywords.value.length,
  active: keywords.value.filter(k => k.is_active).length,
  totalHits: keywords.value.reduce((s, k) => s + (k.hit_count || 0), 0),
  regex: keywords.value.filter(k => k.is_regex).length,
}))

// -------- 数据获取 --------
const fetchKeywords = async () => {
  loading.value = true
  try {
    const { data } = await http.get('/keywords')
    keywords.value = (data.items || []).map((k: any) => ({ ...k, _toggling: false }))
  } catch {
    ElMessage.error('获取关键词失败')
  } finally {
    loading.value = false
  }
}

// -------- 对话框 --------
const openAddDialog = () => {
  editTarget.value = null
  Object.assign(form, {
    text: '',
    category: 'other',
    is_regex: false,
    is_case_sensitive: false,
    priority: 5,
    description: '',
  })
  regexTestInput.value = ''
  regexTestResult.value = null
  dialogVisible.value = true
}

const openEditDialog = (row: Keyword) => {
  editTarget.value = row
  Object.assign(form, {
    text: row.text,
    category: row.category || 'other',
    is_regex: row.is_regex || false,
    is_case_sensitive: row.is_case_sensitive || false,
    priority: row.priority || 5,
    description: row.description || '',
  })
  regexTestInput.value = ''
  regexTestResult.value = null
  dialogVisible.value = true
}

const submitKeyword = async () => {
  if (!form.text.trim() && !editTarget.value) {
    ElMessage.warning('请输入关键词')
    return
  }
  submitting.value = true
  try {
    if (editTarget.value) {
      await http.put(`/keywords/${editTarget.value.id}`, {
        category: form.category,
        is_regex: form.is_regex,
        is_case_sensitive: form.is_case_sensitive,
        priority: form.priority,
        description: form.description,
      })
      ElMessage.success('更新成功')
    } else {
      await http.post('/keywords', {
        text: form.text.trim(),
        category: form.category,
        is_regex: form.is_regex,
        is_case_sensitive: form.is_case_sensitive,
        priority: form.priority,
        description: form.description,
      })
      ElMessage.success('添加成功')
    }
    dialogVisible.value = false
    fetchKeywords()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  } finally {
    submitting.value = false
  }
}

// -------- 启用/禁用 --------
const toggleKeyword = async (row: Keyword) => {
  row._toggling = true
  // 先乐观更新
  const original = row.is_active
  try {
    const { data } = await http.post(`/keywords/${row.id}/toggle`)
    row.is_active = data.is_active
  } catch (error: any) {
    row.is_active = original  // 回滚
    ElMessage.error(error.response?.data?.detail || '操作失败')
  } finally {
    row._toggling = false
  }
}

// -------- 删除 --------
const deleteKeyword = async (row: Keyword) => {
  try {
    await http.delete(`/keywords/${row.id}`)
    ElMessage.success('删除成功')
    keywords.value = keywords.value.filter(k => k.id !== row.id)
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '删除失败')
  }
}

// -------- 正则测试 --------
const testRegex = () => {
  if (!form.text || !regexTestInput.value) {
    regexTestResult.value = null
    return
  }
  try {
    const flags = form.is_case_sensitive ? '' : 'i'
    const regex = new RegExp(form.text, flags)
    regexTestResult.value = regex.test(regexTestInput.value)
  } catch {
    regexTestResult.value = false
  }
}

const formatTime = (t: string) => t ? dayjs(t).format('MM-DD HH:mm') : '-'

onMounted(fetchKeywords)
</script>

<style scoped lang="scss">
.keywords-page {
  .stat-row {
    margin-bottom: 16px;
    .stat-card {
      border-left: 4px solid #dcdfe6;
      &.active { border-left-color: #67c23a; }
      &.hit    { border-left-color: #e6a23c; }
      &.regex  { border-left-color: #409eff; }
      .stat-inner {
        .stat-num {
          font-size: 24px;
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
  }

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    .title { font-size: 15px; font-weight: 600; }
    .header-right { display: flex; align-items: center; }
  }

  .kw-cell {
    display: flex;
    align-items: center;
    .kw-text {
      background: #f5f7fa;
      padding: 2px 6px;
      border-radius: 3px;
      font-family: monospace;
      font-size: 13px;
      color: #303133;
    }
  }
  .kw-desc {
    font-size: 12px;
    color: #909399;
    margin-top: 3px;
    padding-left: 2px;
  }
  .text-gray { color: #c0c4cc; }
  .hit-count {
    color: #e6a23c;
    font-weight: bold;
  }

  .regex-test {
    background: #f9f9f9;
    border: 1px solid #ebeef5;
    border-radius: 6px;
    padding: 12px 16px;
    margin: 12px 0 0;
    .regex-test-title {
      font-size: 12px;
      color: #909399;
      margin-bottom: 8px;
    }
    .regex-result {
      margin-top: 6px;
      font-size: 13px;
      font-weight: 600;
      &.match { color: #67c23a; }
      &.no-match { color: #f56c6c; }
    }
  }

  .priority-hint {
    margin-left: 12px;
    font-size: 12px;
    color: #909399;
  }
}
</style>
