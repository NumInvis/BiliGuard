import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'
import NProgress from 'nprogress'
import 'nprogress/nprogress.css'

// 直接导入组件，避免动态导入问题
import Login from '@/views/Login.vue'
import MainLayout from '@/layouts/MainLayout.vue'
import Dashboard from '@/views/Dashboard.vue'
import Accounts from '@/views/Accounts.vue'
import Targets from '@/views/Targets.vue'
import Messages from '@/views/Messages.vue'
import Keywords from '@/views/Keywords.vue'
import Blacklist from '@/views/Blacklist.vue'
import Reports from '@/views/Reports.vue'
import Settings from '@/views/Settings.vue'
import AiAnalysis from '@/views/AiAnalysis.vue'

NProgress.configure({ showSpinner: false })

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'Login',
      component: Login,
      meta: { public: true }
    },
    {
      path: '/',
      name: 'Layout',
      component: MainLayout,
      redirect: '/dashboard',
      children: [
        {
          path: '/dashboard',
          name: 'Dashboard',
          component: Dashboard,
          meta: { title: '仪表盘', icon: 'Odometer' }
        },
        {
          path: '/accounts',
          name: 'Accounts',
          component: Accounts,
          meta: { title: '账号管理', icon: 'User' }
        },
        {
          path: '/targets',
          name: 'Targets',
          component: Targets,
          meta: { title: '监控目标', icon: 'View' }
        },
        {
          path: '/messages',
          name: 'Messages',
          component: Messages,
          meta: { title: '消息监控', icon: 'ChatDotRound' }
        },
        {
          path: '/keywords',
          name: 'Keywords',
          component: Keywords,
          meta: { title: '关键词', icon: 'Collection' }
        },
        {
          path: '/blacklist',
          name: 'Blacklist',
          component: Blacklist,
          meta: { title: '黑名单', icon: 'WarnTriangleFilled' }
        },
        {
          path: '/reports',
          name: 'Reports',
          component: Reports,
          meta: { title: '举报记录', icon: 'Document' }
        },
        {
          path: '/settings',
          name: 'Settings',
          component: Settings,
          meta: { title: '系统设置', icon: 'Setting' }
        },
        {
          path: '/ai-analysis',
          name: 'AiAnalysis',
          component: AiAnalysis,
          meta: { title: 'AI智能分析', icon: 'MagicStick' }
        }
      ]
    }
  ]
})

// 路由守卫 - 本系统为本地管理工具，无需严格认证
// 使用简单的本地token检查，admin/admin 即可登录
router.beforeEach((to, from, next) => {
  NProgress.start()
  
  const userStore = useUserStore()
  
  if (!to.meta.public && !userStore.token) {
    next('/login')
  } else if (to.path === '/login' && userStore.token) {
    next('/')
  } else {
    next()
  }
})

router.afterEach(() => {
  NProgress.done()
})

// 导航报错时也确保 NProgress 关闭，否则进度条永远卡住
router.onError(() => {
  NProgress.done()
})

export default router
