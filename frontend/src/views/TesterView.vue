<script setup lang="ts">
import { onMounted, ref, computed, watch } from 'vue'
import {
  Send,
  FlaskConical,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Copy,
  Check,
  Sparkles,
  ExternalLink,
  Terminal,
} from 'lucide-vue-next'
import { apiRequest, getStoredToken } from '@/api/client'
import type { Channel, DeliveryLogItem, InboundEndpoint, MessageItem, WebhookPreset } from '@/types'

type Mode = 'api' | 'webhook' | 'compat'
type CompatProto = 'gotify' | 'bark' | 'serverchan' | 'dingtalk' | 'wecom' | 'feishu' | 'discord' | 'slack'

const mode = ref<Mode>('api')
const channels = ref<Channel[]>([])
const endpoints = ref<InboundEndpoint[]>([])
const presets = ref<WebhookPreset[]>([])
const loadingMeta = ref(false)

// Mode 1: Standard Push API
const apiAuthMode = ref<'session' | 'custom_token'>('session')
const customApiToken = ref('')
const apiDispatchMode = ref<'auto' | 'channels'>('auto')
const selectedChannelIds = ref<number[]>([])
const apiForm = ref({
  title: 'NAS-Notify 全链路测试通知',
  content: '这是一条来自 **发送测试台** 的真实推送，用于验证路由规则、主备故障转移与目标渠道投递是否正常。',
  level: 'info' as 'debug' | 'info' | 'warning' | 'error' | 'critical',
  format: 'markdown' as 'markdown' | 'text',
  tagsText: 'test, nas',
  url: '',
  image_url: '',
})

// Mode 2: Inbound Webhook Endpoint
const selectedEndpointId = ref<number | null>(null)
const webhookPayloadText = ref('{\n  "title": "群晖存储池通知",\n  "content": "测试 Webhook 端点解析与路由转发",\n  "level": "warning"\n}')
const webhookHeadersText = ref('{\n  "x-github-event": "push"\n}')

// Mode 3: Compat Protocols
const compatProto = ref<CompatProto>('gotify')
const compatCredMode = ref<'endpoint' | 'token'>('endpoint')
const compatEndpointId = ref<number | null>(null)
const compatManualToken = ref('')
const compatPayloadText = ref('')

const compatSamples: Record<CompatProto, { name: string; sample: Record<string, any> }> = {
  gotify: {
    name: 'Gotify 协议',
    sample: { title: 'Sonarr 告警测试', message: '新剧集已自动下载并导入媒体库', priority: 5 },
  },
  bark: {
    name: 'Bark 协议',
    sample: { title: '青龙面板任务', body: '每日定时脚本执行完成，无异常', group: 'qinglong', level: 'active' },
  },
  serverchan: {
    name: 'Server酱 协议',
    sample: { title: 'Server酱兼容测试', desp: '### 执行结果\n- 备份文件：32 个\n- 状态：全部成功' },
  },
  dingtalk: {
    name: '钉钉群机器人协议',
    sample: { msgtype: 'markdown', markdown: { title: '钉钉入站测试', text: '### NAS 服务状态\n所有容器运行正常。' } },
  },
  wecom: {
    name: '企业微信机器人协议',
    sample: { msgtype: 'markdown', markdown: { content: '### MoviePilot 整理完成\n电影《星际穿越》已刮削入库。' } },
  },
  feishu: {
    name: '飞书群机器人协议',
    sample: {
      msg_type: 'interactive',
      card: {
        header: { title: { tag: 'plain_text', content: '飞书卡片入站测试' } },
        elements: [{ tag: 'markdown', content: '存储池 SMART 健康检查通过。' }],
      },
    },
  },
  discord: {
    name: 'Discord Webhook 协议',
    sample: {
      username: 'NAS-Bot',
      embeds: [{ title: 'Radarr 入库通知', description: '电影已下载完成', color: 0x3b82f6 }],
    },
  },
  slack: {
    name: 'Slack Webhook 协议',
    sample: {
      text: 'Grafana 监控测试',
      blocks: [
        { type: 'header', text: { type: 'plain_text', text: 'Grafana CPU 告警' } },
        { type: 'section', text: { type: 'mrkdwn', text: '宿主机 CPU 使用率 88%' } },
      ],
    },
  },
}

// Live test result
const sending = ref(false)
const copiedCurl = ref(false)
const result = ref<{
  httpStatus: number
  ok: boolean
  filtered?: boolean
  status: string
  durationMs: number
  messageId: number | null
  rawResponse: string
  errorText?: string
  parsedMessage?: { title?: string; content?: string; level?: string; tags?: string[] } | null
  deliveries: DeliveryLogItem[]
} | null>(null)

const selectedEndpoint = computed(() => endpoints.value.find((e) => e.id === selectedEndpointId.value) || null)
const compatEndpoint = computed(() => endpoints.value.find((e) => e.id === compatEndpointId.value) || null)

const compatCredential = computed(() => {
  if (compatCredMode.value === 'token') return compatManualToken.value.trim()
  return compatEndpoint.value?.endpoint_key || ''
})

function loadCompatSample() {
  const sample = compatSamples[compatProto.value].sample
  const payload = compatProto.value === 'bark' ? { device_key: compatCredential.value || 'YOUR_KEY', ...sample } : sample
  compatPayloadText.value = JSON.stringify(payload, null, 2)
}

watch(compatProto, loadCompatSample)

function loadEndpointPresetSample() {
  const ep = selectedEndpoint.value
  if (!ep) return
  const preset = presets.value.find((p) => p.type === ep.preset_type)
  if (preset) {
    webhookPayloadText.value = JSON.stringify(preset.sample_payload, null, 2)
  }
}

watch(selectedEndpointId, loadEndpointPresetSample)

function fillQuickPreset(kind: 'info' | 'warning' | 'critical') {
  if (kind === 'info') {
    apiForm.value.title = 'NAS 备份任务完成'
    apiForm.value.content = '存储池 `/volume1` 每日增量快照已顺利完成，共同步 **12.4 GB**。'
    apiForm.value.level = 'info'
    apiForm.value.tagsText = 'nas, backup'
  } else if (kind === 'warning') {
    apiForm.value.title = '磁盘空间使用率偏高'
    apiForm.value.content = '存储池 1 剩余空间仅剩 **8.5%**，请及时清理旧归档文件。'
    apiForm.value.level = 'warning'
    apiForm.value.tagsText = 'nas, disk, warning'
  } else {
    apiForm.value.title = '紧急告警：UPS 切换至电池供电'
    apiForm.value.content = '检测到市电中断，群晖 NAS 已切换至 UPS 电池模式，预计剩余供电 18 分钟！'
    apiForm.value.level = 'critical'
    apiForm.value.tagsText = 'nas, ups, critical'
  }
}

function toggleChannelId(id: number) {
  const idx = selectedChannelIds.value.indexOf(id)
  if (idx >= 0) selectedChannelIds.value.splice(idx, 1)
  else selectedChannelIds.value.push(id)
}

function buildCompatTargetUrl(proto: CompatProto, key: string, includeSync: boolean): string {
  const origin = window.location.origin
  const k = encodeURIComponent(key || 'YOUR_KEY')
  const syncSuffix = includeSync ? 'sync=true' : ''
  switch (proto) {
    case 'gotify':
      return `${origin}/compat/gotify/message?token=${k}${syncSuffix ? `&${syncSuffix}` : ''}`
    case 'bark':
      return `${origin}/compat/bark/push${syncSuffix ? `?${syncSuffix}` : ''}`
    case 'serverchan':
      return `${origin}/compat/serverchan/${k}.send${syncSuffix ? `?${syncSuffix}` : ''}`
    case 'dingtalk':
      return `${origin}/compat/dingtalk/robot/send?access_token=${k}${syncSuffix ? `&${syncSuffix}` : ''}`
    case 'wecom':
      return `${origin}/compat/wecom/cgi-bin/webhook/send?key=${k}${syncSuffix ? `&${syncSuffix}` : ''}`
    case 'feishu':
      return `${origin}/compat/feishu/open-apis/bot/v2/hook/${k}${syncSuffix ? `?${syncSuffix}` : ''}`
    case 'discord':
      return `${origin}/compat/discord/api/webhooks/100000/${k}${syncSuffix ? `?${syncSuffix}` : ''}`
    case 'slack':
      return `${origin}/compat/slack/services/T00/B00/${k}${syncSuffix ? `?${syncSuffix}` : ''}`
  }
}

const equivalentCurl = computed(() => {
  const origin = window.location.origin
  if (mode.value === 'api') {
    const tags = apiForm.value.tagsText.split(',').map((s) => s.trim()).filter(Boolean)
    const body: Record<string, any> = {
      title: apiForm.value.title,
      content: apiForm.value.content,
      level: apiForm.value.level,
      format: apiForm.value.format,
      tags,
    }
    if (apiForm.value.url.trim()) body.url = apiForm.value.url.trim()
    if (apiForm.value.image_url.trim()) body.image_url = apiForm.value.image_url.trim()
    if (apiDispatchMode.value === 'channels' && selectedChannelIds.value.length > 0) {
      body.channel_ids = selectedChannelIds.value
    }
    const tokDisplay = apiAuthMode.value === 'custom_token' && customApiToken.value.trim() ? customApiToken.value.trim() : 'YOUR_API_TOKEN'
    return `curl -X POST "${origin}/api/v1/push?sync=true" \\\n  -H "Authorization: Bearer ${tokDisplay}" \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(body)}'`
  }
  if (mode.value === 'webhook') {
    const ep = selectedEndpoint.value
    const key = ep?.endpoint_key || 'YOUR_ENDPOINT_KEY'
    let extraAuth = ''
    if (ep?.auth_type === 'token_header') extraAuth = ' \\\n  -H "X-Webhook-Token: <YOUR_SECRET>"'
    else if (ep?.auth_type === 'hmac_sha256') extraAuth = ' \\\n  -H "X-Signature-256: sha256=<HMAC_HEX>"'
    const querySuffix = ep?.auth_type === 'token_query' ? '?token=<YOUR_SECRET>&sync=true' : '?sync=true'
    const compactPayload = webhookPayloadText.value.replace(/\s+/g, ' ').trim()
    return `curl -X POST "${origin}/hook/${key}${querySuffix}"${extraAuth} \\\n  -H "Content-Type: application/json" \\\n  -d '${compactPayload}'`
  }
  const url = buildCompatTargetUrl(compatProto.value, compatCredential.value || 'YOUR_KEY', true)
  const compactPayload = compatPayloadText.value.replace(/\s+/g, ' ').trim()
  return `curl -X POST "${url}" \\\n  -H "Content-Type: application/json" \\\n  -d '${compactPayload}'`
})

async function fetchMessageDeliveries(messageId: number): Promise<MessageItem | null> {
  try {
    return await apiRequest<MessageItem>(`/api/v1/messages/${messageId}`)
  } catch {
    return null
  }
}

async function runTest() {
  sending.value = true
  result.value = null
  const start = performance.now()

  try {
    if (mode.value === 'api') {
      const tags = apiForm.value.tagsText.split(',').map((s) => s.trim()).filter(Boolean)
      const payload: Record<string, any> = {
        title: apiForm.value.title,
        content: apiForm.value.content,
        level: apiForm.value.level,
        format: apiForm.value.format,
        tags,
        url: apiForm.value.url.trim() || null,
        image_url: apiForm.value.image_url.trim() || null,
        channel_ids: apiDispatchMode.value === 'channels' ? selectedChannelIds.value : null,
      }
      const tokenToUse = apiAuthMode.value === 'custom_token' ? customApiToken.value.trim() : getStoredToken() || ''
      const resp = await fetch('/api/v1/push?sync=true', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(tokenToUse ? { Authorization: `Bearer ${tokenToUse}` } : {}),
        },
        body: JSON.stringify(payload),
      })
      const rawText = await resp.text()
      const dur = Math.round(performance.now() - start)
      let parsed: any = {}
      try {
        parsed = JSON.parse(rawText)
      } catch {
        parsed = {}
      }

      const msgId = typeof parsed.message_id === 'number' ? parsed.message_id : null
      const detail = msgId ? await fetchMessageDeliveries(msgId) : null

      result.value = {
        httpStatus: resp.status,
        ok: resp.ok && (parsed.status === 'success' || parsed.status === 'partial'),
        status: resp.ok ? parsed.status || 'unknown' : 'http_error',
        durationMs: dur,
        messageId: msgId,
        rawResponse: rawText,
        errorText: resp.ok ? undefined : parsed.detail || `HTTP ${resp.status}`,
        parsedMessage: detail ? { title: detail.title, content: detail.content, level: detail.level, tags: detail.tags } : null,
        deliveries: detail?.deliveries || [],
      }
    } else if (mode.value === 'webhook') {
      if (!selectedEndpointId.value) {
        result.value = {
          httpStatus: 0,
          ok: false,
          status: 'error',
          durationMs: 0,
          messageId: null,
          rawResponse: '',
          errorText: '请先选择一个入站 Webhook 端点',
          deliveries: [],
        }
        return
      }
      let payload: any = {}
      let headersObj: Record<string, string> = {}
      try {
        payload = JSON.parse(webhookPayloadText.value)
      } catch {
        payload = { text: webhookPayloadText.value }
      }
      try {
        headersObj = JSON.parse(webhookHeadersText.value)
      } catch {
        headersObj = {}
      }

      const resp = await fetch(`/api/v1/endpoints/${selectedEndpointId.value}/test-send`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${getStoredToken() || ''}`,
        },
        body: JSON.stringify({
          payload,
          raw_body: webhookPayloadText.value,
          headers: headersObj,
        }),
      })
      const rawText = await resp.text()
      const dur = Math.round(performance.now() - start)
      let data: any = {}
      try {
        data = JSON.parse(rawText)
      } catch {
        data = {}
      }

      result.value = {
        httpStatus: resp.status,
        ok: resp.ok && (data.ok === true || data.filtered === true),
        filtered: Boolean(data.filtered),
        status: resp.ok ? data.status || 'unknown' : 'http_error',
        durationMs: dur,
        messageId: data.message_id ?? null,
        rawResponse: rawText,
        errorText: resp.ok ? undefined : data.detail || `HTTP ${resp.status}`,
        parsedMessage: data.message || null,
        deliveries: data.deliveries || [],
      }
    } else {
      const cred = compatCredential.value
      if (!cred) {
        result.value = {
          httpStatus: 0,
          ok: false,
          status: 'error',
          durationMs: 0,
          messageId: null,
          rawResponse: '',
          errorText: '请选择一个入站端点或输入个人 API Token',
          deliveries: [],
        }
        return
      }
      let bodyToSend = compatPayloadText.value
      if (compatProto.value === 'bark') {
        try {
          const obj = JSON.parse(compatPayloadText.value)
          obj.device_key = cred
          bodyToSend = JSON.stringify(obj)
        } catch {
          // keep raw
        }
      }
      const targetUrl = buildCompatTargetUrl(compatProto.value, cred, true)
      const resp = await fetch(targetUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: bodyToSend,
      })
      const rawText = await resp.text()
      const dur = Math.round(performance.now() - start)
      const traceIdHeader = resp.headers.get('x-nas-notify-message-id')
      const traceStatusHeader = resp.headers.get('x-nas-notify-status')
      const msgId = traceIdHeader && /^\d+$/.test(traceIdHeader) ? Number(traceIdHeader) : null
      const detail = msgId ? await fetchMessageDeliveries(msgId) : null
      const finalStatus = traceStatusHeader || detail?.status || (resp.ok ? 'success' : 'http_error')

      let errMsg: string | undefined
      if (!resp.ok) {
        try {
          errMsg = JSON.parse(rawText).detail || `HTTP ${resp.status}`
        } catch {
          errMsg = rawText || `HTTP ${resp.status}`
        }
      }

      result.value = {
        httpStatus: resp.status,
        ok: resp.ok && (finalStatus === 'success' || finalStatus === 'partial'),
        status: finalStatus,
        durationMs: dur,
        messageId: msgId,
        rawResponse: rawText,
        errorText: errMsg,
        parsedMessage: detail ? { title: detail.title, content: detail.content, level: detail.level, tags: detail.tags } : null,
        deliveries: detail?.deliveries || [],
      }
    }
  } catch (e: any) {
    result.value = {
      httpStatus: 0,
      ok: false,
      status: 'error',
      durationMs: Math.round(performance.now() - start),
      messageId: null,
      rawResponse: '',
      errorText: e.message || '请求执行失败',
      deliveries: [],
    }
  } finally {
    sending.value = false
  }
}

async function copyCurl() {
  await navigator.clipboard.writeText(equivalentCurl.value)
  copiedCurl.value = true
  setTimeout(() => (copiedCurl.value = false), 1500)
}

function statusBadge(s: string) {
  if (s === 'success') return { text: '投递成功', cls: 'bg-emerald-50 border-emerald-200 text-emerald-800' }
  if (s === 'partial') return { text: '部分成功', cls: 'bg-amber-50 border-amber-200 text-amber-800' }
  if (s === 'no_route') return { text: '未命中路由规则', cls: 'bg-amber-50 border-amber-200 text-amber-800' }
  if (s === 'ignored') return { text: '已被模板过滤丢弃', cls: 'bg-slate-100 border-slate-200 text-slate-700' }
  return { text: '发送失败', cls: 'bg-rose-50 border-rose-200 text-rose-800' }
}

onMounted(async () => {
  loadingMeta.value = true
  try {
    const [chList, epList, presetList] = await Promise.all([
      apiRequest<Channel[]>('/api/v1/channels'),
      apiRequest<InboundEndpoint[]>('/api/v1/endpoints'),
      apiRequest<WebhookPreset[]>('/api/v1/endpoints/presets'),
    ])
    channels.value = chList
    endpoints.value = epList
    presets.value = presetList
    if (epList.length > 0) {
      selectedEndpointId.value = epList[0].id
      compatEndpointId.value = epList[0].id
    }
    loadCompatSample()
  } finally {
    loadingMeta.value = false
  }
})
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-bold text-slate-900 flex items-center gap-2">
        <FlaskConical class="w-6 h-6 text-indigo-600" />
        发送测试台
      </h1>
      <p class="text-sm text-slate-500 mt-0.5">
        完成渠道、端点与路由配置后，在此对三大发送入口发起真实同步测试，即时查看路由分发、主备故障转移与渠道回执
      </p>
    </div>

    <!-- Mode Switch Tabs -->
    <div class="border-b border-slate-200 flex flex-wrap gap-6">
      <button
        type="button"
        class="pb-2.5 text-sm font-semibold border-b-2 transition"
        :class="mode === 'api' ? 'border-indigo-600 text-indigo-600' : 'border-transparent text-slate-500 hover:text-slate-800'"
        @click="mode = 'api'; result = null"
      >
        标准推送 API (/api/v1/push)
      </button>
      <button
        type="button"
        class="pb-2.5 text-sm font-semibold border-b-2 transition"
        :class="mode === 'webhook' ? 'border-indigo-600 text-indigo-600' : 'border-transparent text-slate-500 hover:text-slate-800'"
        @click="mode = 'webhook'; result = null"
      >
        入站 Webhook 端点 (/hook)
      </button>
      <button
        type="button"
        class="pb-2.5 text-sm font-semibold border-b-2 transition"
        :class="mode === 'compat' ? 'border-indigo-600 text-indigo-600' : 'border-transparent text-slate-500 hover:text-slate-800'"
        @click="mode = 'compat'; result = null"
      >
        第三方兼容协议 (/compat/*)
      </button>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <!-- Left: Request Composer -->
      <div class="card p-5 space-y-4 lg:col-span-6">
        <!-- TAB 1: Standard Push API -->
        <template v-if="mode === 'api'">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-xs font-semibold text-slate-700">快捷场景填充</span>
            <div class="flex gap-1.5">
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="fillQuickPreset('info')">常规通知</button>
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="fillQuickPreset('warning')">磁盘告警</button>
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="fillQuickPreset('critical')">严重故障</button>
            </div>
          </div>

          <div class="rounded-lg bg-slate-50 border border-slate-200 p-3 space-y-2.5">
            <div class="text-xs font-medium text-slate-700">鉴权方式</div>
            <div class="flex flex-wrap gap-3 text-xs">
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="apiAuthMode" type="radio" value="session" class="text-indigo-600" />
                当前登录态（免填 Token）
              </label>
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="apiAuthMode" type="radio" value="custom_token" class="text-indigo-600" />
                指定 API Token（验证令牌本身）
              </label>
            </div>
            <input
              v-if="apiAuthMode === 'custom_token'"
              v-model="customApiToken"
              class="input-base font-mono text-xs"
              placeholder="粘贴 nn_xxxx 个人 API Token"
            />
          </div>

          <div class="rounded-lg bg-slate-50 border border-slate-200 p-3 space-y-2.5">
            <div class="text-xs font-medium text-slate-700">目标分发策略</div>
            <div class="flex flex-wrap gap-3 text-xs">
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="apiDispatchMode" type="radio" value="auto" class="text-indigo-600" />
                按「路由规则」自动匹配（含主备转移）
              </label>
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="apiDispatchMode" type="radio" value="channels" class="text-indigo-600" />
                手动指定目标渠道直发
              </label>
            </div>
            <div v-if="apiDispatchMode === 'channels'" class="flex flex-wrap gap-2 pt-1">
              <span v-if="channels.length === 0" class="text-xs text-amber-700">暂无可用渠道，请先前往「推送渠道」创建</span>
              <button
                v-for="ch in channels"
                :key="ch.id"
                type="button"
                class="rounded-md px-2.5 py-1 text-xs border transition"
                :class="
                  selectedChannelIds.includes(ch.id)
                    ? 'bg-indigo-50 border-indigo-500 text-indigo-700 font-medium'
                    : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                "
                @click="toggleChannelId(ch.id)"
              >
                {{ ch.name }}
              </button>
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="sm:col-span-2">
              <label class="block text-xs font-medium text-slate-700 mb-1">消息标题</label>
              <input v-model="apiForm.title" class="input-base" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">告警级别</label>
              <select v-model="apiForm.level" class="input-base">
                <option value="debug">debug</option>
                <option value="info">info</option>
                <option value="warning">warning</option>
                <option value="error">error</option>
                <option value="critical">critical</option>
              </select>
            </div>
          </div>

          <div>
            <label class="block text-xs font-medium text-slate-700 mb-1">消息正文 *</label>
            <textarea v-model="apiForm.content" rows="4" class="input-base" />
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">标签（逗号分隔）</label>
              <input v-model="apiForm.tagsText" class="input-base text-xs" placeholder="nas, disk, alert" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">消息格式</label>
              <select v-model="apiForm.format" class="input-base text-xs">
                <option value="markdown">Markdown</option>
                <option value="text">纯文本 (Text)</option>
              </select>
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">跳转链接（可选）</label>
              <input v-model="apiForm.url" class="input-base text-xs" placeholder="https://..." />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">配图链接（可选）</label>
              <input v-model="apiForm.image_url" class="input-base text-xs" placeholder="https://..." />
            </div>
          </div>
        </template>

        <!-- TAB 2: Inbound Webhook Endpoint -->
        <template v-else-if="mode === 'webhook'">
          <div v-if="endpoints.length === 0" class="rounded-lg bg-amber-50 border border-amber-200 p-4 text-xs text-amber-800">
            尚未创建入站 Webhook 端点。请先前往
            <RouterLink to="/endpoints" class="underline font-medium">「入站端点与调试」</RouterLink>
            创建一个端点后再来测试。
          </div>
          <template v-else>
            <div class="flex items-end gap-2">
              <div class="flex-1">
                <label class="block text-xs font-medium text-slate-700 mb-1">选择目标入站端点</label>
                <select v-model="selectedEndpointId" class="input-base text-xs">
                  <option v-for="ep in endpoints" :key="ep.id" :value="ep.id">
                    {{ ep.name }}（{{ ep.preset_type }} · 鉴权: {{ ep.auth_type }}）
                  </option>
                </select>
              </div>
              <button type="button" class="btn-secondary !py-2 text-xs shrink-0" @click="loadEndpointPresetSample">
                <Sparkles class="w-3.5 h-3.5" />
                载入预设示例
              </button>
            </div>

            <div v-if="selectedEndpoint" class="text-xs text-slate-500 bg-slate-50 rounded-lg px-3 py-2 border border-slate-200 break-all">
              真实入站地址：<code>/hook/{{ selectedEndpoint.endpoint_key }}</code>
              （服务端测试代理会自动处理该端点配置的加密鉴权）
            </div>

            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">模拟入站 JSON Payload</label>
              <textarea v-model="webhookPayloadText" rows="8" class="input-base font-mono text-xs" />
            </div>

            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">附加模拟请求头 JSON（可选）</label>
              <textarea v-model="webhookHeadersText" rows="3" class="input-base font-mono text-xs" />
            </div>
          </template>
        </template>

        <!-- TAB 3: Compat Protocols -->
        <template v-else>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">选择兼容协议</label>
              <select v-model="compatProto" class="input-base text-xs">
                <option v-for="(cfg, key) in compatSamples" :key="key" :value="key">{{ cfg.name }}</option>
              </select>
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">凭证来源</label>
              <select v-model="compatCredMode" class="input-base text-xs">
                <option value="endpoint">入站端点 endpoint_key（按端点路由）</option>
                <option value="token">个人 API Token（通用路由）</option>
              </select>
            </div>
          </div>

          <div v-if="compatCredMode === 'endpoint'">
            <label class="block text-xs font-medium text-slate-700 mb-1">绑定入站端点</label>
            <select v-if="endpoints.length > 0" v-model="compatEndpointId" class="input-base text-xs">
              <option v-for="ep in endpoints" :key="ep.id" :value="ep.id">{{ ep.name }}</option>
            </select>
            <div v-else class="text-xs text-amber-700 bg-amber-50 p-2.5 rounded-lg">
              暂无入站端点，请切换为「个人 API Token」或先创建入站端点。
            </div>
          </div>
          <div v-else>
            <label class="block text-xs font-medium text-slate-700 mb-1">个人 API Token</label>
            <input v-model="compatManualToken" class="input-base font-mono text-xs" placeholder="粘贴 nn_xxxx 令牌" />
          </div>

          <div>
            <div class="flex items-center justify-between mb-1">
              <label class="text-xs font-medium text-slate-700">协议请求体 JSON</label>
              <button type="button" class="text-xs text-indigo-600 hover:underline" @click="loadCompatSample">重置默认示例</button>
            </div>
            <textarea v-model="compatPayloadText" rows="8" class="input-base font-mono text-xs" />
          </div>
        </template>

        <div class="pt-2 flex items-center justify-between gap-3 border-t border-slate-100">
          <span class="text-xs text-slate-400">测试将真实触发下游渠道推送并记入「推送记录」</span>
          <button
            type="button"
            class="btn-primary shrink-0"
            :disabled="sending || (mode === 'webhook' && !selectedEndpointId)"
            @click="runTest"
          >
            <Send class="w-4 h-4" />
            {{ sending ? '发送中...' : '立即发送测试' }}
          </button>
        </div>
      </div>

      <!-- Right: Live Execution Results & Timeline -->
      <div class="space-y-4 lg:col-span-6">
        <div class="card p-5 space-y-4">
          <div class="flex items-center justify-between">
            <h2 class="font-semibold text-slate-900 text-sm">实时执行结果与投递时间线</h2>
            <RouterLink
              v-if="result?.messageId"
              to="/logs"
              class="text-xs text-indigo-600 hover:underline inline-flex items-center gap-1"
            >
              在推送记录中查看 #{{ result.messageId }}
              <ExternalLink class="w-3.5 h-3.5" />
            </RouterLink>
          </div>

          <div v-if="!result && !sending" class="py-12 text-center text-sm text-slate-400">
            在左侧填写测试内容后点击「立即发送测试」，这里将实时显示接口回执与每个渠道的投递详情
          </div>

          <div v-else-if="sending" class="py-12 text-center text-sm text-indigo-600">
            正在同步执行解析、路由匹配与下游渠道发送...
          </div>

          <template v-else-if="result">
            <!-- Status Banner -->
            <div class="rounded-lg border p-3.5 flex flex-wrap items-center justify-between gap-2 text-sm" :class="statusBadge(result.status).cls">
              <div class="font-semibold flex items-center gap-1.5">
                <CheckCircle2 v-if="result.ok && !result.filtered" class="w-4 h-4" />
                <AlertTriangle v-else-if="result.status === 'no_route' || result.filtered" class="w-4 h-4" />
                <XCircle v-else class="w-4 h-4" />
                {{ statusBadge(result.status).text }}
                <span v-if="result.errorText" class="font-normal text-xs">({{ result.errorText }})</span>
              </div>
              <div class="text-xs opacity-80 flex items-center gap-3">
                <span v-if="result.httpStatus">HTTP {{ result.httpStatus }}</span>
                <span>耗时 {{ result.durationMs }}ms</span>
              </div>
            </div>

            <div v-if="result.status === 'no_route'" class="rounded-lg bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
              消息已成功接收，但当前没有启用中的「路由规则」匹配它。请前往
              <RouterLink to="/rules" class="underline font-medium">「路由规则」</RouterLink>
              创建兜底规则或调整匹配条件。
            </div>

            <!-- Parsed Normalized Message -->
            <div v-if="result.parsedMessage" class="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 space-y-1.5">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-semibold text-slate-800">{{ result.parsedMessage.title || '(无标题)' }}</span>
                <span class="rounded bg-indigo-100 text-indigo-700 px-1.5 py-0.5 text-[10px] uppercase font-medium">
                  {{ result.parsedMessage.level }}
                </span>
              </div>
              <pre class="text-xs text-slate-600 whitespace-pre-wrap break-words">{{ result.parsedMessage.content }}</pre>
              <div v-if="result.parsedMessage.tags?.length" class="flex flex-wrap gap-1 pt-1">
                <span v-for="t in result.parsedMessage.tags" :key="t" class="rounded bg-white border border-slate-200 px-1.5 py-0.5 text-[10px] text-slate-600">
                  #{{ t }}
                </span>
              </div>
            </div>

            <!-- Delivery Timeline -->
            <div v-if="result.deliveries.length > 0" class="space-y-2">
              <div class="text-xs font-semibold text-slate-700">下游渠道投递明细 ({{ result.deliveries.length }})</div>
              <div
                v-for="d in result.deliveries"
                :key="d.id"
                class="rounded-lg border p-3 space-y-1.5 text-xs"
                :class="d.status === 'success' ? 'border-emerald-200 bg-emerald-50/40' : 'border-rose-200 bg-rose-50/40'"
              >
                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-1.5 font-medium text-slate-900">
                    <CheckCircle2 v-if="d.status === 'success'" class="w-4 h-4 text-emerald-600" />
                    <XCircle v-else class="w-4 h-4 text-rose-600" />
                    <span>{{ d.channel_name }}</span>
                    <span v-if="d.is_fallback" class="rounded bg-amber-100 text-amber-800 px-1.5 py-0.5 text-[10px]">备用故障转移</span>
                  </div>
                  <span class="text-slate-500">{{ d.duration_ms }}ms · 尝试 {{ d.attempt_count }} 次</span>
                </div>
                <div v-if="d.error_message" class="text-rose-700 font-medium">错误：{{ d.error_message }}</div>
                <pre v-if="d.response_body" class="bg-white/80 rounded p-2 font-mono text-[11px] whitespace-pre-wrap break-all max-h-24 overflow-y-auto">{{ d.response_body }}</pre>
              </div>
            </div>

            <!-- Raw Interface Response -->
            <details v-if="result.rawResponse" class="pt-1">
              <summary class="text-xs text-slate-500 cursor-pointer hover:text-slate-800">查看接口原始返回内容</summary>
              <pre class="mt-2 bg-slate-900 text-slate-100 rounded-lg p-3 text-[11px] font-mono whitespace-pre-wrap break-all max-h-36 overflow-y-auto">{{ result.rawResponse }}</pre>
            </details>
          </template>
        </div>

        <!-- Equivalent cURL Card -->
        <div class="card p-5 space-y-2.5">
          <div class="flex items-center justify-between">
            <span class="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
              <Terminal class="w-4 h-4 text-indigo-600" />
              等价 cURL 复现命令
            </span>
            <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="copyCurl">
              <Check v-if="copiedCurl" class="w-3.5 h-3.5 text-emerald-600" />
              <Copy v-else class="w-3.5 h-3.5" />
              {{ copiedCurl ? '已复制' : '复制 cURL' }}
            </button>
          </div>
          <pre class="bg-slate-900 text-slate-100 rounded-lg p-3.5 text-[11px] font-mono overflow-x-auto whitespace-pre-wrap break-all">{{ equivalentCurl }}</pre>
        </div>
      </div>
    </div>
  </div>
</template>
