<template>
  <div class="settings-page">

    <!-- 监控设置 -->
    <el-card class="settings-card">
      <template #header>
        <span class="card-title"><el-icon><VideoCamera /></el-icon> 监控设置</span>
      </template>
      <el-form :model="form" label-width="160px" :rules="rules" ref="formRef">
        <el-form-item label="监控间隔（秒）" prop="monitor_interval">
          <el-input-number v-model="form.monitor_interval" :min="10" :max="3600" style="width:160px" />
          <span class="hint">每隔多少秒检查一次目标</span>
        </el-form-item>
        <el-form-item label="每次监控视频数" prop="batch_size">
          <el-input-number v-model="form.batch_size" :min="1" :max="50" style="width:160px" />
          <span class="hint">每次获取最近N个视频</span>
        </el-form-item>
        <el-form-item label="评论最大页数" prop="comment_pages">
          <el-input-number v-model="form.comment_pages" :min="1" :max="20" style="width:160px" />
          <span class="hint">每个视频最多抓取几页评论（每页20条）</span>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 举报设置 -->
    <el-card class="settings-card" style="margin-top:16px">
      <template #header>
        <span class="card-title"><el-icon><Flag /></el-icon> 举报设置</span>
      </template>
      <el-form :model="form" label-width="160px">
        <el-form-item label="测试模式（干跑）">
          <el-switch v-model="form.dry_run" />
          <span class="hint" :class="{'warn': form.dry_run}">
            {{ form.dry_run ? '⚠️ 已开启：举报操作不会实际发送到B站' : '关闭：举报将真实发送' }}
          </span>
        </el-form-item>
        <el-form-item label="举报最小间隔（秒）" prop="report_interval">
          <el-input-number v-model="form.report_interval" :min="5" :max="3600" style="width:160px" />
          <span class="hint">两次自动举报之间的最小等待时间</span>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- AI / LLM 配置 -->
    <el-card id="ai-config" class="settings-card" style="margin-top:16px">
      <template #header>
        <div class="card-header-with-badge">
          <span class="card-title"><el-icon><MagicStick /></el-icon> AI 智能分析配置</span>
          <el-tag v-if="form.llm_enabled" type="success" size="small">已配置</el-tag>
          <el-tag v-else type="info" size="small">未配置</el-tag>
        </div>
      </template>

      <el-alert
        v-if="!form.llm_enabled"
        type="info"
        :closable="false"
        style="margin-bottom:16px"
      >
        <template #title>配置 LLM API 后，AI 智能分析功能将自动开启</template>
        <div style="margin-top:6px; line-height:1.8; font-size:13px">
          支持各种兼容 OpenAI API 格式的大模型服务：<br/>
          • <strong>DeepSeek</strong>（推荐，中文效果好，便宜）：
          <el-link type="primary" href="https://platform.deepseek.com" target="_blank">platform.deepseek.com</el-link>，
          Base URL: <code>https://api.deepseek.com/v1</code>，Model: <code>deepseek-chat</code><br/>
          • <strong>通义千问（阿里云）</strong>：
          <el-link type="primary" href="https://dashscope.aliyuncs.com" target="_blank">dashscope.aliyuncs.com</el-link>，
          Base URL: <code>https://dashscope.aliyuncs.com/compatible-mode/v1</code>，Model: <code>qwen-turbo</code><br/>
          • <strong>智谱AI（GLM）</strong>：
          <el-link type="primary" href="https://open.bigmodel.cn" target="_blank">open.bigmodel.cn</el-link>，
          Base URL: <code>https://open.bigmodel.cn/api/paas/v4</code>，Model: <code>glm-4-flash</code><br/>
          • <strong>OpenAI</strong>：Base URL: <code>https://api.openai.com/v1</code>，Model: <code>gpt-4o-mini</code><br/>
          • <strong>本地模型（Ollama）</strong>：Base URL: <code>http://localhost:11434/v1</code>，Model: <code>qwen2.5:7b</code>
        </div>
      </el-alert>

      <el-form :model="form" label-width="160px">
        <el-form-item label="API Base URL">
          <el-input
            v-model="form.llm_base_url"
            placeholder="https://api.deepseek.com/v1"
            style="width:400px"
            clearable
          />
        </el-form-item>

        <el-form-item label="API Key" required>
          <el-input
            v-model="form.llm_api_key"
            :type="showApiKey ? 'text' : 'password'"
            placeholder="输入 API Key"
            style="width:400px"
            autocomplete="new-password"
          >
            <template #suffix>
              <el-icon style="cursor:pointer" @click="showApiKey = !showApiKey">
                <component :is="showApiKey ? 'Hide' : 'View'" />
              </el-icon>
            </template>
          </el-input>
          <span class="hint">填写后自动加密保存，不会明文存储</span>
        </el-form-item>

        <el-form-item label="模型名称">
          <el-input
            v-model="form.llm_model"
            placeholder="deepseek-chat"
            style="width:250px"
          />
          <div style="margin-top:4px">
            <el-tag
              v-for="preset in modelPresets"
              :key="preset.model"
              class="preset-tag"
              @click="applyPreset(preset)"
            >
              {{ preset.label }}
            </el-tag>
          </div>
        </el-form-item>

        <el-form-item label="最大 Token 数">
          <el-input-number v-model="form.llm_max_tokens" :min="512" :max="32768" style="width:160px" />
        </el-form-item>

        <el-form-item label="温度（Temperature）">
          <el-slider
            v-model="form.llm_temperature"
            :min="0" :max="1" :step="0.05"
            style="width:300px"
            show-input
            :input-size="'small'"
          />
          <span class="hint">越低越稳定（推荐 0.2~0.4）</span>
        </el-form-item>

        <el-form-item label="请求超时（秒）">
          <el-input-number v-model="form.llm_timeout" :min="10" :max="300" style="width:160px" />
        </el-form-item>

        <!-- 测试连接 -->
        <el-form-item label=" ">
          <el-button
            type="primary"
            plain
            @click="testLLMConnection"
            :loading="testingLLM"
            :disabled="!form.llm_api_key || !form.llm_base_url"
          >
            <el-icon><Connection /></el-icon>
            测试连接
          </el-button>
          <el-tag v-if="llmTestResult === 'ok'" type="success" style="margin-left:12px">连接成功</el-tag>
          <el-tag v-else-if="llmTestResult === 'fail'" type="danger" style="margin-left:12px">连接失败</el-tag>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 保存按钮 -->
    <div class="save-bar">
      <el-button type="primary" size="large" @click="saveSettings" :loading="saving">
        <el-icon><Check /></el-icon>
        保存所有设置
      </el-button>
    </div>

  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '@/api/http'

const route = useRoute()

const formRef = ref()
const saving = ref(false)
const testingLLM = ref(false)
const llmTestResult = ref<'ok' | 'fail' | null>(null)
const showApiKey = ref(false)

const form = reactive({
  monitor_interval: 30,
  batch_size: 10,
  comment_pages: 5,
  dry_run: false,
  report_interval: 60,
  // LLM
  llm_api_key: '',
  llm_base_url: 'https://api.deepseek.com/v1',
  llm_model: 'deepseek-chat',
  llm_max_tokens: 4096,
  llm_temperature: 0.3,
  llm_timeout: 60,
  llm_enabled: false,
})

const rules = {
  monitor_interval: [{ type: 'number', min: 10, message: '最小10秒', trigger: 'blur' }],
  comment_pages: [{ type: 'number', min: 1, max: 20, message: '1-20页', trigger: 'blur' }],
}

const modelPresets = [
  { label: 'DeepSeek Chat', model: 'deepseek-chat', base_url: 'https://api.deepseek.com/v1' },
  { label: 'DeepSeek R1', model: 'deepseek-reasoner', base_url: 'https://api.deepseek.com/v1' },
  { label: '通义 Turbo', model: 'qwen-turbo', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1' },
  { label: '通义 Plus', model: 'qwen-plus', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1' },
  { label: 'GLM-4-Flash', model: 'glm-4-flash', base_url: 'https://open.bigmodel.cn/api/paas/v4' },
  { label: 'GPT-4o-mini', model: 'gpt-4o-mini', base_url: 'https://api.openai.com/v1' },
  { label: 'Qwen2.5:7b (本地)', model: 'qwen2.5:7b', base_url: 'http://localhost:11434/v1' },
]

const applyPreset = (preset: typeof modelPresets[0]) => {
  form.llm_model = preset.model
  form.llm_base_url = preset.base_url
}

const fetchSettings = async () => {
  try {
    const { data } = await http.get('/settings')
    form.monitor_interval = data.monitor_interval ?? 30
    form.batch_size = data.batch_size ?? 10
    form.comment_pages = data.comment_pages ?? 5
    form.dry_run = data.dry_run ?? false
    form.report_interval = data.report_interval ?? 60
    // LLM
    form.llm_api_key = data.llm_api_key || ''
    form.llm_base_url = data.llm_base_url || 'https://api.deepseek.com/v1'
    form.llm_model = data.llm_model || 'deepseek-chat'
    form.llm_max_tokens = data.llm_max_tokens || 4096
    form.llm_temperature = data.llm_temperature ?? 0.3
    form.llm_timeout = data.llm_timeout || 60
    form.llm_enabled = data.llm_enabled || false
  } catch (error: any) {
    ElMessage.error('获取设置失败')
  }
}

const saveSettings = async () => {
  saving.value = true
  try {
    await http.post('/settings', {
      monitor_interval: form.monitor_interval,
      batch_size: form.batch_size,
      comment_pages: form.comment_pages,
      dry_run: form.dry_run,
      report_interval: form.report_interval,
      llm_api_key: form.llm_api_key,
      llm_base_url: form.llm_base_url,
      llm_model: form.llm_model,
      llm_max_tokens: form.llm_max_tokens,
      llm_temperature: form.llm_temperature,
      llm_timeout: form.llm_timeout,
    })
    ElMessage.success('设置已保存')
    // 重新加载以更新 llm_enabled 和masked key
    await fetchSettings()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

const testLLMConnection = async () => {
  testingLLM.value = true
  llmTestResult.value = null
  try {
    // 先保存最新配置
    await http.post('/settings', {
      llm_api_key: form.llm_api_key,
      llm_base_url: form.llm_base_url,
      llm_model: form.llm_model,
      llm_timeout: form.llm_timeout,
    })
    // 测试连接
    const { data } = await http.get('/ai/status')
    if (data.available) {
      llmTestResult.value = 'ok'
      ElMessage.success('LLM 连接成功！')
    } else {
      llmTestResult.value = 'fail'
      ElMessage.error('LLM 未启用，请检查 API Key')
    }
  } catch (error: any) {
    llmTestResult.value = 'fail'
    ElMessage.error(error.response?.data?.detail || 'LLM 连接测试失败')
  } finally {
    testingLLM.value = false
  }
}

onMounted(async () => {
  await fetchSettings()
  // 若从外部带 hash 跳转过来，自动滚动到对应区域
  if (route.hash) {
    await nextTick()
    const el = document.querySelector(route.hash)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
})
</script>

<style scoped lang="scss">
.settings-page {
  .settings-card {
    .card-title {
      font-size: 15px;
      font-weight: 600;
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .card-header-with-badge {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .hint {
      margin-left: 10px;
      font-size: 12px;
      color: #909399;
      &.warn {
        color: #e6a23c;
        font-weight: 500;
      }
    }
    .preset-tag {
      cursor: pointer;
      margin-right: 6px;
      margin-top: 4px;
      user-select: none;
      &:hover {
        opacity: 0.8;
      }
    }
    code {
      background: #f5f7fa;
      padding: 1px 4px;
      border-radius: 3px;
      font-size: 12px;
      color: #e6a23c;
    }
  }

  .save-bar {
    margin-top: 24px;
    display: flex;
    justify-content: flex-end;
    padding-bottom: 40px;
  }
}
</style>
