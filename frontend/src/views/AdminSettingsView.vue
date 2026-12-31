<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Save, Trash2, Globe } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const form = ref({
  site_title: 'NAS 统一消息通知中心',
  global_proxy_url: '',
  log_retention_days: 30,
  log_retention_max_count: 10000,
})
const saving = ref(false)
const cleaning = ref(false)
const notice = ref('')

async function loadSettings() {
  const data = await apiRequest<any>('/api/v1/admin/settings')
  form.value = {
    site_title: data.site_title,
    global_proxy_url: data.global_proxy_url || '',
    log_retention_days: data.log_retention_days,
    log_retention_max_count: data.log_retention_max_count,
  }
}

async function saveSettings() {
  saving.value = true
  notice.value = ''
  try {
    await apiRequest('/api/v1/admin/settings', { method: 'PUT', body: form.value })
    await auth.loadSystemStatus(true)
    notice.value = '系统设置已保存'
    await loadSettings()
  } finally {
    saving.value = false
  }
}

async function triggerCleanup() {
  cleaning.value = true
  notice.value = ''
  try {
    const res = await apiRequest<{ total_deleted: number }>('/api/v1/admin/logs/cleanup', { method: 'POST' })
    notice.value = `日志清理完成，共移除 ${res.total_deleted} 条过期/超限记录`
  } finally {
    cleaning.value = false
  }
}

onMounted(loadSettings)
</script>

<template>
  <div class="space-y-6 max-w-2xl">
    <div>
      <h1 class="text-2xl font-bold text-slate-900">系统与代理设置</h1>
      <p class="text-sm text-slate-500 mt-0.5">配置全局 HTTP/SOCKS5 代理（供 Telegram/Discord/Slack 等渠道继承）与 SQLite 日志留存策略</p>
    </div>

    <div v-if="notice" class="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800">
      {{ notice }}
    </div>

    <div class="card p-6 space-y-5">
      <div>
        <label class="block text-sm font-medium text-slate-700 mb-1">站点显示名称</label>
        <input v-model="form.site_title" class="input-base" />
      </div>

      <div>
        <label class="block text-sm font-medium text-slate-700 mb-1 flex items-center gap-1.5">
          <Globe class="w-4 h-4 text-indigo-600" />
          全局出站代理地址 (HTTP / SOCKS5)
        </label>
        <input
          v-model="form.global_proxy_url"
          class="input-base"
          placeholder="例如 http://192.168.1.2:7890 或 socks5://user:pass@host:1080（留空清空全局代理）"
        />
        <p class="text-xs text-slate-500 mt-1">渠道默认继承此代理；也可在单个渠道中设置为“强制直连”或指定“独立代理”。密钥加密存储。</p>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-slate-100">
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">日志保留天数</label>
          <input v-model.number="form.log_retention_days" type="number" min="1" class="input-base" />
        </div>
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-1">最大保留消息条数</label>
          <input v-model.number="form.log_retention_max_count" type="number" min="100" class="input-base" />
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-100">
        <button class="btn-secondary" :disabled="cleaning" @click="triggerCleanup">
          <Trash2 class="w-4 h-4" />
          {{ cleaning ? '清理中...' : '立即清理过期日志' }}
        </button>
        <button class="btn-primary" :disabled="saving" @click="saveSettings">
          <Save class="w-4 h-4" />
          {{ saving ? '保存中...' : '保存设置' }}
        </button>
      </div>
    </div>
  </div>
</template>
