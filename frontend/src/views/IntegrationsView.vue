<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { Copy, Check, Plug, Terminal, Server, ArrowUpRight } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import type { InboundEndpoint } from '@/types'

const endpoints = ref<InboundEndpoint[]>([])
const loading = ref(false)
const activeTab = ref<'protocols' | 'apps' | 'sdk'>('protocols')

const hostMode = ref<'current' | 'docker' | 'custom'>('current')
const customBaseUrl = ref('http://192.168.1.10:8080')

const credMode = ref<'endpoint' | 'token'>('endpoint')
const selectedEndpointId = ref<number | null>(null)
const manualToken = ref('')
const copiedKey = ref('')

const baseUrl = computed(() => {
  if (hostMode.value === 'docker') return 'http://nas-notify:8080'
  if (hostMode.value === 'custom') return (customBaseUrl.value || 'http://192.168.1.10:8080').replace(/\/+$/, '')
  return window.location.origin
})

const selectedEndpoint = computed(() => endpoints.value.find((e) => e.id === selectedEndpointId.value) || null)

const credential = computed(() => {
  if (credMode.value === 'token') {
    return manualToken.value.trim() || 'YOUR_API_TOKEN'
  }
  return selectedEndpoint.value?.endpoint_key || 'YOUR_ENDPOINT_KEY'
})

const compatProtocols = computed(() => {
  const b = baseUrl.value
  const k = credential.value
  return [
    {
      id: 'gotify',
      name: 'Gotify 兼容协议',
      badge: '强烈推荐',
      apps: 'Sonarr / Radarr / Prowlarr / Uptime Kuma / Watchtower / 青龙面板',
      fields: [
        { label: 'Gotify Server URL', value: `${b}/compat/gotify` },
        { label: 'App Token', value: k },
        { label: '完整推送地址', value: `${b}/compat/gotify/message?token=${k}` },
      ],
      curl: `curl -X POST "${b}/compat/gotify/message?token=${k}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"title":"测试标题","message":"来自 Gotify 协议的测试消息","priority":5}'`,
    },
    {
      id: 'bark',
      name: 'Bark 兼容协议',
      badge: '极简 URL',
      apps: '青龙面板 / MoviePilot / 快捷指令 / Shell 脚本',
      fields: [
        { label: 'Bark 服务器地址', value: `${b}/compat/bark` },
        { label: 'Device Key', value: k },
        { label: 'GET 快捷推送地址', value: `${b}/compat/bark/${k}/标题/正文内容?group=nas` },
      ],
      curl: `curl -X POST "${b}/compat/bark/push" \\\n  -H "Content-Type: application/json" \\\n  -d '{"device_key":"${k}","title":"测试标题","body":"来自 Bark 协议的消息","group":"nas"}'`,
    },
    {
      id: 'serverchan',
      name: 'Server酱 兼容协议',
      badge: '国内脚本常用',
      apps: '青龙面板 / 签到脚本 / 各类开源工具',
      fields: [{ label: '推送地址 (.send)', value: `${b}/compat/serverchan/${k}.send` }],
      curl: `curl -X POST "${b}/compat/serverchan/${k}.send" \\\n  -H "Content-Type: application/json" \\\n  -d '{"title":"测试标题","desp":"**Markdown 正文**"}'`,
    },
    {
      id: 'wecom',
      name: '企业微信机器人 Webhook 兼容',
      badge: 'Webhook 劫持',
      apps: 'MoviePilot / 各类仅内置企微机器人的国内容器',
      fields: [{ label: 'Webhook URL', value: `${b}/compat/wecom/cgi-bin/webhook/send?key=${k}` }],
      curl: `curl -X POST "${b}/compat/wecom/cgi-bin/webhook/send?key=${k}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"msgtype":"markdown","markdown":{"content":"### 测试\\n来自企微兼容入站"}}'`,
    },
    {
      id: 'dingtalk',
      name: '钉钉群机器人 Webhook 兼容',
      badge: 'Webhook 劫持',
      apps: '各类仅内置钉钉群机器人的国内应用',
      fields: [{ label: 'Webhook URL', value: `${b}/compat/dingtalk/robot/send?access_token=${k}` }],
      curl: `curl -X POST "${b}/compat/dingtalk/robot/send?access_token=${k}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"msgtype":"markdown","markdown":{"title":"钉钉入站","text":"**测试正文**"}}'`,
    },
    {
      id: 'feishu',
      name: '飞书群机器人 Webhook 兼容',
      badge: 'Webhook 劫持',
      apps: '各类仅内置飞书 Webhook 的运维/CI 工具',
      fields: [{ label: 'Webhook URL', value: `${b}/compat/feishu/open-apis/bot/v2/hook/${k}` }],
      curl: `curl -X POST "${b}/compat/feishu/open-apis/bot/v2/hook/${k}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"msg_type":"text","content":{"text":"来自飞书兼容入站的测试"}}'`,
    },
    {
      id: 'discord',
      name: 'Discord Webhook 兼容',
      badge: '海外应用常用',
      apps: '海外 Docker 应用 / 影音工具 / 游戏服务端',
      fields: [{ label: 'Webhook URL（兼容两段校验）', value: `${b}/compat/discord/api/webhooks/100000/${k}` }],
      curl: `curl -X POST "${b}/compat/discord/api/webhooks/100000/${k}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"embeds":[{"title":"Discord 入站测试","description":"正常接收"}]}'`,
    },
    {
      id: 'slack',
      name: 'Slack Incoming Webhook 兼容',
      badge: '监控工具常用',
      apps: 'Grafana / GitLab / Prometheus / 海外监控工具',
      fields: [{ label: 'Webhook URL（兼容三段校验）', value: `${b}/compat/slack/services/T00/B00/${k}` }],
      curl: `curl -X POST "${b}/compat/slack/services/T00/B00/${k}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"text":"来自 Slack 兼容入站的测试消息"}'`,
    },
  ]
})

const nasAppGuides = computed(() => {
  const b = baseUrl.value
  const k = credential.value
  const hostNoProto = b.replace(/^https?:\/\//, '')
  const isHttps = b.startsWith('https://')
  return [
    {
      id: 'synology',
      name: '群晖 DSM 系统通知',
      category: 'NAS 系统',
      method: '自定义 Webhook（预设：synology_dsm）',
      steps: '控制面板 → 通知设置 → Webhook → 新增自定义供应商 → 选择 HTTP POST 与 JSON，将下方地址填入 Webhook URL。',
      snippet: `# 建议先在「入站端点」新建预设为 [群晖 DSM Webhook] 的端点\nURL: ${b}/hook/${k}\n请求体模板: {"title": "群晖通知", "text": "@@TEXT@@"}`,
    },
    {
      id: 'emby',
      name: 'Emby / Jellyfin',
      category: '影音媒体',
      method: 'Webhook 插件（预设：emby_jellyfin）',
      steps: '安装官方 Webhook 插件 → 添加目的地，填入下方入站端点 URL（自动过滤高频播放进度事件）。',
      snippet: `# 建议在「入站端点」选择预设 [Emby / Jellyfin 媒体通知]\nWebhook URL: ${b}/hook/${k}`,
    },
    {
      id: 'arr',
      name: 'Sonarr / Radarr / Prowlarr',
      category: '影音媒体',
      method: 'Gotify 零代码兼容',
      steps: 'Settings → Connect → 添加 Gotify，按以下参数填写即可通过内置 Test 按钮验证。',
      snippet: `Gotify Server: ${b}/compat/gotify\nApp Token:     ${k}`,
    },
    {
      id: 'qbittorrent',
      name: 'qBittorrent 下载完成通知',
      category: '下载工具',
      method: '下载完成运行外部程序 (Shell + Bark 兼容)',
      steps: '设置 → 下载 → 勾选「Torrent 完成时运行外部程序」，粘贴下方命令（需容器内包含 curl）。',
      snippet: `curl -sS -X POST "${b}/compat/bark/push" -H "Content-Type: application/json" -d "{\\"device_key\\":\\"${k}\\",\\"title\\":\\"下载完成\\",\\"body\\":\\"%N (%Z bytes)\\",\\"group\\":\\"qbittorrent\\"}"`,
    },
    {
      id: 'moviepilot',
      name: 'MoviePilot',
      category: '影音媒体',
      method: '企业微信机器人兼容 或 Bark 兼容',
      steps: '在 MoviePilot 通知渠道中启用 Bark 或自定义 Webhook，填入以下地址即可由 nas-notify 统一转发到微信/钉钉/飞书。',
      snippet: `# 方式一（Bark 渠道）\nBARK_SERVER: ${b}/compat/bark\nBARK_KEY:    ${k}\n\n# 方式二（企微机器人 Webhook）\nURL: ${b}/compat/wecom/cgi-bin/webhook/send?key=${k}`,
    },
    {
      id: 'qinglong',
      name: '青龙面板 (QingLong)',
      category: '自动化脚本',
      method: 'Gotify / Bark / Server酱 环境变量',
      steps: '在青龙面板「配置文件 (config.sh)」或「环境变量」中配置任意一种内置推送，即可全部收口至 nas-notify。',
      snippet: `# 推荐方式：Gotify\nexport GOTIFY_URL="${b}/compat/gotify"\nexport GOTIFY_TOKEN="${k}"\nexport GOTIFY_PRIORITY="5"\n\n# 或使用 Bark\nexport BARK_PUSH="${b}/compat/bark/${k}"`,
    },
    {
      id: 'uptime-kuma',
      name: 'Uptime Kuma',
      category: '监控运维',
      method: 'Webhook（预设：uptime_kuma）或 Gotify 兼容',
      steps: '通知设置中新建 Webhook（自动识别 UP/DOWN 状态）或直接选择 Gotify 填写地址。',
      snippet: `# 方式一：Webhook 预设 [Uptime Kuma 监控告警]\nPost URL: ${b}/hook/${k}\n\n# 方式二：Gotify\nServer URL: ${b}/compat/gotify\nApplication Token: ${k}`,
    },
    {
      id: 'watchtower',
      name: 'Watchtower Docker 自动更新',
      category: '监控运维',
      method: 'Shoutrrr Gotify URL',
      steps: '在 Watchtower 容器环境变量中添加 WATCHTOWER_NOTIFICATIONS 与 WATCHTOWER_NOTIFICATION_URL。',
      snippet: `WATCHTOWER_NOTIFICATIONS=shoutrrr\nWATCHTOWER_NOTIFICATION_URL=gotify://${hostNoProto}/compat/gotify/${k}${isHttps ? '' : '?disabletls=yes'}`,
    },
    {
      id: 'script',
      name: '自定义 Shell / Python 脚本',
      category: '脚本接入',
      method: '标准 REST API (/api/v1/push)',
      steps: '在「API 密钥」页面创建个人 Token 后，通过 POST JSON 或 GET 参数发送（支持 level/tags/url）。',
      snippet: `# Python 示例\nimport urllib.request, json\nreq = urllib.request.Request(\n    "${b}/api/v1/push",\n    data=json.dumps({"title": "NAS 脚本提醒", "content": "备份已完成", "level": "info"}).encode(),\n    headers={"Authorization": "Bearer ${credMode.value === 'token' ? k : 'YOUR_API_TOKEN'}", "Content-Type": "application/json"},\n)\nurllib.request.urlopen(req, timeout=10)`,
    },
  ]
})

const sdkSnippets = computed(() => {
  const b = baseUrl.value
  const k = credential.value
  const isEp = credMode.value === 'endpoint'
  const pyInit = isEp
    ? `client = NasNotifyClient(\n    "${b}",\n    endpoint_key="${k}",\n    fail_silently=True,\n)`
    : `client = NasNotifyClient(\n    "${b}",\n    token="${k}",\n    fail_silently=True,\n)`
  const jsInit = isEp
    ? `const client = new NasNotifyClient({\n  baseUrl: '${b}',\n  endpointKey: '${k}',\n  failSilently: true,\n})`
    : `const client = new NasNotifyClient({\n  baseUrl: '${b}',\n  token: '${k}',\n  failSilently: true,\n})`

  return {
    pyDownload: `curl -fsSLO "${b}/sdk/python/nas_notify_sdk.py"`,
    pyUsage: `from nas_notify_sdk import NasNotifyClient, NasNotifyLogHandler\nimport logging\n\n${pyInit}\n\n# 1. 发送普通/告警通知\nclient.info("每日数据库快照已完成", title="NAS 备份", tags=["backup"])\nclient.error("存储池温度超过阈值", title="硬件告警")\n\n# 2. 监控定时任务（失败自动附带 Traceback 告警，成功可选汇报耗时）\nwith client.watch_task("夜间同步任务", notify_on_success=True):\n    run_sync()\n\n# 3. 挂载到标准 logging（ERROR 及以上自动推送）\nlogging.getLogger().addHandler(NasNotifyLogHandler(client, level=logging.ERROR))`,
    jsDownload: `curl -fsSLO "${b}/sdk/js/nas-notify-sdk.mjs"\ncurl -fsSLO "${b}/sdk/js/nas-notify-sdk.d.ts"   # TypeScript 类型（可选）`,
    jsUsage: `import { NasNotifyClient } from './nas-notify-sdk.mjs'\n\n${jsInit}\n\n// 1. 发送通知\nawait client.info('影片整理入库完成', { title: '媒体服务', tags: ['media'] })\n\n// 2. 包装异步任务（异常自动上报堆栈，可选成功汇报耗时）\nawait client.watchTask('每小时巡检', async () => {\n  await checkServices()\n}, { notifyOnSuccess: false })`,
    envSnippet: isEp
      ? `NAS_NOTIFY_URL=${b}\nNAS_NOTIFY_ENDPOINT_KEY=${k}\n# 如开启了 HMAC-SHA256 鉴权：\n# NAS_NOTIFY_ENDPOINT_SECRET=your_endpoint_secret`
      : `NAS_NOTIFY_URL=${b}\nNAS_NOTIFY_TOKEN=${k}`,
  }
})

async function loadEndpoints() {
  loading.value = true
  try {
    endpoints.value = await apiRequest<InboundEndpoint[]>('/api/v1/endpoints')
    if (endpoints.value.length > 0 && !selectedEndpointId.value) {
      selectedEndpointId.value = endpoints.value[0].id
    }
  } finally {
    loading.value = false
  }
}

async function copyText(text: string, key: string) {
  await navigator.clipboard.writeText(text)
  copiedKey.value = key
  setTimeout(() => {
    if (copiedKey.value === key) copiedKey.value = ''
  }, 1500)
}

onMounted(loadEndpoints)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">应用接入中心</h1>
        <p class="text-sm text-slate-500 mt-0.5">
          将 NAS 中的其他容器、系统服务与脚本对接到本系统，支持 8 种第三方推送协议零代码兼容接入
        </p>
      </div>
      <RouterLink to="/endpoints" class="btn-secondary">
        管理入站端点
        <ArrowUpRight class="w-4 h-4" />
      </RouterLink>
    </div>

    <!-- Context Configurator -->
    <div class="card p-5 space-y-4">
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <!-- Base URL selection -->
        <div class="space-y-2">
          <label class="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
            <Server class="w-4 h-4 text-indigo-600" />
            1. 选择 NAS 应用访问本服务的地址模式
          </label>
          <div class="flex flex-wrap gap-2">
            <button
              type="button"
              class="px-3 py-1.5 rounded-lg text-xs font-medium border transition"
              :class="hostMode === 'current' ? 'bg-indigo-50 border-indigo-500 text-indigo-700' : 'bg-white border-slate-200 text-slate-600'"
              @click="hostMode = 'current'"
            >
              当前访问地址
            </button>
            <button
              type="button"
              class="px-3 py-1.5 rounded-lg text-xs font-medium border transition"
              :class="hostMode === 'docker' ? 'bg-indigo-50 border-indigo-500 text-indigo-700' : 'bg-white border-slate-200 text-slate-600'"
              @click="hostMode = 'docker'"
            >
              Docker 容器内网 (http://nas-notify:8080)
            </button>
            <button
              type="button"
              class="px-3 py-1.5 rounded-lg text-xs font-medium border transition"
              :class="hostMode === 'custom' ? 'bg-indigo-50 border-indigo-500 text-indigo-700' : 'bg-white border-slate-200 text-slate-600'"
              @click="hostMode = 'custom'"
            >
              自定义 NAS 局域网 IP
            </button>
          </div>
          <input
            v-if="hostMode === 'custom'"
            v-model="customBaseUrl"
            class="input-base text-xs font-mono"
            placeholder="http://192.168.1.10:8080"
          />
          <p class="text-xs text-slate-500">
            同 Docker 桥接网络内的容器推荐使用 <code class="text-indigo-600">http://nas-notify:8080</code>，宿主机或群晖 DSM 请使用局域网 IP。
          </p>
        </div>

        <!-- Credential selection -->
        <div class="space-y-2">
          <label class="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
            <Plug class="w-4 h-4 text-indigo-600" />
            2. 绑定接入凭证（用于路由归属与鉴权）
          </label>
          <div class="flex flex-wrap gap-2">
            <button
              type="button"
              class="px-3 py-1.5 rounded-lg text-xs font-medium border transition"
              :class="credMode === 'endpoint' ? 'bg-indigo-50 border-indigo-500 text-indigo-700' : 'bg-white border-slate-200 text-slate-600'"
              @click="credMode = 'endpoint'"
            >
              入站端点 endpoint_key（推荐，可按应用路由）
            </button>
            <button
              type="button"
              class="px-3 py-1.5 rounded-lg text-xs font-medium border transition"
              :class="credMode === 'token' ? 'bg-indigo-50 border-indigo-500 text-indigo-700' : 'bg-white border-slate-200 text-slate-600'"
              @click="credMode = 'token'"
            >
              个人 API Token（通用路由）
            </button>
          </div>

          <template v-if="credMode === 'endpoint'">
            <select v-if="endpoints.length > 0" v-model="selectedEndpointId" class="input-base text-xs">
              <option v-for="ep in endpoints" :key="ep.id" :value="ep.id">
                {{ ep.name }}（{{ ep.endpoint_key.slice(0, 10) }}...）
              </option>
            </select>
            <div v-else class="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              尚未创建入站端点，当前使用占位符预览。请先前往
              <RouterLink to="/endpoints" class="underline font-medium">「入站端点与调试」</RouterLink>
              创建一个端点。
            </div>
          </template>
          <input
            v-else
            v-model="manualToken"
            class="input-base text-xs font-mono"
            placeholder="粘贴在「API 密钥」页生成的 nn_xxxx 令牌"
          />
        </div>
      </div>
    </div>

    <!-- Tabs -->
    <div class="border-b border-slate-200 flex gap-6">
      <button
        type="button"
        class="pb-2.5 text-sm font-semibold border-b-2 transition"
        :class="activeTab === 'protocols' ? 'border-indigo-600 text-indigo-600' : 'border-transparent text-slate-500 hover:text-slate-800'"
        @click="activeTab = 'protocols'"
      >
        第三方协议兼容入口（8 种）
      </button>
      <button
        type="button"
        class="pb-2.5 text-sm font-semibold border-b-2 transition"
        :class="activeTab === 'apps' ? 'border-indigo-600 text-indigo-600' : 'border-transparent text-slate-500 hover:text-slate-800'"
        @click="activeTab = 'apps'"
      >
        常见 NAS 应用实战配置（9 类）
      </button>
      <button
        type="button"
        class="pb-2.5 text-sm font-semibold border-b-2 transition"
        :class="activeTab === 'sdk' ? 'border-indigo-600 text-indigo-600' : 'border-transparent text-slate-500 hover:text-slate-800'"
        @click="activeTab = 'sdk'"
      >
        应用内 SDK（Python / Node.js）
      </button>
    </div>

    <!-- Tab 1: 8 Compat Protocols -->
    <div v-if="activeTab === 'protocols'" class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div v-for="p in compatProtocols" :key="p.id" class="card p-5 space-y-3.5 flex flex-col justify-between">
        <div class="space-y-3">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="font-semibold text-slate-900">{{ p.name }}</div>
              <div class="text-xs text-slate-500 mt-0.5">适用：{{ p.apps }}</div>
            </div>
            <span class="rounded-full bg-indigo-50 text-indigo-700 px-2.5 py-0.5 text-[11px] font-medium shrink-0">
              {{ p.badge }}
            </span>
          </div>

          <div class="space-y-2">
            <div v-for="(f, idx) in p.fields" :key="idx" class="space-y-1">
              <div class="text-[11px] font-medium text-slate-500">{{ f.label }}</div>
              <div class="flex items-center gap-2 bg-slate-50 border border-slate-200/80 rounded-lg px-2.5 py-1.5">
                <code class="text-xs text-slate-800 break-all flex-1">{{ f.value }}</code>
                <button
                  type="button"
                  class="p-1 rounded text-slate-500 hover:text-indigo-600 hover:bg-white shrink-0"
                  @click="copyText(f.value, `${p.id}-${idx}`)"
                >
                  <Check v-if="copiedKey === `${p.id}-${idx}`" class="w-3.5 h-3.5 text-emerald-600" />
                  <Copy v-else class="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        </div>

        <details class="pt-2 border-t border-slate-100">
          <summary class="text-xs text-indigo-600 font-medium cursor-pointer flex items-center gap-1 select-none">
            <Terminal class="w-3.5 h-3.5" />
            查看 cURL 验证命令
          </summary>
          <div class="relative mt-2">
            <pre class="bg-slate-900 text-slate-100 rounded-lg p-3 text-[11px] font-mono overflow-x-auto">{{ p.curl }}</pre>
            <button
              type="button"
              class="absolute top-2 right-2 rounded bg-slate-700/80 hover:bg-slate-700 text-white px-2 py-1 text-[10px]"
              @click="copyText(p.curl, `curl-${p.id}`)"
            >
              {{ copiedKey === `curl-${p.id}` ? '已复制' : '复制' }}
            </button>
          </div>
        </details>
      </div>
    </div>

    <!-- Tab 2: NAS App Guides -->
    <div v-else-if="activeTab === 'apps'" class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div v-for="app in nasAppGuides" :key="app.id" class="card p-5 space-y-3">
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="font-semibold text-slate-900">{{ app.name }}</div>
            <div class="text-xs text-indigo-600 font-medium mt-0.5">推荐方式：{{ app.method }}</div>
          </div>
          <span class="rounded bg-slate-100 text-slate-600 px-2 py-0.5 text-[11px]">{{ app.category }}</span>
        </div>
        <p class="text-xs text-slate-600 leading-relaxed">{{ app.steps }}</p>
        <div class="relative">
          <pre class="bg-slate-900 text-slate-100 rounded-lg p-3.5 text-[11px] font-mono overflow-x-auto whitespace-pre-wrap break-all">{{ app.snippet }}</pre>
          <button
            type="button"
            class="absolute top-2 right-2 rounded bg-slate-700/80 hover:bg-slate-700 text-white px-2 py-1 text-[10px]"
            @click="copyText(app.snippet, `app-${app.id}`)"
          >
            {{ copiedKey === `app-${app.id}` ? '已复制' : '复制' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Tab 3: In-App SDKs -->
    <div v-else class="space-y-5">
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <!-- Python SDK Card -->
        <div class="card p-5 space-y-3.5">
          <div class="flex items-center justify-between">
            <div>
              <h3 class="font-semibold text-slate-900">Python SDK（零依赖 · Python 3.9+）</h3>
              <p class="text-xs text-slate-500 mt-0.5">同步/异步客户端、HMAC Webhook、logging 告警、watch_task</p>
            </div>
            <span class="rounded-full bg-emerald-50 text-emerald-700 px-2.5 py-0.5 text-[11px] font-medium">零依赖</span>
          </div>

          <div class="space-y-1">
            <div class="text-xs font-medium text-slate-600">内网单文件直接拉取（无需 PyPI）：</div>
            <div class="flex items-center gap-2 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5">
              <code class="text-xs text-slate-800 break-all flex-1">{{ sdkSnippets.pyDownload }}</code>
              <button type="button" class="p-1 text-slate-500 hover:text-indigo-600" @click="copyText(sdkSnippets.pyDownload, 'sdk-py-dl')">
                <Check v-if="copiedKey === 'sdk-py-dl'" class="w-3.5 h-3.5 text-emerald-600" />
                <Copy v-else class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div class="relative">
            <pre class="bg-slate-900 text-slate-100 rounded-lg p-3.5 text-[11px] font-mono overflow-x-auto">{{ sdkSnippets.pyUsage }}</pre>
            <button
              type="button"
              class="absolute top-2 right-2 rounded bg-slate-700/80 hover:bg-slate-700 text-white px-2 py-1 text-[10px]"
              @click="copyText(sdkSnippets.pyUsage, 'sdk-py-code')"
            >
              {{ copiedKey === 'sdk-py-code' ? '已复制' : '复制' }}
            </button>
          </div>
        </div>

        <!-- Node.js / TypeScript SDK Card -->
        <div class="card p-5 space-y-3.5">
          <div class="flex items-center justify-between">
            <div>
              <h3 class="font-semibold text-slate-900">TypeScript / Node.js SDK（零依赖 · Node 18+）</h3>
              <p class="text-xs text-slate-500 mt-0.5">原生 fetch、ESM/CJS、完整 .d.ts 类型、watchTask & notifyError</p>
            </div>
            <span class="rounded-full bg-emerald-50 text-emerald-700 px-2.5 py-0.5 text-[11px] font-medium">零依赖</span>
          </div>

          <div class="space-y-1">
            <div class="text-xs font-medium text-slate-600">内网单文件直接拉取（无需 npm）：</div>
            <div class="relative">
              <pre class="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-800 overflow-x-auto">{{ sdkSnippets.jsDownload }}</pre>
              <button type="button" class="absolute top-1.5 right-2 p-1 text-slate-500 hover:text-indigo-600" @click="copyText(sdkSnippets.jsDownload, 'sdk-js-dl')">
                <Check v-if="copiedKey === 'sdk-js-dl'" class="w-3.5 h-3.5 text-emerald-600" />
                <Copy v-else class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div class="relative">
            <pre class="bg-slate-900 text-slate-100 rounded-lg p-3.5 text-[11px] font-mono overflow-x-auto">{{ sdkSnippets.jsUsage }}</pre>
            <button
              type="button"
              class="absolute top-2 right-2 rounded bg-slate-700/80 hover:bg-slate-700 text-white px-2 py-1 text-[10px]"
              @click="copyText(sdkSnippets.jsUsage, 'sdk-js-code')"
            >
              {{ copiedKey === 'sdk-js-code' ? '已复制' : '复制' }}
            </button>
          </div>
        </div>
      </div>

      <!-- Docker Env Auto-Discovery Tip -->
      <div class="card p-5 space-y-2.5">
        <div class="font-semibold text-slate-900 text-sm">Docker Compose 环境变量自动初始化（`from_env()` / `fromEnv()`）</div>
        <p class="text-xs text-slate-500">在目标业务容器的环境变量中注入以下配置，业务代码中只需一行 `NasNotifyClient.from_env()` 即可开箱发送：</p>
        <div class="relative">
          <pre class="bg-slate-900 text-slate-100 rounded-lg p-3.5 text-xs font-mono overflow-x-auto">{{ sdkSnippets.envSnippet }}</pre>
          <button
            type="button"
            class="absolute top-2 right-2 rounded bg-slate-700/80 hover:bg-slate-700 text-white px-2 py-1 text-[10px]"
            @click="copyText(sdkSnippets.envSnippet, 'sdk-env')"
          >
            {{ copiedKey === 'sdk-env' ? '已复制' : '复制' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
