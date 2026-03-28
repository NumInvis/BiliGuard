<template>
  <div class="accounts-page">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>账号管理</span>
          <div>
            <el-button type="success" @click="showQRDialog = true" style="margin-right: 10px;">
              <el-icon><Scan /></el-icon>
              扫码登录
            </el-button>
            <el-button type="primary" @click="showAddDialog = true">
              <el-icon><Plus /></el-icon>
              手动添加
            </el-button>
          </div>
        </div>
      </template>

      <el-table :data="accounts" v-loading="loading">
        <el-table-column prop="uid" label="UID" width="120" />
        <el-table-column prop="username" label="用户名" />
        <el-table-column prop="level" label="等级" width="80" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">
              {{ getStatusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="total_requests" label="请求数" width="100" />
        <el-table-column prop="total_reports" label="举报数" width="100" />
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button link type="primary" @click="validateAccount(row)">验证</el-button>
            <el-button link type="danger" @click="deleteAccount(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 手动添加账号对话框 -->
    <el-dialog v-model="showAddDialog" title="手动添加账号" width="500px">
      <el-form :model="addForm" label-width="80px">
        <el-form-item label="UID">
          <el-input v-model="addForm.uid" placeholder="请输入B站UID" />
        </el-form-item>
        <el-form-item label="Cookie">
          <el-input
            v-model="addForm.cookies"
            type="textarea"
            :rows="4"
            placeholder="请输入Cookie字符串"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showAddDialog = false">取消</el-button>
        <el-button type="primary" @click="addAccount" :loading="addLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 扫码登录对话框 -->
    <el-dialog v-model="showQRDialog" title="扫码登录" width="400px" :close-on-click-modal="false" @close="stopPolling">
      <div class="qr-login-container">
        <div v-if="qrLoading" class="qr-loading">
          <el-icon class="is-loading" :size="32"><Loading /></el-icon>
          <p>正在生成二维码...</p>
        </div>
        <div v-else-if="qrError" class="qr-error">
          <el-icon :size="32" color="#f56c6c"><CircleClose /></el-icon>
          <p>{{ qrError }}</p>
          <el-button type="primary" @click="generateQRCode">重试</el-button>
        </div>
        <div v-else-if="qrStatus === 'success'" class="qr-success">
          <el-icon :size="32" color="#67c23a"><CircleCheck /></el-icon>
          <p>登录成功！</p>
          <p class="user-info">{{ qrUserInfo }}</p>
        </div>
        <div v-else class="qr-code-wrapper">
          <div v-if="qrUrl" class="qr-code">
            <canvas ref="qrCanvas" width="200" height="200"></canvas>
          </div>
          <p class="qr-tip">请使用B站APP扫描二维码登录</p>
          <p class="qr-status">{{ getQRStatusText() }}</p>
          <el-button v-if="qrStatus === 'expired'" type="primary" size="small" @click="generateQRCode">重新生成</el-button>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '@/api/http'
import QRCode from 'qrcode'

const accounts = ref([])
const loading = ref(false)
const showAddDialog = ref(false)
const addLoading = ref(false)
const addForm = ref({ uid: '', cookies: '' })

// 扫码登录相关
const showQRDialog = ref(false)
const qrLoading = ref(false)
const qrError = ref('')
const qrUrl = ref('')
const qrKey = ref('')
const qrStatus = ref('waiting') // waiting, scanning, confirming, success, expired
const qrUserInfo = ref('')
const qrCanvas = ref<HTMLCanvasElement | null>(null)
let pollTimer: number | null = null
let isPollInFlight = false  // 防止轮询重叠：上一次请求未完成时跳过本次

const fetchAccounts = async () => {
  loading.value = true
  try {
    const { data } = await http.get('/accounts')
    accounts.value = data.items || []
  } catch (error) {
    ElMessage.error('获取账号列表失败')
  } finally {
    loading.value = false
  }
}

// 用本地 qrcode 库把 URL 绘制到 canvas
const renderQRToCanvas = async (url: string) => {
  await nextTick()
  const canvas = qrCanvas.value
  if (!canvas) return
  try {
    await QRCode.toCanvas(canvas, url, {
      width: 200,
      margin: 2,
      color: { dark: '#000000', light: '#ffffff' }
    })
  } catch (e) {
    console.error('二维码渲染失败:', e)
  }
}

// 生成二维码
const generateQRCode = async () => {
  qrLoading.value = true
  qrError.value = ''
  qrStatus.value = 'waiting'
  qrUrl.value = ''
  qrKey.value = ''

  try {
    const { data } = await http.post('/accounts/qr-code/generate')
    if (data.success) {
      qrUrl.value = data.url
      qrKey.value = data.qrcode_key
      qrStatus.value = 'waiting'
      // 必须先关闭 loading，让 v-else 分支下的 canvas DOM 挂载
      // 否则 qrLoading=true 时 canvas 根本不在 DOM 里，ref 为 null
      qrLoading.value = false
      await nextTick()
      await renderQRToCanvas(data.url)
      startPolling()
    } else {
      qrError.value = '生成二维码失败'
      qrLoading.value = false
    }
  } catch (error: any) {
    qrError.value = error.response?.data?.detail || '生成二维码失败'
    qrLoading.value = false
  }
}

// 开始轮询
const startPolling = () => {
  stopPolling()
  pollTimer = window.setInterval(pollQRStatus, 2000)
}

// 停止轮询
const stopPolling = () => {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

// 轮询二维码状态
const pollQRStatus = async () => {
  if (!qrKey.value || isPollInFlight) return
  isPollInFlight = true
  try {
    const { data } = await http.post('/accounts/qr-code/poll', null, {
      params: { qrcode_key: qrKey.value }
    })

    if (data.code === 86101) {
      qrStatus.value = 'waiting'
    } else if (data.code === 86090) {
      qrStatus.value = 'scanning'
    } else if (data.code === 86038) {
      qrStatus.value = 'expired'
      stopPolling()
    } else if (data.success && data.cookies) {
      qrStatus.value = 'confirming'
      await confirmLogin(data.cookies)
    }
  } catch (error: any) {
    console.error('轮询失败:', error)
  } finally {
    isPollInFlight = false
  }
}

// 确认登录并添加账号 - 使用 POST body 传 cookies，避免特殊字符被 URL 编码破坏
const confirmLogin = async (cookies: string) => {
  try {
    const { data } = await http.post('/accounts/qr-code/confirm', { cookies })

    if (data.success) {
      qrStatus.value = 'success'
      qrUserInfo.value = `${data.account.username} (UID: ${data.account.uid})`
      ElMessage.success(data.message || '扫码登录成功')
      fetchAccounts()
      setTimeout(() => {
        showQRDialog.value = false
        resetQRState()
      }, 3000)
    }
  } catch (error: any) {
    qrStatus.value = 'error'
    qrError.value = error.response?.data?.detail || '登录失败'
    ElMessage.error(qrError.value)
  }
  stopPolling()
}

// 获取二维码状态文本
const getQRStatusText = () => {
  const statusMap: Record<string, string> = {
    waiting: '等待扫码...',
    scanning: '已扫码，等待确认...',
    confirming: '正在确认登录...',
    expired: '二维码已过期，请重新生成',
    error: '登录失败'
  }
  return statusMap[qrStatus.value] || '等待扫码...'
}

// 重置二维码状态
const resetQRState = () => {
  qrLoading.value = false
  qrError.value = ''
  qrUrl.value = ''
  qrKey.value = ''
  qrStatus.value = 'waiting'
  qrUserInfo.value = ''
  stopPolling()
}

// 监听对话框打开
watch(showQRDialog, (val) => {
  if (val) {
    generateQRCode()
  } else {
    stopPolling()
  }
})

// 保险机制：当 qrUrl 有值且不在 loading 状态时，确保 canvas 被渲染
// 修复：canvas 为空白时才重绘（原来逻辑反转，有内容时才重绘）
watch([qrUrl, qrLoading], async ([url, loading]) => {
  if (url && !loading) {
    await nextTick()
    const canvas = qrCanvas.value
    if (canvas) {
      const ctx = canvas.getContext('2d')
      if (ctx) {
        try {
          const imgData = ctx.getImageData(0, 0, 1, 1).data
          const isEmpty = imgData.every((v: number) => v === 0)
          if (isEmpty) {
            await renderQRToCanvas(url)
          }
        } catch {
          // 跨域canvas异常，直接重绘
          await renderQRToCanvas(url)
        }
      }
    }
  }
})

const addAccount = async () => {
  addLoading.value = true
  try {
    // 使用 POST body 传递，避免 cookies 字符串在 URL 中被破坏
    await http.post('/accounts', {
      uid: addForm.value.uid,
      cookies: addForm.value.cookies
    })
    ElMessage.success('添加成功')
    showAddDialog.value = false
    addForm.value = { uid: '', cookies: '' }
    fetchAccounts()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '添加失败')
  } finally {
    addLoading.value = false
  }
}

const validateAccount = async (row: any) => {
  try {
    await http.post(`/accounts/${row.id}/validate`)
    ElMessage.success('验证成功')
    fetchAccounts()
  } catch (error) {
    ElMessage.error('验证失败')
  }
}

const deleteAccount = async (row: any) => {
  try {
    await ElMessageBox.confirm('确定要删除该账号吗？', '提示', {
      type: 'warning'
    })
    await http.delete(`/accounts/${row.id}`)
    ElMessage.success('删除成功')
    fetchAccounts()
  } catch (error: any) {
    if (error !== 'cancel') {
      ElMessage.error('删除失败')
    }
  }
}

const getStatusType = (status: string) => {
  const map: Record<string, string> = {
    active: 'success',
    inactive: 'info',
    cooldown: 'warning',
    invalid: 'danger'
  }
  return map[status] || 'info'
}

const getStatusText = (status: string) => {
  const map: Record<string, string> = {
    active: '正常',
    inactive: '未激活',
    cooldown: '冷却中',
    invalid: '已失效'
  }
  return map[status] || status
}

onMounted(fetchAccounts)
onUnmounted(stopPolling)
</script>

<style scoped lang="scss">
.accounts-page {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
}

.qr-login-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 20px;

  .qr-loading, .qr-error, .qr-success {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 15px;
    padding: 30px;
  }

  .qr-code-wrapper {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 15px;

    .qr-code {
      padding: 10px;
      background: white;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.1);

      img {
        display: block;
        width: 200px;
        height: 200px;
      }
    }

    .qr-tip {
      color: #606266;
      font-size: 14px;
      margin: 0;
    }

    .qr-status {
      color: #409eff;
      font-size: 13px;
      margin: 0;
    }
  }

  .qr-success {
    .user-info {
      color: #606266;
      font-size: 14px;
      margin-top: 10px;
    }
  }
}
</style>
