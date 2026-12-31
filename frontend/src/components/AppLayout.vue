<script setup lang="ts">
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  Bell,
  Zap,
  LayoutDashboard,
  Send,
  Webhook,
  Plug,
  GitBranch,
  FlaskConical,
  ScrollText,
  KeyRound,
  Users,
  Settings,
  LogOut,
  Menu,
  X,
  Lock,
} from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'
import { apiRequest } from '@/api/client'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const mobileOpen = ref(false)
const pwdModal = ref(false)
const oldPassword = ref('')
const newPassword = ref('')
const pwdMsg = ref('')
const pwdErr = ref('')
const savingPwd = ref(false)

const navItems = [
  { name: 'quick-send', label: '快速配置与发送', to: '/quick-send', icon: Zap },
  { name: 'dashboard', label: '概览仪表盘', to: '/', icon: LayoutDashboard },
  { name: 'channels', label: '推送渠道', to: '/channels', icon: Send },
  { name: 'endpoints', label: '入站端点与调试', to: '/endpoints', icon: Webhook },
  { name: 'integrations', label: '应用接入中心', to: '/integrations', icon: Plug },
  { name: 'rules', label: '路由规则', to: '/rules', icon: GitBranch },
  { name: 'tester', label: '发送测试台', to: '/tester', icon: FlaskConical },
  { name: 'logs', label: '推送记录', to: '/logs', icon: ScrollText },
  { name: 'tokens', label: 'API 密钥', to: '/tokens', icon: KeyRound },
]

const adminItems = [
  { name: 'admin-users', label: '用户管理', to: '/admin/users', icon: Users },
  { name: 'admin-settings', label: '系统与代理设置', to: '/admin/settings', icon: Settings },
]

function handleLogout() {
  auth.logout()
  router.push('/login')
}

async function submitPasswordChange() {
  pwdErr.value = ''
  pwdMsg.value = ''
  savingPwd.value = true
  try {
    await apiRequest('/api/v1/auth/password', {
      method: 'PUT',
      body: { old_password: oldPassword.value, new_password: newPassword.value },
    })
    pwdMsg.value = '密码已更新'
    oldPassword.value = ''
    newPassword.value = ''
    setTimeout(() => {
      pwdModal.value = false
      pwdMsg.value = ''
    }, 900)
  } catch (e: any) {
    pwdErr.value = e.message || '修改失败'
  } finally {
    savingPwd.value = false
  }
}
</script>

<template>
  <div class="min-h-screen flex bg-slate-50">
    <!-- Desktop Sidebar -->
    <aside class="hidden lg:flex lg:w-64 lg:flex-col bg-slate-900 text-slate-200 shrink-0">
      <div class="h-16 flex items-center gap-2.5 px-5 border-b border-slate-800">
        <div class="w-8 h-8 rounded-lg bg-indigo-500 flex items-center justify-center text-white">
          <Bell class="w-5 h-5" />
        </div>
        <div class="min-w-0">
          <div class="font-semibold text-white truncate text-sm">{{ auth.siteTitle }}</div>
          <div class="text-xs text-slate-400">v{{ auth.version }}</div>
        </div>
      </div>

      <nav class="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        <RouterLink
          v-for="item in navItems"
          :key="item.name"
          :to="item.to"
          class="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition"
          :class="
            route.name === item.name
              ? 'bg-indigo-600 text-white shadow-sm'
              : 'text-slate-300 hover:bg-slate-800 hover:text-white'
          "
        >
          <component :is="item.icon" class="w-4 h-4 shrink-0" />
          {{ item.label }}
        </RouterLink>

        <template v-if="auth.isAdmin">
          <div class="pt-4 pb-1 px-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
            管理员
          </div>
          <RouterLink
            v-for="item in adminItems"
            :key="item.name"
            :to="item.to"
            class="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition"
            :class="
              route.name === item.name
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-300 hover:bg-slate-800 hover:text-white'
            "
          >
            <component :is="item.icon" class="w-4 h-4 shrink-0" />
            {{ item.label }}
          </RouterLink>
        </template>
      </nav>

      <div class="p-3 border-t border-slate-800 flex items-center justify-between gap-2">
        <div class="min-w-0">
          <div class="text-sm font-medium text-white truncate">{{ auth.user?.username }}</div>
          <div class="text-xs text-slate-400">{{ auth.isAdmin ? '管理员' : '普通用户' }}</div>
        </div>
        <div class="flex items-center gap-1">
          <button
            class="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
            title="修改密码"
            @click="pwdModal = true"
          >
            <Lock class="w-4 h-4" />
          </button>
          <button
            class="p-2 rounded-lg text-slate-400 hover:text-red-400 hover:bg-slate-800"
            title="退出登录"
            @click="handleLogout"
          >
            <LogOut class="w-4 h-4" />
          </button>
        </div>
      </div>
    </aside>

    <!-- Mobile Drawer -->
    <div v-if="mobileOpen" class="fixed inset-0 z-50 lg:hidden flex">
      <div class="fixed inset-0 bg-slate-900/60" @click="mobileOpen = false" />
      <aside class="relative w-64 max-w-[80vw] bg-slate-900 text-slate-200 flex flex-col z-10">
        <div class="h-14 flex items-center justify-between px-4 border-b border-slate-800">
          <span class="font-semibold text-white text-sm">{{ auth.siteTitle }}</span>
          <button class="p-1 text-slate-400 hover:text-white" @click="mobileOpen = false">
            <X class="w-5 h-5" />
          </button>
        </div>
        <nav class="flex-1 p-3 space-y-1">
          <RouterLink
            v-for="item in navItems"
            :key="item.name"
            :to="item.to"
            class="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium"
            :class="route.name === item.name ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'"
            @click="mobileOpen = false"
          >
            <component :is="item.icon" class="w-4 h-4" />
            {{ item.label }}
          </RouterLink>
          <template v-if="auth.isAdmin">
            <div class="pt-3 pb-1 px-3 text-xs font-semibold text-slate-500">管理员</div>
            <RouterLink
              v-for="item in adminItems"
              :key="item.name"
              :to="item.to"
              class="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium"
              :class="route.name === item.name ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'"
              @click="mobileOpen = false"
            >
              <component :is="item.icon" class="w-4 h-4" />
              {{ item.label }}
            </RouterLink>
          </template>
        </nav>
        <div class="p-3 border-t border-slate-800 flex items-center justify-between">
          <span class="text-sm text-white">{{ auth.user?.username }}</span>
          <button class="text-xs text-red-400" @click="handleLogout">退出</button>
        </div>
      </aside>
    </div>

    <!-- Main Content -->
    <div class="flex-1 flex flex-col min-w-0">
      <header class="lg:hidden h-14 bg-white border-b border-slate-200 px-4 flex items-center justify-between">
        <button class="p-1.5 rounded-lg text-slate-700 hover:bg-slate-100" @click="mobileOpen = true">
          <Menu class="w-5 h-5" />
        </button>
        <span class="font-semibold text-slate-900 text-sm">{{ auth.siteTitle }}</span>
        <span class="w-8" />
      </header>

      <main class="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
        <RouterView />
      </main>
    </div>

    <!-- Change Password Modal -->
    <div v-if="pwdModal" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div class="card w-full max-w-sm p-6 space-y-4">
        <div class="flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">修改登录密码</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="pwdModal = false">
            <X class="w-4 h-4" />
          </button>
        </div>
        <div v-if="pwdErr" class="rounded-lg bg-red-50 text-red-700 px-3 py-2 text-sm">{{ pwdErr }}</div>
        <div v-if="pwdMsg" class="rounded-lg bg-emerald-50 text-emerald-700 px-3 py-2 text-sm">{{ pwdMsg }}</div>
        <div class="space-y-3">
          <div>
            <label class="block text-xs font-medium text-slate-600 mb-1">当前密码</label>
            <input v-model="oldPassword" type="password" class="input-base" />
          </div>
          <div>
            <label class="block text-xs font-medium text-slate-600 mb-1">新密码（至少 6 位）</label>
            <input v-model="newPassword" type="password" class="input-base" />
          </div>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button class="btn-secondary" @click="pwdModal = false">取消</button>
          <button class="btn-primary" :disabled="savingPwd" @click="submitPasswordChange">
            {{ savingPwd ? '保存中...' : '确认修改' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
