<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { Plus, Send, Pencil, Trash2, Globe, Lock, X, CheckCircle2, XCircle, ChevronDown } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import type { Channel, ChannelTypeMeta } from '@/types'

const auth = useAuthStore()
const channels = ref<Channel[]>([])
const channelTypes = ref<ChannelTypeMeta[]>([])
const loading = ref(false)
const error = ref('')

const modalOpen = ref(false)
const editingId = ref<number | null>(null)
const showNetworkAdvanced = ref(false)
const saving = ref(false)

const form = ref({
  name: '',
  type: 'dingtalk_webhook',
  is_public: false,
  enabled: true,
  config: {} as Record<string, any>,
  proxy_mode: 'inherit' as 'inherit' | 'none' | 'custom',
  proxy_url: '',
  custom_base_url: '',
  description: '',
})

const testModal = ref(false)
const testChannelTarget = ref<Channel | null>(null)
const testForm = ref({
  title: 'NAS-Notify 连通性测试',
  content: '这是一条来自 **nas-notify** 的测试推送消息，说明该渠道配置正常。',
  level: 'info',
  url: '',
})
const testRunning = ref(false)
const testResult = ref<any>(null)

const currentMeta = computed(() => channelTypes.value.find((t) => t.type === form.value.type))
const typeLabelMap = computed(() => Object.fromEntries(channelTypes.value.map((t) => [t.type, t.display_name])))

async function loadData() {
  loading.value = true
  try {
    const [types, list] = await Promise.all([
      apiRequest<ChannelTypeMeta[]>('/api/v1/channels/types'),
      apiRequest<Channel[]>('/api/v1/channels'),
    ])
    channelTypes.value = types
    channels.value = list
  } finally {
    loading.value = false
  }
}

function initDefaultsForType(type: string) {
  const meta = channelTypes.value.find((t) => t.type === type)
  const cfg: Record<string, any> = {}
  if (meta) {
    for (const f of meta.fields) {
      if (f.default !== null && f.default !== undefined) {
        cfg[f.name] = f.default
      } else if (f.type === 'boolean') {
        cfg[f.name] = false
      } else {
        cfg[f.name] = ''
      }
    }
  }
  form.value.config = cfg
}

function openCreate() {
  editingId.value = null
  error.value = ''
  showNetworkAdvanced.value = false
  form.value = {
    name: '',
    type: 'dingtalk_webhook',
    is_public: false,
    enabled: true,
    config: {},
    proxy_mode: 'inherit',
    proxy_url: '',
    custom_base_url: '',
    description: '',
  }
  initDefaultsForType('dingtalk_webhook')
  modalOpen.value = true
}

function openEdit(ch: Channel) {
  editingId.value = ch.id
  error.value = ''
  showNetworkAdvanced.value = ch.proxy_mode !== 'inherit' || !!ch.custom_base_url
  form.value = {
    name: ch.name,
    type: ch.type,
    is_public: ch.is_public,
    enabled: ch.enabled,
    config: { ...ch.config },
    proxy_mode: ch.proxy_mode,
    proxy_url: ch.proxy_url || '',
    custom_base_url: ch.custom_base_url || '',
    description: ch.description || '',
  }
  modalOpen.value = true
}

function onTypeChange() {
  initDefaultsForType(form.value.type)
  form.value.custom_base_url = ''
}

async function saveChannel() {
  error.value = ''
  saving.value = true
  try {
    if (editingId.value) {
      await apiRequest(`/api/v1/channels/${editingId.value}`, {
        method: 'PUT',
        body: {
          name: form.value.name,
          is_public: form.value.is_public,
          enabled: form.value.enabled,
          config: form.value.config,
          proxy_mode: form.value.proxy_mode,
          proxy_url: form.value.proxy_url,
          custom_base_url: form.value.custom_base_url,
          description: form.value.description,
        },
      })
    } else {
      await apiRequest('/api/v1/channels', {
        method: 'POST',
        body: form.value,
      })
    }
    modalOpen.value = false
    await loadData()
  } catch (e: any) {
    error.value = e.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function removeChannel(ch: Channel) {
  if (!confirm(`确定删除渠道「${ch.name}」吗？`)) return
  await apiRequest(`/api/v1/channels/${ch.id}`, { method: 'DELETE' })
  await loadData()
}

function openTest(ch: Channel) {
  testChannelTarget.value = ch
  testResult.value = null
  testModal.value = true
}

async function runTest() {
  if (!testChannelTarget.value) return
  testRunning.value = true
  testResult.value = null
  try {
    testResult.value = await apiRequest(`/api/v1/channels/${testChannelTarget.value.id}/test`, {
      method: 'POST',
      body: testForm.value,
    })
  } catch (e: any) {
    testResult.value = { success: false, error_message: e.message || '测试请求失败' }
  } finally {
    testRunning.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">推送渠道</h1>
        <p class="text-sm text-slate-500 mt-0.5">支持钉钉、微信（企微机器人/企微应用反代/第三方）、飞书等 15 种互联网推送渠道，密钥加密存储</p>
      </div>
      <button class="btn-primary" @click="openCreate">
        <Plus class="w-4 h-4" />
        新建推送渠道
      </button>
    </div>

    <div v-if="loading" class="text-sm text-slate-500 py-8 text-center">加载中...</div>

    <div v-else-if="channels.length === 0" class="card p-10 text-center space-y-3">
      <div class="text-slate-500 text-sm">尚未配置任何推送渠道</div>
      <button class="btn-primary" @click="openCreate">立即添加第一个渠道</button>
    </div>

    <div v-else class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
      <div v-for="ch in channels" :key="ch.id" class="card p-5 flex flex-col justify-between gap-4">
        <div class="space-y-2">
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <div class="font-semibold text-slate-900 truncate">{{ ch.name }}</div>
              <div class="text-xs text-indigo-600 font-medium mt-0.5">{{ typeLabelMap[ch.type] || ch.type }}</div>
            </div>
            <div class="flex items-center gap-1.5 shrink-0">
              <span
                class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
                :class="ch.is_public ? 'bg-sky-50 text-sky-700' : 'bg-slate-100 text-slate-600'"
              >
                <Globe v-if="ch.is_public" class="w-3 h-3" />
                <Lock v-else class="w-3 h-3" />
                {{ ch.is_public ? '公共' : '个人' }}
              </span>
              <span
                class="rounded-full px-2 py-0.5 text-[11px] font-medium"
                :class="ch.enabled ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-400'"
              >
                {{ ch.enabled ? '启用' : '停用' }}
              </span>
            </div>
          </div>

          <p v-if="ch.description" class="text-xs text-slate-500 line-clamp-2">{{ ch.description }}</p>

          <div class="flex flex-wrap gap-1.5 pt-1 text-[11px] text-slate-500">
            <span class="rounded bg-slate-100 px-2 py-0.5">
              代理：{{ ch.proxy_mode === 'inherit' ? '继承全局' : ch.proxy_mode === 'custom' ? '独立代理' : '直连' }}
            </span>
            <span v-if="ch.custom_base_url" class="rounded bg-amber-50 text-amber-700 px-2 py-0.5">
              已配置反代地址
            </span>
          </div>
        </div>

        <div class="flex items-center justify-between pt-3 border-t border-slate-100">
          <span v-if="!ch.can_edit" class="text-xs text-slate-400">公共渠道（路由中可直接引用）</span>
          <template v-else>
            <button class="btn-secondary !px-2.5 !py-1.5 text-xs" @click="openTest(ch)">
              <Send class="w-3.5 h-3.5" />
              测试推送
            </button>
            <div class="flex items-center gap-1">
              <button class="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-indigo-600" @click="openEdit(ch)">
                <Pencil class="w-4 h-4" />
              </button>
              <button class="p-1.5 rounded-lg text-slate-500 hover:bg-red-50 hover:text-red-600" @click="removeChannel(ch)">
                <Trash2 class="w-4 h-4" />
              </button>
            </div>
          </template>
        </div>
      </div>
    </div>

    <!-- Create/Edit Modal -->
    <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 overflow-y-auto">
      <div class="card w-full max-w-xl my-8 overflow-hidden">
        <div class="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">{{ editingId ? '编辑推送渠道' : '新建推送渠道' }}</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="modalOpen = false">
            <X class="w-5 h-5" />
          </button>
        </div>

        <div class="p-6 space-y-4 max-h-[75vh] overflow-y-auto">
          <div v-if="error" class="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">{{ error }}</div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">渠道名称 *</label>
              <input v-model="form.name" class="input-base" placeholder="例如：运维告警钉钉群" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">渠道类型 *</label>
              <select v-model="form.type" class="input-base" :disabled="!!editingId" @change="onTypeChange">
                <optgroup label="国内常用（钉钉 / 微信 / 飞书 / Bark）">
                  <option v-for="t in channelTypes.filter((x) => x.category === 'domestic')" :key="t.type" :value="t.type">
                    {{ t.display_name }}
                  </option>
                </optgroup>
                <optgroup label="通用协议（自定义 Webhook / 邮件）">
                  <option v-for="t in channelTypes.filter((x) => x.category === 'generic')" :key="t.type" :value="t.type">
                    {{ t.display_name }}
                  </option>
                </optgroup>
                <optgroup label="国际 / 自托管推送">
                  <option v-for="t in channelTypes.filter((x) => x.category === 'international')" :key="t.type" :value="t.type">
                    {{ t.display_name }}
                  </option>
                </optgroup>
              </select>
            </div>
          </div>

          <p v-if="currentMeta" class="text-xs text-slate-500 bg-slate-50 rounded-lg p-2.5 border border-slate-100">
            {{ currentMeta.description }}
          </p>

          <!-- Dynamic channel fields -->
          <div v-if="currentMeta" class="space-y-3">
            <div v-for="field in currentMeta.fields" :key="field.name">
              <label v-if="field.type !== 'boolean'" class="block text-xs font-medium text-slate-700 mb-1">
                {{ field.label }} <span v-if="field.required" class="text-rose-500">*</span>
              </label>

              <select v-if="field.type === 'select'" v-model="form.config[field.name]" class="input-base">
                <option v-for="opt in field.options" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>

              <textarea
                v-else-if="field.type === 'textarea'"
                v-model="form.config[field.name]"
                rows="3"
                class="input-base font-mono text-xs"
                :placeholder="field.placeholder"
              />

              <label v-else-if="field.type === 'boolean'" class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
                <input v-model="form.config[field.name]" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
                {{ field.label }}
              </label>

              <input
                v-else
                v-model="form.config[field.name]"
                :type="field.type === 'password' ? 'password' : field.type === 'number' ? 'number' : 'text'"
                class="input-base"
                :placeholder="field.placeholder"
              />
            </div>
          </div>

          <!-- Network & Reverse Proxy Collapse -->
          <div class="rounded-lg border border-slate-200 overflow-hidden">
            <button
              type="button"
              class="w-full px-3.5 py-2.5 bg-slate-50 flex items-center justify-between text-xs font-medium text-slate-700"
              @click="showNetworkAdvanced = !showNetworkAdvanced"
            >
              <span>网络代理与自定义 API 反代设置（可选）</span>
              <ChevronDown class="w-4 h-4 transition-transform" :class="{ 'rotate-180': showNetworkAdvanced }" />
            </button>
            <div v-if="showNetworkAdvanced" class="p-3.5 space-y-3 bg-white">
              <div>
                <label class="block text-xs font-medium text-slate-700 mb-1">代理模式</label>
                <select v-model="form.proxy_mode" class="input-base">
                  <option value="inherit">继承系统全局代理设置</option>
                  <option value="none">强制直连（不走代理）</option>
                  <option value="custom">使用本渠道独立代理</option>
                </select>
              </div>
              <div v-if="form.proxy_mode === 'custom'">
                <label class="block text-xs font-medium text-slate-700 mb-1">独立代理地址 (HTTP / SOCKS5)</label>
                <input v-model="form.proxy_url" class="input-base" placeholder="http://127.0.0.1:7890 或 socks5://user:pass@host:1080" />
              </div>
              <div v-if="currentMeta?.supports_custom_base_url">
                <label class="block text-xs font-medium text-slate-700 mb-1">
                  自定义 API 反代基地址（默认：{{ currentMeta.default_base_url }}）
                </label>
                <input
                  v-model="form.custom_base_url"
                  class="input-base"
                  :placeholder="`例如 https://proxy.example.com（留空使用官方地址）`"
                />
              </div>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-5 pt-1">
            <label class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
              <input v-model="form.enabled" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
              启用该渠道
            </label>
            <label v-if="auth.isAdmin" class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
              <input v-model="form.is_public" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
              设为公共渠道（所有普通用户可在路由中引用，但不暴露密钥）
            </label>
          </div>

          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">备注说明</label>
            <input v-model="form.description" class="input-base" placeholder="选填，记录该渠道用途" />
          </div>
        </div>

        <div class="px-6 py-3.5 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
          <button class="btn-secondary" @click="modalOpen = false">取消</button>
          <button class="btn-primary" :disabled="saving" @click="saveChannel">
            {{ saving ? '保存中...' : '保存渠道' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Connectivity Test Modal -->
    <div v-if="testModal && testChannelTarget" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div class="card w-full max-w-lg overflow-hidden">
        <div class="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">连通性测试：{{ testChannelTarget.name }}</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="testModal = false">
            <X class="w-5 h-5" />
          </button>
        </div>
        <div class="p-6 space-y-4">
          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">测试标题</label>
            <input v-model="testForm.title" class="input-base" />
          </div>
          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">测试正文</label>
            <textarea v-model="testForm.content" rows="3" class="input-base" />
          </div>
          <div v-if="testResult" class="rounded-lg p-3.5 text-sm space-y-1.5 border" :class="testResult.success ? 'bg-emerald-50 border-emerald-200 text-emerald-800' : 'bg-rose-50 border-rose-200 text-rose-800'">
            <div class="font-medium flex items-center gap-1.5">
              <CheckCircle2 v-if="testResult.success" class="w-4 h-4" />
              <XCircle v-else class="w-4 h-4" />
              {{ testResult.success ? `发送成功（耗时 ${testResult.duration_ms}ms）` : `发送失败：${testResult.error_message}` }}
            </div>
            <pre v-if="testResult.response_body" class="text-xs font-mono whitespace-pre-wrap break-all bg-white/70 rounded p-2 max-h-32 overflow-y-auto">{{ testResult.response_body }}</pre>
          </div>
        </div>
        <div class="px-6 py-3.5 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
          <button class="btn-secondary" @click="testModal = false">关闭</button>
          <button class="btn-primary" :disabled="testRunning" @click="runTest">
            <Send class="w-4 h-4" />
            {{ testRunning ? '发送中...' : '立即发送测试' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
