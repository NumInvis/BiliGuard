<template>
  <div class="ai-analysis-page">
    <!-- 状态栏 -->
    <el-alert
      v-if="!aiStatus.available"
      type="warning"
      :closable="false"
      style="margin-bottom: 20px;"
    >
      <template #title>
        <span>AI 智能分析功能未启用</span>
      </template>
      <div style="margin-top: 6px; display: flex; align-items: center; gap: 12px;">
        <span style="font-size: 13px; color: #606266;">请先在系统设置中配置 LLM API Key，即可开启 AI 智能分析。</span>
        <el-button type="primary" size="small" @click="goToAiSettings">
          <el-icon style="margin-right:4px"><Setting /></el-icon>
          前往配置
        </el-button>
      </div>
    </el-alert>

    <!-- 分析控制面板 -->
    <el-card style="margin-bottom: 20px;">
      <template #header>
        <div class="card-header">
          <span>
            <el-icon style="vertical-align: middle; margin-right: 6px;"><MagicStick /></el-icon>
            AI 智能分析
          </span>
          <el-tag v-if="aiStatus.available" type="success">
            {{ aiStatus.model }} 已就绪
          </el-tag>
          <el-tag v-else type="warning">未配置</el-tag>
        </div>
      </template>

      <el-row :gutter="20" align="middle">
        <el-col :span="6">
          <div class="form-item">
            <label>分析样本数量</label>
            <el-input-number v-model="analyzeForm.limit" :min="10" :max="200" :step="10" style="width:100%" />
          </div>
        </el-col>
        <el-col :span="6">
          <div class="form-item">
            <label>监控目标（可选）</label>
            <el-select v-model="analyzeForm.target_id" placeholder="全局分析" clearable style="width:100%">
              <el-option v-for="t in targets" :key="t.id" :label="t.name || t.uid" :value="t.id" />
            </el-select>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="form-item">
            <label>分析重点（可选）</label>
            <el-input v-model="analyzeForm.focus" placeholder="如：重点关注广告推广行为" />
          </div>
        </el-col>
        <el-col :span="6">
          <div class="form-item" style="padding-top: 22px;">
            <el-checkbox v-model="analyzeForm.include_pending">包含未命中消息</el-checkbox>
          </div>
        </el-col>
      </el-row>

      <div style="margin-top: 16px; text-align: center;">
        <el-button
          type="primary"
          size="large"
          :loading="analyzing"
          :disabled="!aiStatus.available"
          @click="doAnalyze"
          style="min-width: 160px;"
        >
          <el-icon v-if="!analyzing"><MagicStick /></el-icon>
          {{ analyzing ? '分析中...' : '开始 AI 分析' }}
        </el-button>
        <div v-if="analyzing" style="margin-top: 8px; color: #909399; font-size: 13px;">
          正在让 AI 分析违规模式，通常需要 10-30 秒...
        </div>
      </div>
    </el-card>

    <!-- 分析结果 -->
    <template v-if="analysisResult">
      <!-- 总结 -->
      <el-card style="margin-bottom: 20px;" v-if="analysisResult.summary">
        <template #header>
          <span>📋 分析摘要</span>
        </template>
        <el-alert :title="analysisResult.summary" type="info" :closable="false" show-icon />
        <div style="margin-top: 12px; color: #606266; font-size: 13px;">
          已分析 <strong>{{ analysisResult.analyzed_count }}</strong> 条命中消息，
          发现 <strong>{{ analysisResult.keywords?.length || 0 }}</strong> 个关键词建议，
          <strong>{{ analysisResult.blacklist_uids?.length || 0 }}</strong> 个黑名单建议
        </div>
      </el-card>

      <!-- 一键全部采纳 -->
      <div style="margin-bottom: 16px; text-align: right;" v-if="hasNewRecommendations">
        <el-button type="success" @click="batchApplyAll" :loading="batchApplying">
          <el-icon><Select /></el-icon>
          一键采纳所有新推荐
        </el-button>
      </div>

      <el-row :gutter="20">
        <!-- 关键词推荐 -->
        <el-col :xs="24" :lg="14">
          <el-card>
            <template #header>
              <div class="card-header">
                <span>🔑 关键词推荐 ({{ analysisResult.keywords?.length || 0 }})</span>
              </div>
            </template>

            <div v-if="!analysisResult.keywords?.length" class="empty-tip">
              未发现需要新增的关键词
            </div>

            <div v-for="(kw, idx) in analysisResult.keywords" :key="idx" class="recommendation-card">
              <div class="rec-header">
                <div class="rec-title">
                  <el-tag size="small" :type="kw.is_regex ? 'warning' : 'primary'" style="margin-right: 8px;">
                    {{ kw.is_regex ? '正则' : '关键词' }}
                  </el-tag>
                  <el-tag size="small" :type="getCategoryType(kw.category)" style="margin-right: 8px;">
                    {{ getCategoryLabel(kw.category) }}
                  </el-tag>
                  <code class="keyword-text">{{ kw.text }}</code>
                </div>
                <div class="rec-actions">
                  <el-tag v-if="kw.already_exists" type="success" size="small">已存在</el-tag>
                  <el-button
                    v-else
                    type="primary"
                    size="small"
                    @click="applyKeyword(kw)"
                    :loading="kw._applying"
                  >
                    采纳
                  </el-button>
                </div>
              </div>

              <div class="rec-reason">
                <strong>推荐理由：</strong>{{ kw.reason }}
              </div>

              <div v-if="kw.estimated_hit_rate" class="rec-hit-rate">
                <el-tag size="small" type="info">预计命中率：{{ kw.estimated_hit_rate }}</el-tag>
              </div>

              <!-- 证据 -->
              <el-collapse v-if="kw.evidence?.length">
                <el-collapse-item :title="`查看证据 (${kw.evidence.length} 条)`" :name="'kw-' + idx">
                  <div v-for="(ev, ei) in kw.evidence" :key="ei" class="evidence-item">
                    <div class="ev-author">{{ ev.author }}</div>
                    <div class="ev-content">{{ ev.content }}</div>
                    <el-button
                      v-if="ev.source_url"
                      type="primary"
                      link
                      size="small"
                      @click="window.open(ev.source_url, '_blank')"
                    >
                      查看原始评论 →
                    </el-button>
                  </div>
                </el-collapse-item>
              </el-collapse>
            </div>
          </el-card>
        </el-col>

        <!-- 黑名单推荐 -->
        <el-col :xs="24" :lg="10">
          <el-card>
            <template #header>
              <div class="card-header">
                <span>🚫 黑名单推荐 ({{ analysisResult.blacklist_uids?.length || 0 }})</span>
              </div>
            </template>

            <div v-if="!analysisResult.blacklist_uids?.length" class="empty-tip">
              未发现需要拉黑的用户
            </div>

            <div v-for="(bl, idx) in analysisResult.blacklist_uids" :key="idx" class="recommendation-card">
              <div class="rec-header">
                <div class="rec-title">
                  <el-tag size="small" :type="getSeverityType(bl.severity)" style="margin-right: 8px;">
                    {{ getSeverityLabel(bl.severity) }}
                  </el-tag>
                  <el-button type="primary" link @click="window.open(`https://space.bilibili.com/${bl.uid}`, '_blank')">
                    {{ bl.name || bl.uid }}
                  </el-button>
                  <span style="color: #909399; font-size: 12px; margin-left: 6px;">UID: {{ bl.uid }}</span>
                </div>
                <div class="rec-actions">
                  <el-tag v-if="bl.already_exists" type="success" size="small">已拉黑</el-tag>
                  <el-button
                    v-else
                    type="danger"
                    size="small"
                    @click="applyBlacklist(bl)"
                    :loading="bl._applying"
                  >
                    拉黑
                  </el-button>
                </div>
              </div>

              <div class="rec-reason">
                <strong>拉黑理由：</strong>{{ bl.reason }}
              </div>

              <el-collapse v-if="bl.evidence?.length">
                <el-collapse-item :title="`查看违规记录 (${bl.evidence.length} 条)`" :name="'bl-' + idx">
                  <div v-for="(ev, ei) in bl.evidence" :key="ei" class="evidence-item">
                    <div class="ev-content">{{ ev.content }}</div>
                    <div class="ev-time" v-if="ev.timestamp">{{ ev.timestamp }}</div>
                    <el-button
                      v-if="ev.source_url"
                      type="primary"
                      link
                      size="small"
                      @click="window.open(ev.source_url, '_blank')"
                    >
                      查看原始内容 →
                    </el-button>
                  </div>
                </el-collapse-item>
              </el-collapse>
            </div>
          </el-card>

          <!-- 不推荐项 -->
          <el-card v-if="analysisResult.not_recommended?.length" style="margin-top: 16px;">
            <template #header>
              <span>⚠️ AI 认为不适合添加的项 ({{ analysisResult.not_recommended?.length }})</span>
            </template>
            <div v-for="(item, idx) in analysisResult.not_recommended" :key="idx" class="not-rec-item">
              <strong>{{ item.item }}</strong>：{{ item.reason }}
            </div>
          </el-card>
        </el-col>
      </el-row>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import http from '@/api/http'

const router = useRouter()

const analyzing = ref(false)
const batchApplying = ref(false)
const aiStatus = ref<any>({ available: false })
const analysisResult = ref<any>(null)
const targets = ref<any[]>([])

const analyzeForm = ref({
  limit: 50,
  target_id: '',
  focus: '',
  include_pending: false
})

const hasNewRecommendations = computed(() => {
  if (!analysisResult.value) return false
  const hasNewKw = (analysisResult.value.keywords || []).some((k: any) => !k.already_exists)
  const hasNewBl = (analysisResult.value.blacklist_uids || []).some((b: any) => !b.already_exists)
  return hasNewKw || hasNewBl
})

const fetchAiStatus = async () => {
  try {
    const { data } = await http.get('/ai/status')
    aiStatus.value = data
  } catch (e) {
    console.error('获取AI状态失败:', e)
  }
}

const fetchTargets = async () => {
  try {
    const { data } = await http.get('/targets')
    targets.value = data.items || []
  } catch (e) {
    console.error('获取目标失败:', e)
  }
}

const goToAiSettings = () => {
  router.push({ name: 'Settings', hash: '#ai-config' })
}

const doAnalyze = async () => {
  analyzing.value = true
  analysisResult.value = null
  try {
    const params: any = {
      limit: analyzeForm.value.limit,
      include_pending: analyzeForm.value.include_pending
    }
    if (analyzeForm.value.target_id) params.target_id = analyzeForm.value.target_id
    if (analyzeForm.value.focus) params.focus = analyzeForm.value.focus

    const { data } = await http.post('/ai/analyze', params)
    analysisResult.value = data
    ElMessage.success(data.message || 'AI分析完成')
  } catch (e: any) {
    const detail = e.response?.data?.detail
    if (typeof detail === 'object') {
      ElMessage.error(detail.message || 'AI分析失败')
    } else {
      ElMessage.error(detail || 'AI分析失败')
    }
  } finally {
    analyzing.value = false
  }
}

const applyKeyword = async (kw: any) => {
  kw._applying = true
  try {
    await http.post('/ai/apply/keyword', {
      text: kw.text,
      is_regex: kw.is_regex || false,
      category: kw.category || 'other',
      description: kw.reason || ''
    })
    kw.already_exists = true
    ElMessage.success(`关键词 "${kw.text}" 已采纳`)
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '采纳失败')
  } finally {
    kw._applying = false
  }
}

const applyBlacklist = async (bl: any) => {
  bl._applying = true
  try {
    await http.post('/ai/apply/blacklist', {
      uid: bl.uid,
      name: bl.name || '',
      reason: bl.reason || 'AI推荐拉黑'
    })
    bl.already_exists = true
    ElMessage.success(`用户 ${bl.name || bl.uid} 已加入黑名单`)
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '拉黑失败')
  } finally {
    bl._applying = false
  }
}

const batchApplyAll = async () => {
  if (!analysisResult.value) return

  const keywords = (analysisResult.value.keywords || [])
    .filter((k: any) => !k.already_exists)
    .map((k: any) => ({
      text: k.text,
      is_regex: k.is_regex || false,
      category: k.category || 'other',
      description: k.reason || ''
    }))

  const blacklist_uids = (analysisResult.value.blacklist_uids || [])
    .filter((b: any) => !b.already_exists)
    .map((b: any) => ({
      uid: b.uid,
      name: b.name || '',
      reason: b.reason || 'AI推荐拉黑'
    }))

  if (!keywords.length && !blacklist_uids.length) {
    ElMessage.info('没有新的推荐可以采纳')
    return
  }

  try {
    await ElMessageBox.confirm(
      `确定一键采纳全部推荐？\n将新增 ${keywords.length} 个关键词，拉黑 ${blacklist_uids.length} 个用户`,
      '批量采纳确认',
      { type: 'warning' }
    )
  } catch {
    return
  }

  batchApplying.value = true
  try {
    const { data } = await http.post('/ai/apply/batch', { keywords, blacklist_uids })
    ElMessage.success(data.message || '批量采纳成功')
    // 刷新状态
    for (const kw of (analysisResult.value.keywords || [])) {
      if (data.results?.keywords_added?.includes(kw.text)) kw.already_exists = true
    }
    for (const bl of (analysisResult.value.blacklist_uids || [])) {
      if (data.results?.blacklist_added?.includes(bl.uid)) bl.already_exists = true
    }
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '批量采纳失败')
  } finally {
    batchApplying.value = false
  }
}

// 分类映射
const getCategoryLabel = (cat: string) => {
  const map: Record<string, string> = {
    spam: '垃圾广告', abuse: '人身攻击', political: '涉政',
    porn: '色情低俗', violence: '暴力', gambling: '赌博诈骗', other: '其他'
  }
  return map[cat] || cat
}
const getCategoryType = (cat: string) => {
  const map: Record<string, string> = {
    spam: 'warning', abuse: 'danger', political: 'danger',
    porn: 'danger', violence: 'danger', gambling: 'danger', other: 'info'
  }
  return map[cat] || 'info'
}
const getSeverityLabel = (s: string) => ({ high: '严重违规', medium: '多次违规', low: '轻微违规' }[s] || s)
const getSeverityType = (s: string) => ({ high: 'danger', medium: 'warning', low: 'info' }[s] || 'info')

onMounted(() => {
  fetchAiStatus()
  fetchTargets()
})
</script>

<style scoped lang="scss">
.ai-analysis-page {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .form-item {
    label {
      display: block;
      font-size: 13px;
      color: #606266;
      margin-bottom: 6px;
    }
  }

  .recommendation-card {
    border: 1px solid #e4e7ed;
    border-radius: 8px;
    padding: 14px;
    margin-bottom: 12px;
    background: #fafafa;
    transition: border-color 0.2s;

    &:hover {
      border-color: #409eff;
    }

    .rec-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;

      .rec-title {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 4px;

        .keyword-text {
          background: #ecf5ff;
          color: #409eff;
          padding: 2px 8px;
          border-radius: 4px;
          font-size: 14px;
          font-weight: bold;
        }
      }
    }

    .rec-reason {
      font-size: 13px;
      color: #606266;
      line-height: 1.6;
      margin-bottom: 8px;
    }

    .rec-hit-rate {
      margin-bottom: 8px;
    }
  }

  .evidence-item {
    background: white;
    border: 1px solid #f0f0f0;
    border-radius: 6px;
    padding: 10px;
    margin-bottom: 8px;

    .ev-author {
      font-weight: bold;
      font-size: 13px;
      color: #303133;
      margin-bottom: 4px;
    }

    .ev-content {
      font-size: 13px;
      color: #606266;
      background: #f5f7fa;
      padding: 6px 10px;
      border-radius: 4px;
      margin-bottom: 6px;
      word-break: break-all;
    }

    .ev-time {
      font-size: 12px;
      color: #909399;
      margin-bottom: 4px;
    }
  }

  .not-rec-item {
    padding: 8px 0;
    border-bottom: 1px solid #f0f0f0;
    font-size: 13px;
    color: #606266;

    &:last-child {
      border-bottom: none;
    }
  }

  .empty-tip {
    text-align: center;
    color: #909399;
    padding: 30px;
    font-size: 14px;
  }
}

</style>
