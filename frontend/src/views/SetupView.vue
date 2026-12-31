<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { Bell, ShieldCheck } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const username = ref('admin')
const password = ref('')
const confirmPassword = ref('')
const error = ref('')
const loading = ref(false)

async function handleSetup() {
  error.value = ''
  if (password.value.length < 6) {
    error.value = '密码长度至少为 6 位'
    return
  }
  if (password.value !== confirmPassword.value) {
    error.value = '两次输入的密码不一致'
    return
  }
  loading.value = true
  try {
    await auth.setupAdmin(username.value.trim(), password.value)
    router.push('/')
  } catch (e: any) {
    error.value = e.message || '初始化失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 p-4">
    <div class="w-full max-w-md rounded-2xl bg-white p-8 shadow-2xl space-y-6">
      <div class="text-center space-y-2">
        <div class="mx-auto w-12 h-12 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-lg">
          <Bell class="w-6 h-6" />
        </div>
        <h1 class="text-xl font-bold text-slate-900">初始化 NAS-Notify 通知中心</h1>
        <p class="text-sm text-slate-500">首次启动请创建系统管理员账号，完成后将自动关闭初始化入口。</p>
      </div>

      <div v-if="error" class="rounded-lg bg-red-50 border border-red-200 px-3.5 py-2.5 text-sm text-red-700">
        {{ error }}
      </div>

      <form class="space-y-4" @submit.prevent="handleSetup">
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">管理员用户名</label>
          <input v-model="username" type="text" required class="input-base" placeholder="admin" />
        </div>
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">管理员密码</label>
          <input v-model="password" type="password" required class="input-base" placeholder="至少 6 位" />
        </div>
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">确认密码</label>
          <input v-model="confirmPassword" type="password" required class="input-base" placeholder="再次输入密码" />
        </div>
        <button type="submit" class="btn-primary w-full py-2.5" :disabled="loading">
          <ShieldCheck class="w-4 h-4" />
          {{ loading ? '正在初始化...' : '创建管理员并进入系统' }}
        </button>
      </form>
    </div>
  </div>
</template>
