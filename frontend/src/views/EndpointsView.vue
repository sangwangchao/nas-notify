<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Plus, Copy, Play, Pencil, Trash2, X, Check, Bug } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import type { InboundEndpoint, WebhookPreset } from '@/types'

const endpoints = ref<InboundEndpoint[]>([])
const presets = ref<WebhookPreset[]>([])
const loading = ref(false)
const copiedKey = ref('')

const modalOpen = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const formError = ref('')

const form = ref({
  name: '',
  auth_type: 'none' as 'none' | 'token_header' | 'token_query' | 'hmac_sha256',
  auth_secret: '',
  preset_type: 'generic_json',
  default_level: 'info',
  default_tags_text: '',
  enabled: true,
  description: '',
  parse_template: {
    filter_expr: '',
    title: '',
    content: '',
    level: '',
    format: 'markdown',
    tags: [] as string[],
    url: '',
    image_url: '',
  },
})

// Online Debugger state
const debugOpen = ref(false)
const debugEndpointId = ref<number | null>(null)
const debugPresetType = ref('generic_json')
const debugPayloadText = ref('{}')
const debugHeadersText = ref('{}')
const debugTemplate = ref<Record<string, any>>({})
const debugDefaultLevel = ref('info')
const debugDefaultTags = ref<string[]>([])
const debugRunning = ref(false)
const debugResult = ref<any>(null)

async function loadData() {
  loading.value = true
  try {
    const [ps, eps] = await Promise.all([
      apiRequest<WebhookPreset[]>('/api/v1/endpoints/presets'),
      apiRequest<InboundEndpoint[]>('/api/v1/endpoints'),
    ])
    presets.value = ps
    endpoints.value = eps
  } finally {
    loading.value = false
  }
}

function getWebhookUrl(ep: InboundEndpoint) {
  return `${window.location.origin}/hook/${ep.endpoint_key}`
}

async function copyText(text: string, key: string) {
  await navigator.clipboard.writeText(text)
  copiedKey.value = key
  setTimeout(() => {
    if (copiedKey.value === key) copiedKey.value = ''
  }, 1500)
}

function applyPresetToForm(presetType: string) {
  const p = presets.value.find((x) => x.type === presetType)
  if (!p) return
  form.value.parse_template = {
    filter_expr: p.template.filter_expr || '',
    title: p.template.title || '',
    content: p.template.content || '',
    level: p.template.level || '',
    format: p.template.format || 'markdown',
    tags: Array.isArray(p.template.tags) ? [...p.template.tags] : [],
    url: p.template.url || '',
    image_url: p.template.image_url || '',
  }
}

function openCreate() {
  editingId.value = null
  formError.value = ''
  form.value = {
    name: '',
    auth_type: 'none',
    auth_secret: '',
    preset_type: 'generic_json',
    default_level: 'info',
    default_tags_text: '',
    enabled: true,
    description: '',
    parse_template: {
      filter_expr: '',
      title: '',
      content: '',
      level: '',
      format: 'markdown',
      tags: [],
      url: '',
      image_url: '',
    },
  }
  applyPresetToForm('generic_json')
  modalOpen.value = true
}

function openEdit(ep: InboundEndpoint) {
  editingId.value = ep.id
  formError.value = ''
  form.value = {
    name: ep.name,
    auth_type: ep.auth_type,
    auth_secret: ep.auth_secret || '',
    preset_type: ep.preset_type,
    default_level: ep.default_level,
    default_tags_text: ep.default_tags.join(', '),
    enabled: ep.enabled,
    description: ep.description || '',
    parse_template: {
      filter_expr: ep.parse_template.filter_expr || '',
      title: ep.parse_template.title || '',
      content: ep.parse_template.content || '',
      level: ep.parse_template.level || '',
      format: ep.parse_template.format || 'markdown',
      tags: Array.isArray(ep.parse_template.tags) ? [...ep.parse_template.tags] : [],
      url: ep.parse_template.url || '',
      image_url: ep.parse_template.image_url || '',
    },
  }
  modalOpen.value = true
}

async function saveEndpoint() {
  formError.value = ''
  saving.value = true
  try {
    const tags = form.value.default_tags_text
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const body = {
      name: form.value.name,
      auth_type: form.value.auth_type,
      auth_secret: form.value.auth_secret || null,
      preset_type: form.value.preset_type,
      parse_template: form.value.parse_template,
      default_level: form.value.default_level,
      default_tags: tags,
      enabled: form.value.enabled,
      description: form.value.description,
    }
    if (editingId.value) {
      await apiRequest(`/api/v1/endpoints/${editingId.value}`, { method: 'PUT', body })
    } else {
      await apiRequest('/api/v1/endpoints', { method: 'POST', body })
    }
    modalOpen.value = false
    await loadData()
  } catch (e: any) {
    formError.value = e.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function removeEndpoint(ep: InboundEndpoint) {
  if (!confirm(`确定删除入站端点「${ep.name}」吗？`)) return
  await apiRequest(`/api/v1/endpoints/${ep.id}`, { method: 'DELETE' })
  await loadData()
}

function openDebugger(ep?: InboundEndpoint) {
  debugResult.value = null
  if (ep) {
    debugEndpointId.value = ep.id
    debugPresetType.value = ep.preset_type
    debugTemplate.value = { ...ep.parse_template }
    debugDefaultLevel.value = ep.default_level
    debugDefaultTags.value = [...ep.default_tags]
    const p = presets.value.find((x) => x.type === ep.preset_type)
    debugPayloadText.value = JSON.stringify(p?.sample_payload || { title: '测试', content: '示例内容' }, null, 2)
  } else {
    debugEndpointId.value = null
    debugPresetType.value = 'generic_json'
    const p = presets.value.find((x) => x.type === 'generic_json')
    debugTemplate.value = { ...(p?.template || {}) }
    debugPayloadText.value = JSON.stringify(p?.sample_payload || {}, null, 2)
    debugDefaultLevel.value = 'info'
    debugDefaultTags.value = []
  }
  debugHeadersText.value = JSON.stringify({ 'x-github-event': 'push' }, null, 2)
  debugOpen.value = true
}

function loadSampleForDebugPreset() {
  const p = presets.value.find((x) => x.type === debugPresetType.value)
  if (!p) return
  debugTemplate.value = { ...p.template }
  debugPayloadText.value = JSON.stringify(p.sample_payload, null, 2)
}

async function runDebug() {
  debugRunning.value = true
  debugResult.value = null
  try {
    let payload: any = {}
    let headers: Record<string, string> = {}
    try {
      payload = JSON.parse(debugPayloadText.value)
    } catch {
      payload = { text: debugPayloadText.value }
    }
    try {
      headers = JSON.parse(debugHeadersText.value)
    } catch {
      headers = {}
    }
    debugResult.value = await apiRequest('/api/v1/endpoints/debug-template', {
      method: 'POST',
      body: {
        payload,
        raw_body: debugPayloadText.value,
        headers,
        preset_type: debugPresetType.value,
        parse_template: debugTemplate.value,
        default_level: debugDefaultLevel.value,
        default_tags: debugDefaultTags.value,
        endpoint_id: debugEndpointId.value,
      },
    })
  } catch (e: any) {
    debugResult.value = { ok: false, error: e.message || '调试失败' }
  } finally {
    debugRunning.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">入站端点与在线调试器</h1>
        <p class="text-sm text-slate-500 mt-0.5">为 NAS 各应用分配专属 Webhook 入口，通过预设模板或 Jinja2/JSONPath 自动转换为统一消息</p>
      </div>
      <div class="flex items-center gap-2">
        <button class="btn-secondary" @click="openDebugger()">
          <Bug class="w-4 h-4" />
          打开模板调试器
        </button>
        <button class="btn-primary" @click="openCreate">
          <Plus class="w-4 h-4" />
          新建入站端点
        </button>
      </div>
    </div>

    <div v-if="loading" class="text-sm text-slate-500 py-8 text-center">加载中...</div>

    <div v-else-if="endpoints.length === 0" class="card p-10 text-center space-y-3">
      <div class="text-slate-500 text-sm">还没有入站 Webhook 端点，创建后即可配置到群晖、Emby、Uptime Kuma 等应用中</div>
      <button class="btn-primary" @click="openCreate">新建第一个入站端点</button>
    </div>

    <div v-else class="space-y-3">
      <div v-for="ep in endpoints" :key="ep.id" class="card p-5 space-y-3">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div class="flex items-center gap-2">
              <span class="font-semibold text-slate-900">{{ ep.name }}</span>
              <span class="rounded bg-indigo-50 text-indigo-700 px-2 py-0.5 text-xs font-medium">
                {{ presets.find((p) => p.type === ep.preset_type)?.name || ep.preset_type }}
              </span>
              <span
                class="rounded-full px-2 py-0.5 text-[11px] font-medium"
                :class="ep.enabled ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-400'"
              >
                {{ ep.enabled ? '启用' : '停用' }}
              </span>
            </div>
            <p v-if="ep.description" class="text-xs text-slate-500 mt-1">{{ ep.description }}</p>
          </div>
          <div class="flex items-center gap-1.5">
            <button class="btn-secondary !px-2.5 !py-1.5 text-xs" @click="openDebugger(ep)">
              <Bug class="w-3.5 h-3.5" />
              在线调试
            </button>
            <button class="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-indigo-600" @click="openEdit(ep)">
              <Pencil class="w-4 h-4" />
            </button>
            <button class="p-1.5 rounded-lg text-slate-500 hover:bg-red-50 hover:text-red-600" @click="removeEndpoint(ep)">
              <Trash2 class="w-4 h-4" />
            </button>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2 bg-slate-50 rounded-lg px-3 py-2 border border-slate-200/70">
          <code class="text-xs text-slate-700 break-all flex-1">{{ getWebhookUrl(ep) }}</code>
          <button
            class="btn-secondary !px-2.5 !py-1 text-xs shrink-0"
            @click="copyText(getWebhookUrl(ep), `url-${ep.id}`)"
          >
            <Check v-if="copiedKey === `url-${ep.id}`" class="w-3.5 h-3.5 text-emerald-600" />
            <Copy v-else class="w-3.5 h-3.5" />
            {{ copiedKey === `url-${ep.id}` ? '已复制' : '复制 URL' }}
          </button>
        </div>

        <div class="flex flex-wrap gap-2 text-xs text-slate-500">
          <span>鉴权方式：{{ ep.auth_type }}</span>
          <span>· 默认级别：{{ ep.default_level }}</span>
          <span v-if="ep.default_tags.length">· 标签：{{ ep.default_tags.join(', ') }}</span>
        </div>
      </div>
    </div>

    <!-- Create / Edit Endpoint Modal -->
    <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 overflow-y-auto">
      <div class="card w-full max-w-2xl my-8 overflow-hidden">
        <div class="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">{{ editingId ? '编辑入站端点' : '新建入站端点' }}</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="modalOpen = false"><X class="w-5 h-5" /></button>
        </div>
        <div class="p-6 space-y-4 max-h-[75vh] overflow-y-auto">
          <div v-if="formError" class="rounded-lg bg-red-50 text-red-700 px-3 py-2 text-sm">{{ formError }}</div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">端点名称 *</label>
              <input v-model="form.name" class="input-base" placeholder="例如：群晖 DSM 系统告警" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">预设模板</label>
              <select v-model="form.preset_type" class="input-base" @change="applyPresetToForm(form.preset_type)">
                <option v-for="p in presets" :key="p.type" :value="p.type">{{ p.name }}</option>
              </select>
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">附加鉴权方式</label>
              <select v-model="form.auth_type" class="input-base">
                <option value="none">仅依赖随机端点 URL Key</option>
                <option value="token_header">请求头校验 (X-Webhook-Token / Bearer)</option>
                <option value="token_query">查询参数校验 (?token=xxx)</option>
                <option value="hmac_sha256">HMAC-SHA256 签名校验 (X-Hub-Signature-256)</option>
              </select>
            </div>
            <div v-if="form.auth_type !== 'none'">
              <label class="block text-xs font-medium text-slate-700 mb-1">鉴权密钥</label>
              <input v-model="form.auth_secret" type="password" class="input-base" placeholder="用于校验来路请求" />
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">默认告警级别</label>
              <select v-model="form.default_level" class="input-base">
                <option value="debug">debug</option>
                <option value="info">info</option>
                <option value="warning">warning</option>
                <option value="error">error</option>
                <option value="critical">critical</option>
              </select>
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">默认附加标签（逗号分隔）</label>
              <input v-model="form.default_tags_text" class="input-base" placeholder="nas, monitor" />
            </div>
          </div>

          <div class="space-y-3 pt-2 border-t border-slate-100">
            <div class="text-xs font-semibold text-slate-700">Jinja2 / JSONPath 解析模板（可用变量：payload, raw_body, headers, query）</div>
            <div>
              <label class="block text-xs text-slate-600 mb-1">过滤条件表达式（选填，渲染为 false/空 时自动丢弃）</label>
              <input v-model="form.parse_template.filter_expr" class="input-base font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-slate-600 mb-1">标题模板 (title)</label>
              <input v-model="form.parse_template.title" class="input-base font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-slate-600 mb-1">正文模板 (content)</label>
              <textarea v-model="form.parse_template.content" rows="4" class="input-base font-mono text-xs" />
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="block text-xs text-slate-600 mb-1">级别模板 (level)</label>
                <input v-model="form.parse_template.level" class="input-base font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-slate-600 mb-1">跳转链接模板 (url)</label>
                <input v-model="form.parse_template.url" class="input-base font-mono text-xs" />
              </div>
            </div>
          </div>

          <label class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
            <input v-model="form.enabled" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
            启用该入站端点
          </label>
        </div>
        <div class="px-6 py-3.5 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
          <button class="btn-secondary" @click="modalOpen = false">取消</button>
          <button class="btn-primary" :disabled="saving" @click="saveEndpoint">{{ saving ? '保存中...' : '保存端点' }}</button>
        </div>
      </div>
    </div>

    <!-- Split-Pane Online Webhook Payload Debugger -->
    <div v-if="debugOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 overflow-y-auto">
      <div class="card w-full max-w-5xl my-6 overflow-hidden">
        <div class="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <div>
            <h3 class="font-semibold text-slate-900">Webhook Payload 在线调试与路由预览</h3>
            <p class="text-xs text-slate-500">模拟解析第三方 JSON 并预演命中的路由规则与主备渠道，不会实际发送消息</p>
          </div>
          <button class="text-slate-400 hover:text-slate-600" @click="debugOpen = false"><X class="w-5 h-5" /></button>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-slate-200 max-h-[75vh] overflow-y-auto">
          <!-- Left: Sample Payload & Template -->
          <div class="p-5 space-y-3">
            <div class="flex items-center gap-2">
              <select v-model="debugPresetType" class="input-base text-xs" @change="loadSampleForDebugPreset">
                <option v-for="p in presets" :key="p.type" :value="p.type">预设：{{ p.name }}</option>
              </select>
              <button class="btn-primary shrink-0" :disabled="debugRunning" @click="runDebug">
                <Play class="w-4 h-4" />
                {{ debugRunning ? '解析中...' : '运行调试' }}
              </button>
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">模拟入站 Payload (JSON)</label>
              <textarea v-model="debugPayloadText" rows="8" class="input-base font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">标题模板</label>
              <input v-model="debugTemplate.title" class="input-base font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">正文模板</label>
              <textarea v-model="debugTemplate.content" rows="4" class="input-base font-mono text-xs" />
            </div>
          </div>

          <!-- Right: Rendered Preview & Matched Rules -->
          <div class="p-5 bg-slate-50/70 space-y-4">
            <div v-if="!debugResult" class="h-full flex items-center justify-center text-sm text-slate-400 py-16">
              点击左侧「运行调试」实时查看解析结果与命中路由
            </div>
            <template v-else>
              <div v-if="!debugResult.ok" class="rounded-lg bg-rose-50 border border-rose-200 p-3.5 text-sm text-rose-700">
                {{ debugResult.error }}
              </div>
              <div v-else-if="debugResult.filtered" class="rounded-lg bg-amber-50 border border-amber-200 p-3.5 text-sm text-amber-800">
                该条消息被过滤条件 (filter_expr) 拦截丢弃，不会触发推送。
              </div>
              <template v-else>
                <div class="card p-4 space-y-2">
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-semibold text-slate-900">{{ debugResult.message.title || '(无标题)' }}</span>
                    <span class="rounded bg-indigo-100 text-indigo-700 px-2 py-0.5 text-xs uppercase font-medium">
                      {{ debugResult.message.level }}
                    </span>
                  </div>
                  <pre class="text-xs text-slate-700 whitespace-pre-wrap bg-slate-50 rounded-lg p-3 border border-slate-100">{{ debugResult.message.content }}</pre>
                  <div class="flex flex-wrap gap-1.5 text-xs">
                    <span v-for="t in debugResult.message.tags" :key="t" class="rounded bg-slate-100 text-slate-600 px-2 py-0.5">#{{ t }}</span>
                  </div>
                </div>

                <div class="space-y-2">
                  <div class="text-xs font-semibold text-slate-700">路由命中预演（{{ debugResult.matched_rules.length }} 条规则）</div>
                  <div v-if="debugResult.matched_rules.length === 0" class="text-xs text-amber-700 bg-amber-50 rounded-lg p-3 border border-amber-200">
                    当前没有启用中的路由规则匹配此消息，请前往「路由规则」页配置分发策略。
                  </div>
                  <div v-for="r in debugResult.matched_rules" :key="r.rule_id" class="card p-3 space-y-1.5 text-xs">
                    <div class="font-medium text-slate-900">
                      [优先级 {{ r.priority }}] {{ r.rule_name }}
                    </div>
                    <div v-for="(tg, idx) in r.target_groups" :key="idx" class="text-slate-600 flex flex-wrap items-center gap-1.5">
                      <span class="rounded bg-emerald-50 text-emerald-700 px-2 py-0.5 font-medium">主：{{ tg.primary_channel_name }}</span>
                      <template v-for="fb in tg.fallback_channels" :key="fb.id">
                        <span class="text-slate-400">→</span>
                        <span class="rounded bg-amber-50 text-amber-700 px-2 py-0.5">备：{{ fb.name }}</span>
                      </template>
                      <span class="text-slate-400">(重试 {{ tg.max_retries }} 次)</span>
                    </div>
                  </div>
                </div>
              </template>
            </template>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
