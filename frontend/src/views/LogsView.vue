<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RefreshCw, Search, RotateCcw, X, CheckCircle2, XCircle } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import type { MessageItem } from '@/types'

const items = ref<MessageItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const statusFilter = ref('')
const levelFilter = ref('')
const keyword = ref('')
const loading = ref(false)

const drawerOpen = ref(false)
const detail = ref<MessageItem | null>(null)
const loadingDetail = ref(false)
const resendingId = ref<string | null>(null)

async function loadMessages() {
  loading.value = true
  try {
    const params = new URLSearchParams({
      page: String(page.value),
      page_size: String(pageSize),
    })
    if (statusFilter.value) params.set('status', statusFilter.value)
    if (levelFilter.value) params.set('level', levelFilter.value)
    if (keyword.value.trim()) params.set('keyword', keyword.value.trim())
    const data = await apiRequest<{ total: number; items: MessageItem[] }>(`/api/v1/messages?${params.toString()}`)
    items.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

async function openDetail(id: number) {
  drawerOpen.value = true
  loadingDetail.value = true
  try {
    detail.value = await apiRequest<MessageItem>(`/api/v1/messages/${id}`)
  } finally {
    loadingDetail.value = false
  }
}

async function resendMessage(id: number) {
  resendingId.value = `msg-${id}`
  try {
    await apiRequest(`/api/v1/messages/${id}/resend`, { method: 'POST' })
    await loadMessages()
    if (detail.value?.id === id) {
      await openDetail(id)
    }
  } finally {
    resendingId.value = null
  }
}

async function resendLog(logId: number, msgId: number) {
  resendingId.value = `log-${logId}`
  try {
    await apiRequest(`/api/v1/logs/${logId}/resend`, { method: 'POST' })
    await openDetail(msgId)
    await loadMessages()
  } finally {
    resendingId.value = null
  }
}

function statusClass(s: string) {
  if (s === 'success') return 'bg-emerald-50 text-emerald-700'
  if (s === 'failed') return 'bg-rose-50 text-rose-700'
  if (s === 'partial') return 'bg-amber-50 text-amber-700'
  if (s === 'no_route') return 'bg-slate-100 text-slate-600'
  return 'bg-indigo-50 text-indigo-700'
}

function statusLabel(s: string) {
  const map: Record<string, string> = {
    success: '成功',
    failed: '失败',
    partial: '部分成功',
    pending: '发送中',
    no_route: '未命中路由',
  }
  return map[s] || s
}

function formatTime(iso?: string | null) {
  if (!iso) return '-'
  return new Date(iso).toLocaleString('zh-CN')
}

onMounted(loadMessages)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">推送记录</h1>
        <p class="text-sm text-slate-500 mt-0.5">审计每条消息的解析内容、各渠道重试与主备故障转移详情，支持一键补发</p>
      </div>
      <button class="btn-secondary" :disabled="loading" @click="loadMessages">
        <RefreshCw class="w-4 h-4" :class="{ 'animate-spin': loading }" />
        刷新
      </button>
    </div>

    <!-- Filters -->
    <div class="card p-4 flex flex-wrap items-center gap-3">
      <div class="relative flex-1 min-w-[200px]">
        <Search class="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
        <input
          v-model="keyword"
          class="input-base pl-9"
          placeholder="搜索消息标题或正文..."
          @keyup.enter="page = 1; loadMessages()"
        />
      </div>
      <select v-model="statusFilter" class="input-base w-36" @change="page = 1; loadMessages()">
        <option value="">全部状态</option>
        <option value="success">成功</option>
        <option value="partial">部分成功</option>
        <option value="failed">失败</option>
        <option value="no_route">未命中路由</option>
      </select>
      <select v-model="levelFilter" class="input-base w-36" @change="page = 1; loadMessages()">
        <option value="">全部级别</option>
        <option value="info">info</option>
        <option value="warning">warning</option>
        <option value="error">error</option>
        <option value="critical">critical</option>
      </select>
      <button class="btn-primary" @click="page = 1; loadMessages()">查询</button>
    </div>

    <!-- Table -->
    <div class="card overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="bg-slate-50 text-xs text-slate-500 uppercase border-b border-slate-200">
            <tr>
              <th class="px-4 py-3">时间</th>
              <th class="px-4 py-3">标题与内容</th>
              <th class="px-4 py-3">来源 / 级别</th>
              <th class="px-4 py-3">状态</th>
              <th class="px-4 py-3 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100">
            <tr v-if="items.length === 0">
              <td colspan="5" class="px-4 py-10 text-center text-slate-400">暂无符合条件的推送记录</td>
            </tr>
            <tr v-for="m in items" :key="m.id" class="hover:bg-slate-50/70 cursor-pointer" @click="openDetail(m.id)">
              <td class="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">{{ formatTime(m.created_at) }}</td>
              <td class="px-4 py-3 max-w-md">
                <div class="font-medium text-slate-900 truncate">{{ m.title || '(无标题)' }}</div>
                <div class="text-xs text-slate-500 truncate">{{ m.content }}</div>
              </td>
              <td class="px-4 py-3 whitespace-nowrap text-xs">
                <span class="rounded bg-slate-100 text-slate-600 px-1.5 py-0.5 mr-1">{{ m.source_type }}</span>
                <span class="rounded bg-indigo-50 text-indigo-700 px-1.5 py-0.5 uppercase">{{ m.level }}</span>
              </td>
              <td class="px-4 py-3 whitespace-nowrap">
                <span class="rounded-full px-2.5 py-0.5 text-xs font-medium" :class="statusClass(m.status)">
                  {{ statusLabel(m.status) }}
                </span>
              </td>
              <td class="px-4 py-3 text-right whitespace-nowrap" @click.stop>
                <button
                  class="btn-secondary !px-2.5 !py-1 text-xs"
                  :disabled="resendingId === `msg-${m.id}`"
                  @click="resendMessage(m.id)"
                >
                  <RotateCcw class="w-3.5 h-3.5" />
                  补发
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="total > pageSize" class="px-4 py-3 border-t border-slate-200 flex items-center justify-between text-xs text-slate-500">
        <span>共 {{ total }} 条记录</span>
        <div class="flex items-center gap-2">
          <button class="btn-secondary !px-2.5 !py-1 text-xs" :disabled="page <= 1" @click="page--; loadMessages()">上一页</button>
          <span>第 {{ page }} 页</span>
          <button class="btn-secondary !px-2.5 !py-1 text-xs" :disabled="page * pageSize >= total" @click="page++; loadMessages()">下一页</button>
        </div>
      </div>
    </div>

    <!-- Detail Drawer -->
    <div v-if="drawerOpen" class="fixed inset-0 z-50 flex justify-end bg-slate-900/50">
      <div class="bg-white w-full max-w-xl h-full flex flex-col shadow-2xl">
        <div class="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">推送详情 #{{ detail?.id }}</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="drawerOpen = false"><X class="w-5 h-5" /></button>
        </div>

        <div v-if="loadingDetail" class="p-8 text-center text-sm text-slate-400">加载详情中...</div>
        <div v-else-if="detail" class="flex-1 overflow-y-auto p-6 space-y-5">
          <div class="space-y-2">
            <div class="flex items-center justify-between gap-2">
              <div class="font-semibold text-slate-900 text-base">{{ detail.title || '(无标题)' }}</div>
              <span class="rounded-full px-2.5 py-0.5 text-xs font-medium" :class="statusClass(detail.status)">
                {{ statusLabel(detail.status) }}
              </span>
            </div>
            <pre class="text-xs text-slate-700 whitespace-pre-wrap bg-slate-50 border border-slate-200 rounded-lg p-3.5">{{ detail.content }}</pre>
          </div>

          <div class="space-y-2.5">
            <div class="text-xs font-semibold text-slate-700">渠道投递与故障转移时间线 ({{ detail.deliveries?.length || 0 }})</div>
            <div v-if="!detail.deliveries?.length" class="text-xs text-slate-400">未匹配任何路由目标渠道</div>
            <div v-for="d in detail.deliveries" :key="d.id" class="rounded-lg border p-3.5 space-y-2 text-xs" :class="d.status === 'success' ? 'border-emerald-200 bg-emerald-50/40' : 'border-rose-200 bg-rose-50/40'">
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-1.5 font-medium text-slate-900">
                  <CheckCircle2 v-if="d.status === 'success'" class="w-4 h-4 text-emerald-600" />
                  <XCircle v-else class="w-4 h-4 text-rose-600" />
                  <span>{{ d.channel_name }}</span>
                  <span v-if="d.is_fallback" class="rounded bg-amber-100 text-amber-800 px-1.5 py-0.5 text-[10px]">故障转移备用</span>
                </div>
                <button
                  v-if="d.channel_id"
                  class="btn-secondary !px-2 !py-0.5 text-[11px]"
                  :disabled="resendingId === `log-${d.id}`"
                  @click="resendLog(d.id, detail.id)"
                >
                  单渠道补发
                </button>
              </div>
              <div class="text-slate-500 flex flex-wrap gap-3">
                <span>类型：{{ d.channel_type }}</span>
                <span>尝试：{{ d.attempt_count }} 次</span>
                <span>耗时：{{ d.duration_ms }}ms</span>
                <span v-if="d.response_status">HTTP {{ d.response_status }}</span>
              </div>
              <div v-if="d.error_message" class="text-rose-700 font-medium">错误：{{ d.error_message }}</div>
              <pre v-if="d.response_body" class="bg-white/80 rounded p-2 font-mono text-[11px] whitespace-pre-wrap break-all max-h-28 overflow-y-auto">{{ d.response_body }}</pre>
            </div>
          </div>

          <div v-if="detail.raw_payload" class="space-y-1.5">
            <div class="text-xs font-semibold text-slate-700">原始入站 Payload</div>
            <pre class="bg-slate-900 text-slate-100 rounded-lg p-3 font-mono text-[11px] whitespace-pre-wrap break-all max-h-48 overflow-y-auto">{{ detail.raw_payload }}</pre>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
