import http from './http'

export const fetchMonitorStatus = async () => {
  const { data } = await http.get('/monitor/status')
  return data
}

export const startMonitor = async () => {
  const { data } = await http.post('/monitor/start')
  return data
}

export const stopMonitor = async () => {
  const { data } = await http.post('/monitor/stop')
  return data
}
