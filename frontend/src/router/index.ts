import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/setup',
      name: 'setup',
      component: () => import('@/views/SetupView.vue'),
      meta: { public: true },
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      component: () => import('@/components/AppLayout.vue'),
      children: [
        { path: '', name: 'dashboard', component: () => import('@/views/DashboardView.vue') },
        { path: 'quick-send', name: 'quick-send', component: () => import('@/views/QuickSendView.vue') },
        { path: 'channels', name: 'channels', component: () => import('@/views/ChannelsView.vue') },
        { path: 'endpoints', name: 'endpoints', component: () => import('@/views/EndpointsView.vue') },
        { path: 'integrations', name: 'integrations', component: () => import('@/views/IntegrationsView.vue') },
        { path: 'rules', name: 'rules', component: () => import('@/views/RulesView.vue') },
        { path: 'tester', name: 'tester', component: () => import('@/views/TesterView.vue') },
        { path: 'logs', name: 'logs', component: () => import('@/views/LogsView.vue') },
        { path: 'tokens', name: 'tokens', component: () => import('@/views/TokensView.vue') },
        {
          path: 'admin/users',
          name: 'admin-users',
          component: () => import('@/views/AdminUsersView.vue'),
          meta: { adminOnly: true },
        },
        {
          path: 'admin/settings',
          name: 'admin-settings',
          component: () => import('@/views/AdminSettingsView.vue'),
          meta: { adminOnly: true },
        },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.statusLoaded) {
    try {
      await auth.loadSystemStatus()
    } catch {
      // ignore initial status fetch error
    }
  }

  if (auth.initialized === false) {
    if (to.name !== 'setup') return { name: 'setup' }
    return true
  }

  if (auth.initialized === true && to.name === 'setup') {
    return { name: 'login' }
  }

  if (!auth.user) {
    await auth.loadCurrentUser()
  }

  if (!to.meta.public && !auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (to.name === 'login' && auth.isAuthenticated) {
    return { name: 'dashboard' }
  }

  if (to.meta.adminOnly && !auth.isAdmin) {
    return { name: 'dashboard' }
  }

  return true
})

export default router
