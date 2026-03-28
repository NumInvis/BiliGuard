<template>
  <div class="targets-page">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>监控目标</span>
          <el-button type="primary" @click="showAddDialog = true">
            <el-icon><Plus /></el-icon>
            添加目标
          </el-button>
        </div>
      </template>
      
      <el-table :data="targets" v-loading="loading">
        <el-table-column prop="uid" label="UID" width="120">
          <template #default="{ row }">
            <el-link type="primary" @click="openUserSpace(row.uid)">{{ row.uid }}</el-link>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="名称" />
        <el-table-column label="监控类型" width="200">
          <template #default="{ row }">
            <el-checkbox v-model="row.monitor_video" disabled>视频</el-checkbox>
            <el-checkbox v-model="row.monitor_dynamic" disabled>动态</el-checkbox>
            <el-checkbox v-model="row.monitor_live" disabled>直播</el-checkbox>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'active' ? 'success' : 'info'">
              {{ row.status === 'active' ? '监控中' : '已暂停' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="total_checks" label="检查次数" width="100" />
        <el-table-column prop="total_matches" label="命中次数" width="100">
          <template #default="{ row }">
            <el-link v-if="row.total_matches > 0" type="danger" @click="viewMessages(row)">
              {{ row.total_matches }}
            </el-link>
            <span v-else>{{ row.total_matches }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button link type="primary" @click="toggleTarget(row)">
              {{ row.status === 'active' ? '暂停' : '启动' }}
            </el-button>
            <el-button link type="danger" @click="deleteTarget(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
    
    <!-- 添加目标对话框 -->
    <el-dialog v-model="showAddDialog" title="添加监控目标" width="500px">
      <el-form :model="addForm" label-width="100px">
        <el-form-item label="UID" required>
          <el-input v-model="addForm.uid" placeholder="请输入B站UID" />
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="addForm.name" placeholder="可选，留空自动获取" />
        </el-form-item>
        <el-form-item label="监控类型">
          <el-checkbox v-model="addForm.monitor_video">视频</el-checkbox>
          <el-checkbox v-model="addForm.monitor_dynamic">动态</el-checkbox>
          <el-checkbox v-model="addForm.monitor_live">直播</el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showAddDialog = false">取消</el-button>
        <el-button type="primary" @click="addTarget" :loading="addLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '@/api/http'
import { useRouter } from 'vue-router'

const router = useRouter()

const targets = ref([])
const loading = ref(false)
const showAddDialog = ref(false)
const addLoading = ref(false)
const addForm = ref({
  uid: '',
  name: '',
  monitor_video: true,
  monitor_dynamic: true,
  monitor_live: false
})

const fetchTargets = async () => {
  loading.value = true
  try {
    const { data } = await http.get('/targets')
    targets.value = data.items || []
  } catch (error: any) {
    console.error('获取目标列表失败:', error)
    ElMessage.error(error.response?.data?.detail || '获取目标列表失败')
  } finally {
    loading.value = false
  }
}

const addTarget = async () => {
  if (!addForm.value.uid) {
    ElMessage.warning('请输入UID')
    return
  }

  // 验证UID是否为数字
  if (!/^\d+$/.test(addForm.value.uid)) {
    ElMessage.warning('UID必须是数字')
    return
  }

  addLoading.value = true
  try {
    await http.post('/targets', addForm.value)
    ElMessage.success('添加成功')
    showAddDialog.value = false
    addForm.value = {
      uid: '',
      name: '',
      monitor_video: true,
      monitor_dynamic: true,
      monitor_live: false
    }
    fetchTargets()
  } catch (error: any) {
    const msg = error.response?.data?.detail || '添加失败'
    ElMessage.error(msg)
  } finally {
    addLoading.value = false
  }
}

const toggleTarget = async (row: any) => {
  try {
    await http.post(`/targets/${row.id}/toggle`)
    ElMessage.success('操作成功')
    fetchTargets()
  } catch (error: any) {
    console.error('切换目标状态失败:', error)
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

const deleteTarget = async (row: any) => {
  try {
    await ElMessageBox.confirm('确定要删除该目标吗？', '提示', {
      type: 'warning'
    })
    await http.delete(`/targets/${row.id}`)
    ElMessage.success('删除成功')
    fetchTargets()
  } catch (error: any) {
    if (error !== 'cancel') {
      console.error('删除目标失败:', error)
      ElMessage.error(error.response?.data?.detail || '删除失败')
    }
  }
}

onMounted(fetchTargets)

// 打开用户空间
const openUserSpace = (uid: string) => {
  window.open(`https://space.bilibili.com/${uid}`, '_blank')
}

// 查看消息
const viewMessages = (row: any) => {
  router.push({
    path: '/messages',
    query: { target_id: row.id, target_name: row.name }
  })
}
</script>

<style scoped lang="scss">
.targets-page {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
}
</style>
