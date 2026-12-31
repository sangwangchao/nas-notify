<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { Plus, Trash2, Copy, Check, KeyRound } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import type { ApiTokenItem } from '@/types'

const tokens = ref<ApiTokenItem[]>([])
const name = ref('')
const expiresDays = ref<number | ''>('')
const creating = ref(false)
const newlyCreatedToken = ref<string | null>(null)
const copied = ref(false)

const baseUrl = computed(() => window.location.origin)

async function loadTokens() {
  tokens.value = await apiRequest<ApiTokenItem[]>('/api/v1/tokens')
}

async function createToken() {
  if (!name.value.trim()) return
  creating.value = true
  try {
    const res = await apiRequest<ApiTokenItem>('/api/v1/tokens', {
      method: 'POST',
      body: {
        name: name.value.trim(),
        expires_days: expiresDays.value ? Number(expiresDays.value) : null,
      },
    })
    newlyCreatedToken.value = res.token || null
    name.value = ''
    expiresDays.value = ''
    await loadTokens()
  } finally {
    creating.value = false
  }
}

async function deleteToken(t: ApiTokenItem) {
  if (!confirm(`确定吊销并删除密钥「${t.name}」吗？使用该密钥的脚本将立即失效。`)) return
  await apiRequest(`/api/v1/tokens/${t.id}`, { method: 'DELETE' })
  await loadTokens()
}

async function copyToken(text: string) {
  await navigator.clipboard.writeText(text)
  copied.value = true
  setTimeout(() => (copied.value = false), 1500)
}

function formatTime(iso?: string | null) {
  if (!iso) return '从未'
  return new Date(iso).toLocaleString('zh-CN')
}

onMounted(loadTokens)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-bold text-slate-900">API 密钥与快捷调用</h1>
      <p class="text-sm text-slate-500 mt-0.5">用于 NAS 脚本或第三方服务直接调用统一推送 REST API（支持 POST JSON 与 GET 参数）</p>
    </div>

    <!-- Create Token -->
    <div class="card p-5 space-y-4">
      <div class="flex flex-wrap items-end gap-3">
        <div class="flex-1 min-w-[200px]">
          <label class="block text-xs font-medium text-slate-700 mb-1">密钥名称</label>
          <input v-model="name" class="input-base" placeholder="例如：群晖备份脚本 / Unraid 定时任务" />
        </div>
        <div class="w-40">
          <label class="block text-xs font-medium text-slate-700 mb-1">有效期（天，留空永不过期）</label>
          <input v-model="expiresDays" type="number" min="1" class="input-base" placeholder="永不过期" />
        </div>
        <button class="btn-primary" :disabled="creating || !name.trim()" @click="createToken">
          <Plus class="w-4 h-4" />
          生成 API 密钥
        </button>
      </div>

      <div v-if="newlyCreatedToken" class="rounded-lg bg-emerald-50 border border-emerald-200 p-4 space-y-2">
        <div class="text-sm font-semibold text-emerald-800">新密钥已生成（仅展示一次，请立即保存）</div>
        <div class="flex items-center gap-2">
          <code class="flex-1 rounded bg-white px-3 py-2 text-xs font-mono text-slate-900 border border-emerald-200 break-all">{{ newlyCreatedToken }}</code>
          <button class="btn-secondary !py-2 shrink-0" @click="copyToken(newlyCreatedToken)">
            <Check v-if="copied" class="w-4 h-4 text-emerald-600" />
            <Copy v-else class="w-4 h-4" />
            {{ copied ? '已复制' : '复制' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Token List -->
    <div class="card overflow-hidden">
      <table class="w-full text-sm text-left">
        <thead class="bg-slate-50 text-xs text-slate-500 uppercase border-b border-slate-200">
          <tr>
            <th class="px-4 py-3">名称</th>
            <th class="px-4 py-3">前缀</th>
            <th class="px-4 py-3">最近使用</th>
            <th class="px-4 py-3">创建时间</th>
            <th class="px-4 py-3 text-right">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr v-if="tokens.length === 0">
            <td colspan="5" class="px-4 py-8 text-center text-slate-400">暂无 API 密钥</td>
          </tr>
          <tr v-for="t in tokens" :key="t.id">
            <td class="px-4 py-3 font-medium text-slate-900 flex items-center gap-2">
              <KeyRound class="w-4 h-4 text-indigo-500" />
              {{ t.name }}
            </td>
            <td class="px-4 py-3 font-mono text-xs text-slate-600">{{ t.token_prefix }}...</td>
            <td class="px-4 py-3 text-xs text-slate-500">{{ formatTime(t.last_used_at) }}</td>
            <td class="px-4 py-3 text-xs text-slate-500">{{ formatTime(t.created_at) }}</td>
            <td class="px-4 py-3 text-right">
              <button class="btn-danger !px-2.5 !py-1 text-xs" @click="deleteToken(t)">
                <Trash2 class="w-3.5 h-3.5" />
                吊销
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Quick cURL Example -->
    <div class="card p-5 space-y-3">
      <h2 class="font-semibold text-slate-900 text-sm">快速接入示例（cURL）</h2>
      <pre class="bg-slate-900 text-slate-100 rounded-lg p-4 text-xs font-mono overflow-x-auto">curl -X POST "{{ baseUrl }}/api/v1/push" \
  -H "Authorization: Bearer YOUR_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "NAS 磁盘快照完成",
    "content": "存储池 /volume1 每日快照已成功创建。",
    "level": "info",
    "tags": ["nas", "backup"]
  }'</pre>
      <pre class="bg-slate-900 text-slate-100 rounded-lg p-4 text-xs font-mono overflow-x-auto"># 极简 GET 推送（适合路由器/极简 Shell 脚本）
curl "{{ baseUrl }}/api/v1/push?token=YOUR_API_TOKEN&amp;title=提醒&amp;content=任务执行完成&amp;level=info"</pre>
    </div>
  </div>
</template>
