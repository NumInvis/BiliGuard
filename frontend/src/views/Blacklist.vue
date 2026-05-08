<template>
  <div class="blacklist-page">
    <el-card>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="title">黑名单管理</span>
            <el-tag type="danger" v-if="blacklist.length > 0">共 {{ blacklist.length }} 人</el-tag>
          </div>
          <div class="header-right">
            <el-input
              v-model="searchQuery"
              placeholder="搜索UID或昵称"
              style="width:200px; margin-right:8px"
              clearable
              @clear="searchQuery = ''"
            >
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-button type="primary" @click="openAddDialog">
              <el-icon><Plus /></el-icon>
              添加黑名单
            </el-button>
          </div>
        </div>
      </template>

      <el-table :data="filteredBlacklist" v-loading="loading" row-key="id">
        <el-table-column label="用户" min-width="200">
          <template #default="{ row }">
            <div class="user-cell">
              <el-link
                type="primary"
                :href="`https://space.bilibili.com/${row.uid}`"
                target="_blank"
                class="uid-link"
              >
                <el-icon><User /></el-icon>
                {{ row.name || ('UID: ' + row.uid) }}
              </el-link>
              <span class="uid-text">UID: {{ row.uid }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="拉黑原因" min-width="160">
          <template #default="{ row }">
            <span v-if="row.reason" class="reason-text">{{ row.reason }}</span>
            <span v-else class="text-gray">未填写</span>
          </template>
        </el-table-column>

        <el-table-column label="证据链接" width="100" align="center">
          <template #default="{ row }">
            <el-link
              v-if="row.evidence"
              type="primary"
              :href="row.evidence"
              target="_blank"
              size="small"
            >
              <el-icon><Link /></el-icon>查看
            </el-link>
            <span v-else class="text-gray">-</span>
          </template>
        </el-table-column>

        <el-table-column label="来源" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.source === 'ai'" type="warning" size="small">AI推荐</el-tag>
            <el-tag v-else-if="row.source === 'monitor'" type="info" size="small">自动发现</el-tag>
            <el-tag v-else size="small">手动添加</el-tag>
          </template>
        </el-table-column>

        <el-table-column label="命中次数" width="100" align="right" sortable :sort-method="(a,b) => b.hit_count - a.hit_count">
          <template #default="{ row }">
            <span :class="{'hit-count': row.hit_count > 0}">{{ row.hit_count || 0 }}</span>
          </template>
        </el-table-column>

        <el-table-column prop="created_at" label="添加时间" width="120">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>

        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEditDialog(row)">编辑</el-button>
            <el-popconfirm
              :title="`确认从黑名单移除 UID ${row.uid}？`"
              @confirm="deleteEntry(row)"
            >
              <template #reference>
                <el-button link type="danger">移除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && filteredBlacklist.length === 0" description="暂无黑名单记录" />
    </el-card>

    <!-- 添加/编辑对话框 -->
    <el-dialog
      v-model="dialogVisible"
      :title="editTarget ? '编辑黑名单' : '添加黑名单'"
      width="480px"
      destroy-on-close
    >
      <el-form :model="form" label-width="90px" ref="formRef">
        <el-form-item label="用户 UID" required>
          <el-input
            v-model="form.uid"
            placeholder="请输入B站用户UID（纯数字）"
            :disabled="!!editTarget"
          >
            <template #append v-if="!editTarget">
              <el-button @click="lookupUser" :loading="lookingUp">查询用户</el-button>
            </template>
          </el-input>
          <div v-if="lookedUpName" class="lookup-result">
            <el-icon><Check /></el-icon>
            找到用户：<strong>{{ lookedUpName }}</strong>
          </div>
        </el-form-item>

        <el-form-item label="用户昵称">
          <el-input v-model="form.name" placeholder="可选，便于识别" />
        </el-form-item>

        <el-form-item label="拉黑原因">
          <el-input
            v-model="form.reason"
            type="textarea"
            :rows="2"
            placeholder="描述拉黑原因（如：多次发布违规内容）"
          />
        </el-form-item>

        <el-form-item label="证据链接">
          <el-input
            v-model="form.evidence"
            placeholder="https://www.bilibili.com/video/... 或动态链接"
          />
          <div class="hint">可以填写违规评论/动态的链接作为证据</div>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="danger" @click="submitEntry" :loading="submitting">
          {{ editTarget ? '保存' : '加入黑名单' }}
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

interface BlacklistEntry {
  id: string
  uid: string
  name: string
  reason: string
  evidence: string
  source: string
  hit_count: number
  created_at: string
}

const blacklist = ref<BlacklistEntry[]>([])
const loading = ref(false)
const searchQuery = ref('')
const dialogVisible = ref(false)
const editTarget = ref<BlacklistEntry | null>(null)
const submitting = ref(false)
const formRef = ref()
const lookingUp = ref(false)
const lookedUpName = ref('')

const form = reactive({
  uid: '',
  name: '',
  reason: '',
  evidence: '',
})

const filteredBlacklist = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return blacklist.value
  return blacklist.value.filter(b =>
    b.uid.includes(q) ||
    (b.name || '').toLowerCase().includes(q) ||
    (b.reason || '').toLowerCase().includes(q)
  )
})

const fetchBlacklist = async () => {
  loading.value = true
  try {
    const { data } = await http.get('/blacklist')
    blacklist.value = data.items || []
  } catch {
    ElMessage.error('获取黑名单失败')
  } finally {
    loading.value = false
  }
}

const openAddDialog = () => {
  editTarget.value = null
  Object.assign(form, { uid: '', name: '', reason: '', evidence: '' })
  lookedUpName.value = ''
  dialogVisible.value = true
}

const openEditDialog = (row: BlacklistEntry) => {
  editTarget.value = row
  Object.assign(form, {
    uid: row.uid,
    name: row.name || '',
    reason: row.reason || '',
    evidence: row.evidence || '',
  })
  lookedUpName.value = ''
  dialogVisible.value = true
}

const lookupUser = async () => {
  if (!form.uid.trim() || !/^\d+$/.test(form.uid.trim())) {
    ElMessage.warning('请输入纯数字UID')
    return
  }
  lookingUp.value = true
  lookedUpName.value = ''
  try {
    // 调用B站用户信息接口（前端直接请求，通过代理）
    const { data } = await http.get(`/targets/lookup-user?uid=${form.uid.trim()}`)
    if (data.name) {
      form.name = data.name
      lookedUpName.value = data.name
    } else {
      ElMessage.info('未找到该用户，可手动填写昵称')
    }
  } catch {
    ElMessage.info('查询失败，可手动填写昵称')
  } finally {
    lookingUp.value = false
  }
}

const submitEntry = async () => {
  if (!form.uid.trim()) {
    ElMessage.warning('请输入UID')
    return
  }
  submitting.value = true
  try {
    if (editTarget.value) {
      // 更新（当前API不支持PUT，通过先删后加实现）
      await http.delete(`/blacklist/${editTarget.value.id}`)
      await http.post('/blacklist', form)
      ElMessage.success('更新成功')
    } else {
      await http.post('/blacklist', form)
      ElMessage.success('已加入黑名单')
    }
    dialogVisible.value = false
    fetchBlacklist()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  } finally {
    submitting.value = false
  }
}

const deleteEntry = async (row: BlacklistEntry) => {
  try {
    await http.delete(`/blacklist/${row.id}`)
    ElMessage.success('已从黑名单移除')
    blacklist.value = blacklist.value.filter(b => b.id !== row.id)
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '删除失败')
  }
}

const formatTime = (t: string) => t ? dayjs(t).format('MM-DD HH:mm') : '-'

onMounted(fetchBlacklist)
</script>

<style scoped lang="scss">
.blacklist-page {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    .header-left {
      display: flex;
      align-items: center;
      gap: 10px;
      .title { font-size: 15px; font-weight: 600; }
    }
    .header-right { display: flex; align-items: center; }
  }

  .user-cell {
    display: flex;
    flex-direction: column;
    .uid-link {
      font-weight: 500;
    }
    .uid-text {
      font-size: 11px;
      color: #909399;
      margin-top: 2px;
    }
  }

  .reason-text {
    font-size: 13px;
    color: #606266;
    word-break: break-all;
  }

  .text-gray { color: #c0c4cc; font-size: 12px; }
  .hit-count { color: #f56c6c; font-weight: bold; }

  .lookup-result {
    margin-top: 6px;
    font-size: 13px;
    color: #67c23a;
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .hint {
    font-size: 12px;
    color: #909399;
    margin-top: 4px;
  }
}
</style>
