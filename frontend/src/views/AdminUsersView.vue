<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Plus, Trash2, Shield, User as UserIcon, X } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import type { User } from '@/types'

const auth = useAuthStore()
const users = ref<User[]>([])
const modalOpen = ref(false)
const form = ref({ username: '', password: '', role: 'user' as 'admin' | 'user' })
const err = ref('')
const saving = ref(false)

async function loadUsers() {
  users.value = await apiRequest<User[]>('/api/v1/admin/users')
}

async function createUser() {
  err.value = ''
  saving.value = true
  try {
    await apiRequest('/api/v1/admin/users', { method: 'POST', body: form.value })
    modalOpen.value = false
    form.value = { username: '', password: '', role: 'user' }
    await loadUsers()
  } catch (e: any) {
    err.value = e.message || '创建失败'
  } finally {
    saving.value = false
  }
}

async function toggleActive(u: User) {
  await apiRequest(`/api/v1/admin/users/${u.id}`, {
    method: 'PUT',
    body: { is_active: !u.is_active },
  })
  await loadUsers()
}

async function resetPassword(u: User) {
  const pwd = prompt(`为用户「${u.username}」设置新密码（至少 6 位）：`)
  if (!pwd || pwd.length < 6) return
  await apiRequest(`/api/v1/admin/users/${u.id}`, {
    method: 'PUT',
    body: { password: pwd },
  })
  alert('密码已重置')
}

async function removeUser(u: User) {
  if (!confirm(`确定删除用户「${u.username}」及其所有私有配置和日志吗？`)) return
  await apiRequest(`/api/v1/admin/users/${u.id}`, { method: 'DELETE' })
  await loadUsers()
}

onMounted(loadUsers)
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">用户管理</h1>
        <p class="text-sm text-slate-500 mt-0.5">系统关闭开放注册，仅管理员可创建、启停及重置成员账号</p>
      </div>
      <button class="btn-primary" @click="modalOpen = true">
        <Plus class="w-4 h-4" />
        新建用户
      </button>
    </div>

    <div class="card overflow-hidden">
      <table class="w-full text-sm text-left">
        <thead class="bg-slate-50 text-xs text-slate-500 uppercase border-b border-slate-200">
          <tr>
            <th class="px-4 py-3">用户名</th>
            <th class="px-4 py-3">角色</th>
            <th class="px-4 py-3">状态</th>
            <th class="px-4 py-3">创建时间</th>
            <th class="px-4 py-3 text-right">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr v-for="u in users" :key="u.id">
            <td class="px-4 py-3 font-medium text-slate-900 flex items-center gap-2">
              <Shield v-if="u.role === 'admin'" class="w-4 h-4 text-indigo-600" />
              <UserIcon v-else class="w-4 h-4 text-slate-400" />
              {{ u.username }}
              <span v-if="u.id === auth.user?.id" class="text-[11px] rounded bg-indigo-50 text-indigo-600 px-1.5 py-0.5">当前</span>
            </td>
            <td class="px-4 py-3 text-xs">{{ u.role === 'admin' ? '管理员' : '普通用户' }}</td>
            <td class="px-4 py-3">
              <span
                class="rounded-full px-2 py-0.5 text-xs font-medium"
                :class="u.is_active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-400'"
              >
                {{ u.is_active ? '正常' : '已禁用' }}
              </span>
            </td>
            <td class="px-4 py-3 text-xs text-slate-500">{{ new Date(u.created_at).toLocaleString('zh-CN') }}</td>
            <td class="px-4 py-3 text-right space-x-2">
              <button class="btn-secondary !px-2.5 !py-1 text-xs" @click="resetPassword(u)">改密</button>
              <button
                v-if="u.id !== auth.user?.id"
                class="btn-secondary !px-2.5 !py-1 text-xs"
                @click="toggleActive(u)"
              >
                {{ u.is_active ? '禁用' : '启用' }}
              </button>
              <button
                v-if="u.id !== auth.user?.id"
                class="btn-danger !px-2.5 !py-1 text-xs"
                @click="removeUser(u)"
              >
                <Trash2 class="w-3.5 h-3.5" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div class="card w-full max-w-md p-6 space-y-4">
        <div class="flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">新建系统用户</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="modalOpen = false"><X class="w-4 h-4" /></button>
        </div>
        <div v-if="err" class="rounded-lg bg-red-50 text-red-700 px-3 py-2 text-sm">{{ err }}</div>
        <div class="space-y-3">
          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">用户名 *</label>
            <input v-model="form.username" class="input-base" />
          </div>
          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">初始密码（至少 6 位）*</label>
            <input v-model="form.password" type="password" class="input-base" />
          </div>
          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">角色</label>
            <select v-model="form.role" class="input-base">
              <option value="user">普通用户（管理个人渠道/规则/日志）</option>
              <option value="admin">管理员（含全局代理、用户与公共渠道管理）</option>
            </select>
          </div>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button class="btn-secondary" @click="modalOpen = false">取消</button>
          <button class="btn-primary" :disabled="saving" @click="createUser">{{ saving ? '创建中...' : '创建' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>
