/**
 * 统一 HTTP 请求封装
 * 添加请求/响应拦截器，统一处理错误和认证
 *
 * 改进点（P1修复）：
 * 1. 401 跳转防抖 — 并发多个请求同时 401 时只触发一次重定向
 * 2. 超时拆分 — 默认 15s，上传/长任务场景可通过 config.timeout 覆盖
 * 3. 422 字段校验错误详细提示
 */
import axios, { AxiosError } from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 401 防抖标志：避免多个并发请求同时触发重定向跳转
let isRedirecting = false

// 请求拦截器
http.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// 响应拦截器
http.interceptors.response.use(
  (response) => response,
  (error: AxiosError<{ detail: string | { msg: string; loc: string[] }[] }>) => {
    if (!error.response) {
      ElMessage.error('网络连接失败，请检查后端服务是否运行')
      return Promise.reject(error)
    }

    const { status, data } = error.response

    if (status === 401) {
      if (!isRedirecting) {
        isRedirecting = true
        localStorage.removeItem('token')
        // 使用 replace 避免 back 键回到受保护页面
        window.location.replace('/login')
        // 短暂防抖窗口后重置（以便重新登录后可再次跳转）
        setTimeout(() => { isRedirecting = false }, 3000)
      }
      return Promise.reject(error)
    }

    if (status === 409) {
      // 冲突错误不弹出全局提示，由调用方处理
      return Promise.reject(error)
    }

    if (status === 422) {
      // Pydantic 字段校验失败 — 提取第一条错误信息
      const detail = data?.detail
      if (Array.isArray(detail) && detail.length > 0) {
        const first = detail[0]
        const field = first.loc?.slice(1).join('.') || '参数'
        ElMessage.error(`参数错误 [${field}]: ${first.msg}`)
      } else {
        ElMessage.error('请求参数不合法')
      }
      return Promise.reject(error)
    }

    if (status >= 500) {
      const msg = (data?.detail as string) || '服务器内部错误'
      ElMessage.error(`服务器错误: ${msg}`)
    }

    return Promise.reject(error)
  }
)

export default http
