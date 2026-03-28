import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchMonitorStatus, startMonitor as apiStart, stopMonitor as apiStop } from '@/api/monitor'

export const useMonitorStore = defineStore('monitor', () => {
  // State
  const isRunning = ref(false)
  const loading = ref(false)
  const stats = ref({
    cycles: 0,
    comments_fetched: 0,
    matches_found: 0,
    reports_sent: 0
  })
  
  // Actions
  const fetchStatus = async () => {
    try {
      const data = await fetchMonitorStatus()
      isRunning.value = data.running
      if (data.stats) {
        stats.value = data.stats
      }
    } catch (error) {
      console.error('Failed to fetch monitor status:', error)
    }
  }
  
  const start = async () => {
    loading.value = true
    try {
      await apiStart()
      isRunning.value = true
    } finally {
      loading.value = false
    }
  }
  
  const stop = async () => {
    loading.value = true
    try {
      await apiStop()
      isRunning.value = false
    } finally {
      loading.value = false
    }
  }
  
  return {
    isRunning,
    loading,
    stats,
    fetchStatus,
    start,
    stop
  }
})
