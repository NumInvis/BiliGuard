import http from './http'

export const fetchDashboardStats = async () => {
  const { data } = await http.get('/monitor/stats')
  return data
}

export const fetchRecentMessages = async (limit: number = 5) => {
  const { data } = await http.get('/messages', { params: { limit } })
  return data.items || []
}

export const fetchTrendData = async (days: number = 7) => {
  const { data } = await http.get('/monitor/trend', { params: { days } })
  return data
}

export const fetchDistributionData = async () => {
  const { data } = await http.get('/monitor/distribution')
  return data
}
