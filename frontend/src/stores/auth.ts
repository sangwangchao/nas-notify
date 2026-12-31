import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { apiRequest, getStoredToken, setStoredToken } from '@/api/client'
import type { User } from '@/types'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const initialized = ref<boolean | null>(null)
  const siteTitle = ref('NAS 统一消息通知中心')
  const version = ref('0.1.0')
  const statusLoaded = ref(false)

  const isAuthenticated = computed(() => !!user.value)
  const isAdmin = computed(() => user.value?.role === 'admin')

  async function loadSystemStatus(force = false) {
    if (statusLoaded.value && !force) return
    const data = await apiRequest<{ initialized: boolean; version: string; site_title: string }>(
      '/api/v1/system/status',
      { auth: false }
    )
    initialized.value = data.initialized
    version.value = data.version
    siteTitle.value = data.site_title
    statusLoaded.value = true
  }

  async function loadCurrentUser() {
    if (!getStoredToken()) {
      user.value = null
      return null
    }
    try {
      user.value = await apiRequest<User>('/api/v1/auth/me')
      return user.value
    } catch {
      setStoredToken(null)
      user.value = null
      return null
    }
  }

  async function setupAdmin(username: string, password: string) {
    const res = await apiRequest<{ access_token: string; user: User }>('/api/v1/auth/setup', {
      method: 'POST',
      body: { username, password },
      auth: false,
    })
    setStoredToken(res.access_token)
    user.value = res.user
    initialized.value = true
    return res.user
  }

  async function login(username: string, password: string) {
    const res = await apiRequest<{ access_token: string; user: User }>('/api/v1/auth/login', {
      method: 'POST',
      body: { username, password },
      auth: false,
    })
    setStoredToken(res.access_token)
    user.value = res.user
    return res.user
  }

  function logout() {
    setStoredToken(null)
    user.value = null
  }

  return {
    user,
    initialized,
    siteTitle,
    version,
    statusLoaded,
    isAuthenticated,
    isAdmin,
    loadSystemStatus,
    loadCurrentUser,
    setupAdmin,
    login,
    logout,
  }
})
