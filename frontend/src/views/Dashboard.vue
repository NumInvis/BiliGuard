<template>
  <div class="dashboard">
    <!-- 统计卡片 -->
    <el-row :gutter="20" class="stat-cards">
      <el-col :xs="24" :sm="12" :md="6" v-for="stat in statistics" :key="stat.title">
        <el-card class="stat-card" :body-style="{ padding: '20px' }">
          <div class="stat-content">
            <div class="stat-icon" :style="{ background: stat.color }">
              <el-icon :size="24" color="#fff">
                <component :is="stat.icon" />
              </el-icon>
            </div>
            <div class="stat-info">
              <div class="stat-value">{{ stat.value }}</div>
              <div class="stat-title">{{ stat.title }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="20" class="chart-row">
      <el-col :xs="24" :lg="16">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <span>举报趋势</span>
              <el-radio-group v-model="trendPeriod" size="small">
                <el-radio-button label="day">今日</el-radio-button>
                <el-radio-button label="week">本周</el-radio-button>
                <el-radio-button label="month">本月</el-radio-button>
              </el-radio-group>
            </div>
          </template>
          <div ref="trendChartRef" class="chart-container"></div>
        </el-card>
      </el-col>
      
      <el-col :xs="24" :lg="8">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <span>命中分布</span>
            </div>
          </template>
          <div ref="pieChartRef" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 实时监控和快捷操作 -->
    <el-row :gutter="20" class="bottom-row">
      <el-col :xs="24" :lg="12">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>实时监控</span>
              <el-tag :type="monitorStore.isRunning ? 'success' : 'info'">
                {{ monitorStore.isRunning ? '运行中' : '已停止' }}
              </el-tag>
            </div>
          </template>
          
          <div class="monitor-status">
            <div class="status-item">
              <span class="label">监控目标</span>
              <span class="value">{{ stats.activeTargets }} 个</span>
            </div>
            <div class="status-item">
              <span class="label">在线账号</span>
              <span class="value">{{ stats.activeAccounts }} 个</span>
            </div>
            <div class="status-item">
              <span class="label">已处理评论</span>
              <span class="value">{{ stats.totalComments }} 条</span>
            </div>
            <div class="status-item">
              <span class="label">成功举报</span>
              <span class="value">{{ stats.successReports }} 次</span>
            </div>
          </div>
          
          <div class="monitor-actions">
            <el-button
              :type="monitorStore.isRunning ? 'danger' : 'primary'"
              size="large"
              @click="toggleMonitor"
              :loading="monitorStore.loading"
            >
              <el-icon><component :is="monitorStore.isRunning ? 'VideoPause' : 'VideoPlay'" /></el-icon>
              {{ monitorStore.isRunning ? '停止监控' : '启动监控' }}
            </el-button>
          </div>
        </el-card>
      </el-col>
      
      <el-col :xs="24" :lg="12">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>最近命中</span>
              <el-button text @click="$router.push('/messages')">查看全部</el-button>
            </div>
          </template>
          
          <el-timeline>
            <el-timeline-item
              v-for="msg in recentMessages"
              :key="msg.id"
              :type="msg.isBlacklisted ? 'danger' : 'warning'"
              :timestamp="formatTime(msg.created_at)"
            >
              <div class="message-item">
                <div class="message-header">
                  <el-tag size="small" :type="msg.isBlacklisted ? 'danger' : 'warning'">
                    {{ msg.isBlacklisted ? '黑名单' : '关键词' }}
                  </el-tag>
                  <span class="author">{{ msg.author_name }}</span>
                </div>
                <div class="message-content">{{ msg.content }}</div>
                <div class="message-source">来源: {{ msg.source_title || msg.source_id }}</div>
              </div>
            </el-timeline-item>
          </el-timeline>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import * as echarts from 'echarts'
import dayjs from 'dayjs'
import { useMonitorStore } from '@/stores/monitor'
import { fetchDashboardStats, fetchRecentMessages, fetchTrendData, fetchDistributionData } from '@/api/dashboard'

const monitorStore = useMonitorStore()
const trendPeriod = ref('week')
const trendChartRef = ref<HTMLElement>()
const pieChartRef = ref<HTMLElement>()
let trendChart: echarts.ECharts | null = null
let pieChart: echarts.ECharts | null = null

const stats = ref({
  activeTargets: 0,
  activeAccounts: 0,
  totalComments: 0,
  successReports: 0,
  matchedMessages: 0,
  blacklistMessages: 0
})

const recentMessages = ref<any[]>([])
const trendData = ref<{date: string, count: number}[]>([])
const distributionData = ref<{name: string, value: number}[]>([])

const statistics = computed(() => [
  {
    title: '监控目标',
    value: stats.value.activeTargets,
    icon: 'View',
    color: '#409EFF'
  },
  {
    title: '在线账号',
    value: stats.value.activeAccounts,
    icon: 'User',
    color: '#67C23A'
  },
  {
    title: '关键词命中',
    value: stats.value.matchedMessages,
    icon: 'DocumentChecked',
    color: '#E6A23C'
  },
  {
    title: '黑名单命中',
    value: stats.value.blacklistMessages,
    icon: 'Bell',
    color: '#F56C6C'
  }
])

const formatTime = (time: string) => {
  return dayjs(time).format('MM-DD HH:mm')
}

const getDaysFromPeriod = (period: string) => {
  switch (period) {
    case 'day': return 1
    case 'week': return 7
    case 'month': return 30
    default: return 7
  }
}

const updateTrendChart = () => {
  if (!trendChart || trendData.value.length === 0) return
  
  const dates = trendData.value.map(item => item.date)
  const counts = trendData.value.map(item => item.count)
  
  trendChart.setOption({
    tooltip: { trigger: 'axis' },
    xAxis: {
      type: 'category',
      data: dates
    },
    yAxis: { type: 'value' },
    series: [{
      name: '命中数',
      type: 'line',
      smooth: true,
      data: counts,
      areaStyle: {
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: 'rgba(64, 158, 255, 0.3)' },
          { offset: 1, color: 'rgba(64, 158, 255, 0.05)' }
        ])
      },
      lineStyle: { color: '#409EFF' },
      itemStyle: { color: '#409EFF' }
    }]
  })
}

const updatePieChart = () => {
  if (!pieChart || distributionData.value.length === 0) return
  
  const colors: Record<string, string> = {
    '关键词命中': '#E6A23C',
    '黑名单命中': '#F56C6C',
    '其他': '#909399'
  }
  
  pieChart.setOption({
    tooltip: { trigger: 'item' },
    legend: { bottom: '5%' },
    series: [{
      type: 'pie',
      radius: ['40%', '70%'],
      avoidLabelOverlap: false,
      itemStyle: {
        borderRadius: 10,
        borderColor: '#fff',
        borderWidth: 2
      },
      label: { show: false },
      data: distributionData.value.map(item => ({
        value: item.value,
        name: item.name,
        itemStyle: { color: colors[item.name] || '#409EFF' }
      }))
    }]
  })
}

const initCharts = () => {
  if (trendChartRef.value) {
    trendChart = echarts.init(trendChartRef.value)
    updateTrendChart()
  }
  
  if (pieChartRef.value) {
    pieChart = echarts.init(pieChartRef.value)
    updatePieChart()
  }
}

watch(trendData, updateTrendChart)
watch(distributionData, updatePieChart)
watch(trendPeriod, async () => {
  try {
    const days = getDaysFromPeriod(trendPeriod.value)
    trendData.value = await fetchTrendData(days)
  } catch (error) {
    ElMessage.error('加载趋势数据失败')
    console.error('fetchTrendData error:', error)
  }
})

const toggleMonitor = async () => {
  try {
    if (monitorStore.isRunning) {
      await monitorStore.stop()
      ElMessage.success('监控已停止')
    } else {
      await monitorStore.start()
      ElMessage.success('监控已启动')
    }
  } catch (error) {
    ElMessage.error('操作失败')
  }
}

const loadData = async () => {
  try {
    const [statsRes, messagesRes, trendRes, distRes] = await Promise.all([
      fetchDashboardStats(),
      fetchRecentMessages(5),
      fetchTrendData(getDaysFromPeriod(trendPeriod.value)),
      fetchDistributionData()
    ])
    stats.value = statsRes
    recentMessages.value = messagesRes
    trendData.value = trendRes
    distributionData.value = distRes
  } catch (error) {
    console.error('Failed to load dashboard data:', error)
    ElMessage.error('加载仪表盘数据失败')
  }
}

const handleResize = () => {
  trendChart?.resize()
  pieChart?.resize()
}

onMounted(() => {
  initCharts()
  loadData()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  trendChart?.dispose()
  pieChart?.dispose()
})
</script>

<style scoped lang="scss">
.dashboard {
  .stat-cards {
    margin-bottom: 20px;
    
    .stat-card {
      .stat-content {
        display: flex;
        align-items: center;
        
        .stat-icon {
          width: 60px;
          height: 60px;
          border-radius: 8px;
          display: flex;
          align-items: center;
          justify-content: center;
          margin-right: 15px;
        }
        
        .stat-info {
          .stat-value {
            font-size: 28px;
            font-weight: bold;
            color: #303133;
          }
          
          .stat-title {
            font-size: 14px;
            color: #909399;
            margin-top: 5px;
          }
        }
      }
    }
  }
  
  .chart-row {
    margin-bottom: 20px;
    
    .chart-card {
      .card-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
      }
      
      .chart-container {
        height: 300px;
      }
    }
  }
  
  .bottom-row {
    .monitor-status {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 15px;
      margin-bottom: 20px;
      
      .status-item {
        display: flex;
        justify-content: space-between;
        padding: 10px;
        background: #f5f7fa;
        border-radius: 4px;
        
        .label {
          color: #606266;
        }
        
        .value {
          font-weight: bold;
          color: #303133;
        }
      }
    }
    
    .monitor-actions {
      text-align: center;
      padding: 20px 0;
    }
    
    .message-item {
      .message-header {
        display: flex;
        align-items: center;
        gap: 10px;
        margin-bottom: 5px;
        
        .author {
          font-weight: bold;
          color: #303133;
        }
      }
      
      .message-content {
        color: #606266;
        font-size: 14px;
        margin-bottom: 5px;
        word-break: break-all;
      }
      
      .message-source {
        font-size: 12px;
        color: #909399;
      }
    }
  }
}
</style>
