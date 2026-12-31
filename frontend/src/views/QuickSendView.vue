<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import {
  Zap,
  Send,
  Save,
  CheckCircle2,
  XCircle,
  ChevronDown,
  Eye,
  EyeOff,
  ExternalLink,
  RefreshCw,
} from 'lucide-vue-next'
import { apiRequest, getStoredToken } from '@/api/client'
import type { Channel, ChannelTypeMeta, DeliveryLogItem, MessageItem } from '@/types'

const loading = ref(false)
const channels = ref<Channel[]>([])
const channelTypes = ref<ChannelTypeMeta[]>([])

// 'new' means creating/drafting a brand-new channel config; otherwise numeric channel ID
const selectedSource = ref<'new' | number>('new')
const showNetworkAdvanced = ref(false)
const showMsgAdvanced = ref(false)
const revealedSecrets = ref<Record<string, boolean>>({})

const channelForm = ref({
  name: '',
  type: 'feishu_webhook',
  config: {} as Record<string, any>,
  proxy_mode: 'inherit' as 'inherit' | 'none' | 'custom',
  proxy_url: '',
  custom_base_url: '',
})

const msgForm = ref({
  title: 'NAS-Notify 飞书通知测试',
  content: '这是一条来自 **nas-notify 快速配置页** 的测试消息，收到此消息说明通知链路已打通。',
  level: 'info' as 'debug' | 'info' | 'warning' | 'error' | 'critical',
  format: 'markdown' as 'markdown' | 'text',
  tagsText: 'quick-test, nas',
  url: '',
  image_url: '',
})

const runningMode = ref<'draft' | 'save_send' | null>(null)
const formError = ref('')

const sendResult = ref<{
  mode: 'draft' | 'save_send'
  success: boolean
  statusCode: number | null
  durationMs: number
  errorMessage: string | null
  responseBody: string | null
  savedChannelName?: string
  savedChannelId?: number
  messageId?: number | null
  deliveries?: DeliveryLogItem[]
} | null>(null)

const selectedChannel = computed(() =>
  typeof selectedSource.value === 'number'
    ? channels.value.find((c) => c.id === selectedSource.value) || null
    : null,
)

const isReadonlyPublic = computed(() => Boolean(selectedChannel.value && !selectedChannel.value.can_edit))

const currentMeta = computed(() => channelTypes.value.find((t) => t.type === channelForm.value.type) || null)

const typeLabelMap = computed(() => Object.fromEntries(channelTypes.value.map((t) => [t.type, t.display_name])))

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
  channelForm.value.config = cfg
  revealedSecrets.value = {}
}

function resetToNew(defaultType = 'feishu_webhook') {
  selectedSource.value = 'new'
  formError.value = ''
  showNetworkAdvanced.value = false
  channelForm.value = {
    name: '',
    type: defaultType,
    config: {},
    proxy_mode: 'inherit',
    proxy_url: '',
    custom_base_url: '',
  }
  initDefaultsForType(defaultType)
}

function onSourceChange() {
  formError.value = ''
  sendResult.value = null
  revealedSecrets.value = {}
  if (selectedSource.value === 'new') {
    resetToNew('feishu_webhook')
    return
  }
  const ch = channels.value.find((c) => c.id === selectedSource.value)
  if (!ch) return
  channelForm.value = {
    name: ch.name,
    type: ch.type,
    config: { ...ch.config },
    proxy_mode: (ch.proxy_mode as 'inherit' | 'none' | 'custom') || 'inherit',
    proxy_url: ch.proxy_url || '',
    custom_base_url: ch.custom_base_url || '',
  }
  showNetworkAdvanced.value = ch.proxy_mode !== 'inherit' || Boolean(ch.custom_base_url)
}

function onTypeChange() {
  formError.value = ''
  initDefaultsForType(channelForm.value.type)
  channelForm.value.custom_base_url = ''
}

function toggleSecretReveal(fieldName: string) {
  revealedSecrets.value[fieldName] = !revealedSecrets.value[fieldName]
}

function applyPreset(kind: 'test' | 'warning' | 'critical') {
  if (kind === 'test') {
    msgForm.value.title = 'NAS-Notify 连通性测试'
    msgForm.value.content = '这是一条来自 **nas-notify** 的测试推送消息，说明该通知渠道配置正常。'
    msgForm.value.level = 'info'
    msgForm.value.tagsText = 'quick-test, nas'
  } else if (kind === 'warning') {
    msgForm.value.title = 'NAS 磁盘空间告警'
    msgForm.value.content = '存储池 `/volume1` 剩余空间不足 **10%**，请尽快检查清理。'
    msgForm.value.level = 'warning'
    msgForm.value.tagsText = 'nas, disk, warning'
  } else {
    msgForm.value.title = '紧急通知：NAS 服务异常'
    msgForm.value.content = '检测到关键容器或电源异常，请立即登录 NAS 管理后台排查。'
    msgForm.value.level = 'critical'
    msgForm.value.tagsText = 'nas, alert, critical'
  }
}

function parseTags(): string[] {
  return msgForm.value.tagsText
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

async function loadData(keepSelection = false) {
  loading.value = true
  try {
    const [types, list] = await Promise.all([
      apiRequest<ChannelTypeMeta[]>('/api/v1/channels/types'),
      apiRequest<Channel[]>('/api/v1/channels'),
    ])
    channelTypes.value = types
    channels.value = list
    if (!keepSelection) {
      const hasFeishu = types.some((t) => t.type === 'feishu_webhook')
      resetToNew(hasFeishu ? 'feishu_webhook' : types[0]?.type || 'feishu_webhook')
    }
  } finally {
    loading.value = false
  }
}

async function runDraftTest() {
  if (isReadonlyPublic.value) return
  formError.value = ''
  sendResult.value = null
  runningMode.value = 'draft'

  try {
    const res = await apiRequest<{
      success: boolean
      status_code: number | null
      response_body: string | null
      error_message: string | null
      duration_ms: number
    }>('/api/v1/channels/test-draft', {
      method: 'POST',
      body: {
        channel_id: typeof selectedSource.value === 'number' ? selectedSource.value : null,
        type: channelForm.value.type,
        config: channelForm.value.config,
        proxy_mode: channelForm.value.proxy_mode,
        proxy_url: channelForm.value.proxy_url || null,
        custom_base_url: channelForm.value.custom_base_url || null,
        title: msgForm.value.title,
        content: msgForm.value.content,
        level: msgForm.value.level,
        format: msgForm.value.format,
        tags: parseTags(),
        url: msgForm.value.url.trim() || null,
        image_url: msgForm.value.image_url.trim() || null,
      },
    })

    sendResult.value = {
      mode: 'draft',
      success: res.success,
      statusCode: res.status_code,
      durationMs: res.duration_ms,
      errorMessage: res.error_message,
      responseBody: res.response_body,
    }
  } catch (e: any) {
    formError.value = e.message || '临时试发失败'
  } finally {
    runningMode.value = null
  }
}

async function saveAndSend() {
  formError.value = ''
  sendResult.value = null
  runningMode.value = 'save_send'
  const start = performance.now()

  try {
    let targetChannel: Channel
    if (isReadonlyPublic.value && selectedChannel.value) {
      targetChannel = selectedChannel.value
    } else if (typeof selectedSource.value === 'number') {
      const nameToUse = channelForm.value.name.trim() || selectedChannel.value?.name || '未命名渠道'
      targetChannel = await apiRequest<Channel>(`/api/v1/channels/${selectedSource.value}`, {
        method: 'PUT',
        body: {
          name: nameToUse,
          enabled: true,
          config: channelForm.value.config,
          proxy_mode: channelForm.value.proxy_mode,
          proxy_url: channelForm.value.proxy_url,
          custom_base_url: channelForm.value.custom_base_url,
        },
      })
    } else {
      const defaultName = `${currentMeta.value?.display_name || channelForm.value.type}-快速配置`
      targetChannel = await apiRequest<Channel>('/api/v1/channels', {
        method: 'POST',
        body: {
          name: channelForm.value.name.trim() || defaultName,
          type: channelForm.value.type,
          is_public: false,
          enabled: true,
          config: channelForm.value.config,
          proxy_mode: channelForm.value.proxy_mode,
          proxy_url: channelForm.value.proxy_url || null,
          custom_base_url: channelForm.value.custom_base_url || null,
          description: '通过快速配置与发送页面创建',
        },
      })
    }

    // Refresh channels list and switch selection to the saved channel
    await loadData(true)
    selectedSource.value = targetChannel.id
    channelForm.value = {
      name: targetChannel.name,
      type: targetChannel.type,
      config: { ...targetChannel.config },
      proxy_mode: (targetChannel.proxy_mode as 'inherit' | 'none' | 'custom') || 'inherit',
      proxy_url: targetChannel.proxy_url || '',
      custom_base_url: targetChannel.custom_base_url || '',
    }

    // Trigger real push to the saved channel and record in logs
    const pushResp = await fetch('/api/v1/push?sync=true', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${getStoredToken() || ''}`,
      },
      body: JSON.stringify({
        title: msgForm.value.title,
        content: msgForm.value.content,
        level: msgForm.value.level,
        format: msgForm.value.format,
        tags: parseTags(),
        url: msgForm.value.url.trim() || null,
        image_url: msgForm.value.image_url.trim() || null,
        channel_ids: [targetChannel.id],
      }),
    })
    const rawText = await pushResp.text()
    const totalMs = Math.round(performance.now() - start)
    let parsed: any = {}
    try {
      parsed = JSON.parse(rawText)
    } catch {
      parsed = {}
    }

    const msgId = typeof parsed.message_id === 'number' ? parsed.message_id : null
    let deliveries: DeliveryLogItem[] = []
    if (msgId) {
      try {
        const detail = await apiRequest<MessageItem>(`/api/v1/messages/${msgId}`)
        deliveries = detail.deliveries || []
      } catch {
        deliveries = []
      }
    }

    const firstDelivery = deliveries[0]
    const ok = pushResp.ok && parsed.status === 'success'
    sendResult.value = {
      mode: 'save_send',
      success: ok,
      statusCode: firstDelivery?.response_status ?? pushResp.status,
      durationMs: firstDelivery?.duration_ms ?? totalMs,
      errorMessage: ok ? null : firstDelivery?.error_message || parsed.detail || `发送状态: ${parsed.status || pushResp.status}`,
      responseBody: firstDelivery?.response_body || rawText,
      savedChannelName: targetChannel.name,
      savedChannelId: targetChannel.id,
      messageId: msgId,
      deliveries,
    }
  } catch (e: any) {
    formError.value = e.message || '保存或发送失败'
  } finally {
    runningMode.value = null
  }
}

onMounted(() => loadData(false))
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold text-slate-900 flex items-center gap-2">
          <Zap class="w-6 h-6 text-indigo-600" />
          快速配置与发送
        </h1>
        <p class="text-sm text-slate-500 mt-0.5">
          在一页内完成通知渠道参数配置与消息编辑，支持“临时试发（不入库）”或“保存渠道并正式发送”
        </p>
      </div>
      <button type="button" class="btn-secondary text-xs" :disabled="loading" @click="loadData(true)">
        <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': loading }" />
        刷新渠道列表
      </button>
    </div>

    <div v-if="formError" class="rounded-lg bg-rose-50 border border-rose-200 px-4 py-3 text-sm text-rose-700">
      {{ formError }}
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <!-- Left: Channel Config -->
      <div class="card p-5 space-y-4 lg:col-span-6">
        <div class="flex items-center justify-between border-b border-slate-100 pb-3">
          <h2 class="font-semibold text-slate-900 text-sm">1. 配置接收渠道</h2>
          <span class="text-xs text-slate-400">支持全部 {{ channelTypes.length || 15 }} 种内置渠道</span>
        </div>

        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">渠道来源</label>
          <select v-model="selectedSource" class="input-base text-sm" @change="onSourceChange">
            <option value="new">+ 新建 / 临时配置一个渠道</option>
            <optgroup v-if="channels.length > 0" label="复用已有渠道">
              <option v-for="ch in channels" :key="ch.id" :value="ch.id">
                {{ ch.name }}（{{ typeLabelMap[ch.type] || ch.type }}{{ ch.is_public ? ' · 公共' : '' }}）
              </option>
            </optgroup>
          </select>
        </div>

        <div v-if="isReadonlyPublic" class="rounded-lg bg-sky-50 border border-sky-200 p-3.5 text-xs text-sky-800">
          当前选中的是管理员提供的公共渠道，渠道密钥已自动隐藏保护。你可以在右侧编辑消息内容后直接点击「立即发送」。
        </div>

        <template v-else>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">渠道类型 *</label>
              <select
                v-model="channelForm.type"
                class="input-base text-sm"
                :disabled="typeof selectedSource === 'number'"
                @change="onTypeChange"
              >
                <optgroup label="国内常用（飞书 / 钉钉 / 微信 / Bark）">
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
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">渠道名称（保存时生效）</label>
              <input
                v-model="channelForm.name"
                class="input-base text-sm"
                :placeholder="`留空自动命名：${currentMeta?.display_name || '渠道'}-快速配置`"
              />
            </div>
          </div>

          <p v-if="currentMeta" class="text-xs text-slate-500 bg-slate-50 rounded-lg px-3 py-2 border border-slate-100">
            {{ currentMeta.description }}
          </p>

          <!-- Dynamic Channel Fields -->
          <div v-if="currentMeta" class="space-y-3">
            <div v-for="field in currentMeta.fields" :key="field.name">
              <label v-if="field.type !== 'boolean'" class="block text-xs font-medium text-slate-700 mb-1">
                {{ field.label }} <span v-if="field.required" class="text-rose-500">*</span>
              </label>

              <select v-if="field.type === 'select'" v-model="channelForm.config[field.name]" class="input-base text-sm">
                <option v-for="opt in field.options" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>

              <textarea
                v-else-if="field.type === 'textarea'"
                v-model="channelForm.config[field.name]"
                rows="3"
                class="input-base font-mono text-xs"
                :placeholder="field.placeholder"
              />

              <label v-else-if="field.type === 'boolean'" class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
                <input v-model="channelForm.config[field.name]" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
                {{ field.label }}
              </label>

              <div v-else-if="field.type === 'password'" class="relative">
                <input
                  v-model="channelForm.config[field.name]"
                  :type="revealedSecrets[field.name] ? 'text' : 'password'"
                  class="input-base text-sm pr-9 font-mono"
                  :placeholder="field.placeholder"
                />
                <button
                  type="button"
                  class="absolute inset-y-0 right-0 px-2.5 text-slate-400 hover:text-slate-600"
                  :title="revealedSecrets[field.name] ? '隐藏' : '显示'"
                  @click="toggleSecretReveal(field.name)"
                >
                  <EyeOff v-if="revealedSecrets[field.name]" class="w-4 h-4" />
                  <Eye v-else class="w-4 h-4" />
                </button>
              </div>

              <input
                v-else
                v-model="channelForm.config[field.name]"
                :type="field.type === 'number' ? 'number' : 'text'"
                class="input-base text-sm"
                :placeholder="field.placeholder"
              />
            </div>
          </div>

          <!-- Optional Network / Proxy -->
          <div class="rounded-lg border border-slate-200 overflow-hidden">
            <button
              type="button"
              class="w-full px-3.5 py-2 bg-slate-50 flex items-center justify-between text-xs font-medium text-slate-600"
              @click="showNetworkAdvanced = !showNetworkAdvanced"
            >
              <span>网络代理与反代设置（可选）</span>
              <ChevronDown class="w-4 h-4 transition-transform" :class="{ 'rotate-180': showNetworkAdvanced }" />
            </button>
            <div v-if="showNetworkAdvanced" class="p-3.5 space-y-3 bg-white">
              <div>
                <label class="block text-xs font-medium text-slate-700 mb-1">代理模式</label>
                <select v-model="channelForm.proxy_mode" class="input-base text-xs">
                  <option value="inherit">继承系统全局代理</option>
                  <option value="none">强制直连（不走代理）</option>
                  <option value="custom">独立代理地址</option>
                </select>
              </div>
              <div v-if="channelForm.proxy_mode === 'custom'">
                <label class="block text-xs font-medium text-slate-700 mb-1">独立代理 URL</label>
                <input v-model="channelForm.proxy_url" class="input-base text-xs" placeholder="http://127.0.0.1:7890" />
              </div>
              <div v-if="currentMeta?.supports_custom_base_url">
                <label class="block text-xs font-medium text-slate-700 mb-1">
                  自定义 API 反代基地址（默认：{{ currentMeta.default_base_url }}）
                </label>
                <input v-model="channelForm.custom_base_url" class="input-base text-xs" placeholder="留空使用官方地址" />
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- Right: Message Composer & Live Result -->
      <div class="space-y-4 lg:col-span-6">
        <div class="card p-5 space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <h2 class="font-semibold text-slate-900 text-sm">2. 编辑发送内容</h2>
            <div class="flex items-center gap-1.5">
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="applyPreset('test')">连通测试</button>
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="applyPreset('warning')">磁盘告警</button>
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="applyPreset('critical')">紧急故障</button>
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="sm:col-span-2">
              <label class="block text-xs font-medium text-slate-700 mb-1">消息标题</label>
              <input v-model="msgForm.title" class="input-base text-sm" placeholder="输入通知标题" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">告警级别</label>
              <select v-model="msgForm.level" class="input-base text-sm">
                <option value="debug">debug (灰)</option>
                <option value="info">info (蓝)</option>
                <option value="warning">warning (橙)</option>
                <option value="error">error (红)</option>
                <option value="critical">critical (紧急)</option>
              </select>
            </div>
          </div>

          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">消息正文 *</label>
            <textarea v-model="msgForm.content" rows="4" class="input-base text-sm" placeholder="支持 Markdown 或纯文本内容" />
          </div>

          <div class="rounded-lg border border-slate-200 overflow-hidden">
            <button
              type="button"
              class="w-full px-3.5 py-2 bg-slate-50 flex items-center justify-between text-xs font-medium text-slate-600"
              @click="showMsgAdvanced = !showMsgAdvanced"
            >
              <span>附加字段：格式 / 标签 / 跳转链接 / 配图（可选）</span>
              <ChevronDown class="w-4 h-4 transition-transform" :class="{ 'rotate-180': showMsgAdvanced }" />
            </button>
            <div v-if="showMsgAdvanced" class="p-3.5 space-y-3 bg-white">
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label class="block text-xs font-medium text-slate-700 mb-1">消息格式</label>
                  <select v-model="msgForm.format" class="input-base text-xs">
                    <option value="markdown">Markdown</option>
                    <option value="text">纯文本 (Text)</option>
                  </select>
                </div>
                <div>
                  <label class="block text-xs font-medium text-slate-700 mb-1">标签（逗号分隔）</label>
                  <input v-model="msgForm.tagsText" class="input-base text-xs" placeholder="nas, test" />
                </div>
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label class="block text-xs font-medium text-slate-700 mb-1">跳转链接</label>
                  <input v-model="msgForm.url" class="input-base text-xs" placeholder="https://..." />
                </div>
                <div>
                  <label class="block text-xs font-medium text-slate-700 mb-1">配图链接</label>
                  <input v-model="msgForm.image_url" class="input-base text-xs" placeholder="https://..." />
                </div>
              </div>
            </div>
          </div>

          <div class="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-end gap-2.5">
            <button
              v-if="!isReadonlyPublic"
              type="button"
              class="btn-secondary"
              :disabled="runningMode !== null || !msgForm.content.trim()"
              @click="runDraftTest"
            >
              <Send class="w-4 h-4" />
              {{ runningMode === 'draft' ? '试发中...' : '临时试发（不保存）' }}
            </button>
            <button
              type="button"
              class="btn-primary"
              :disabled="runningMode !== null || !msgForm.content.trim()"
              @click="saveAndSend"
            >
              <Save v-if="!isReadonlyPublic" class="w-4 h-4" />
              <Send v-else class="w-4 h-4" />
              {{
                runningMode === 'save_send'
                  ? '执行中...'
                  : isReadonlyPublic
                    ? '立即发送'
                    : typeof selectedSource === 'number'
                      ? '更新渠道并发送'
                      : '保存渠道并发送'
              }}
            </button>
          </div>
        </div>

        <!-- Result Panel -->
        <div v-if="sendResult" class="card p-5 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="font-semibold text-slate-900 text-sm">
              {{ sendResult.mode === 'draft' ? '临时试发回执' : '保存并发送回执' }}
            </h3>
            <RouterLink
              v-if="sendResult.messageId"
              to="/logs"
              class="text-xs text-indigo-600 hover:underline inline-flex items-center gap-1"
            >
              在推送记录查看 #{{ sendResult.messageId }}
              <ExternalLink class="w-3.5 h-3.5" />
            </RouterLink>
          </div>

          <div
            class="rounded-lg border p-3.5 text-sm space-y-1.5"
            :class="
              sendResult.success
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : 'bg-rose-50 border-rose-200 text-rose-800'
            "
          >
            <div class="font-semibold flex flex-wrap items-center justify-between gap-2">
              <span class="inline-flex items-center gap-1.5">
                <CheckCircle2 v-if="sendResult.success" class="w-4 h-4 shrink-0" />
                <XCircle v-else class="w-4 h-4 shrink-0" />
                {{
                  sendResult.success
                    ? sendResult.mode === 'draft'
                      ? '临时试发成功！请检查接收端消息'
                      : `已保存渠道「${sendResult.savedChannelName}」并发送成功！`
                    : `发送失败：${sendResult.errorMessage || '未知错误'}`
                }}
              </span>
              <span class="text-xs font-normal opacity-80">
                <template v-if="sendResult.statusCode">HTTP {{ sendResult.statusCode }} · </template>
                耗时 {{ sendResult.durationMs }}ms
              </span>
            </div>
            <pre
              v-if="sendResult.responseBody"
              class="text-xs font-mono whitespace-pre-wrap break-all bg-white/80 rounded p-2.5 max-h-40 overflow-y-auto text-slate-700"
            >{{ sendResult.responseBody }}</pre>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
