<script setup lang="ts">
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { Bell, LogIn } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)

async function handleLogin() {
  error.value = ''
  loading.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.push(redirect)
  } catch (e: any) {
    error.value = e.message || '登录失败'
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
        <h1 class="text-xl font-bold text-slate-900">{{ auth.siteTitle }}</h1>
        <p class="text-sm text-slate-500">请使用管理员或已分配的个人账号登录</p>
      </div>

      <div v-if="error" class="rounded-lg bg-red-50 border border-red-200 px-3.5 py-2.5 text-sm text-red-700">
        {{ error }}
      </div>

      <form class="space-y-4" @submit.prevent="handleLogin">
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">用户名</label>
          <input v-model="username" type="text" required autocomplete="username" class="input-base" placeholder="请输入用户名" />
        </div>
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">密码</label>
          <input v-model="password" type="password" required autocomplete="current-password" class="input-base" placeholder="请输入密码" />
        </div>
        <button type="submit" class="btn-primary w-full py-2.5" :disabled="loading">
          <LogIn class="w-4 h-4" />
          {{ loading ? '登录中...' : '登录' }}
        </button>
      </form>
    </div>
  </div>
</template>
