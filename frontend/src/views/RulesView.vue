<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { Plus, Pencil, Trash2, X, ArrowRight } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import type { Channel, InboundEndpoint, RoutingRule, RuleTargetGroup } from '@/types'

const rules = ref<RoutingRule[]>([])
const channels = ref<Channel[]>([])
const endpoints = ref<InboundEndpoint[]>([])
const loading = ref(false)

const modalOpen = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const formError = ref('')

const form = ref({
  name: '',
  priority: 100,
  enabled: true,
  stop_on_match: false,
  description: '',
  endpoint_ids: [] as number[],
  source_types: [] as string[],
  levels: [] as string[],
  tags_any_text: '',
  tags_all_text: '',
  keyword_regex: '',
  targets: [] as RuleTargetGroup[],
})

const channelMap = computed(() => Object.fromEntries(channels.value.map((c) => [c.id, c])))
const endpointMap = computed(() => Object.fromEntries(endpoints.value.map((e) => [e.id, e])))
const allLevels = ['debug', 'info', 'warning', 'error', 'critical']

async function loadData() {
  loading.value = true
  try {
    const [rList, cList, eList] = await Promise.all([
      apiRequest<RoutingRule[]>('/api/v1/rules'),
      apiRequest<Channel[]>('/api/v1/channels'),
      apiRequest<InboundEndpoint[]>('/api/v1/endpoints'),
    ])
    rules.value = rList
    channels.value = cList
    endpoints.value = eList
  } finally {
    loading.value = false
  }
}

function addTargetGroup() {
  const firstId = channels.value[0]?.id || 0
  form.value.targets.push({
    primary_channel_id: firstId,
    fallback_channel_ids: [],
    max_retries: 3,
  })
}

function removeTargetGroup(idx: number) {
  form.value.targets.splice(idx, 1)
}

function toggleFallbackChannel(group: RuleTargetGroup, cid: number) {
  const idx = group.fallback_channel_ids.indexOf(cid)
  if (idx >= 0) {
    group.fallback_channel_ids.splice(idx, 1)
  } else {
    group.fallback_channel_ids.push(cid)
  }
}

function openCreate() {
  editingId.value = null
  formError.value = ''
  form.value = {
    name: '',
    priority: 100,
    enabled: true,
    stop_on_match: false,
    description: '',
    endpoint_ids: [],
    source_types: [],
    levels: [],
    tags_any_text: '',
    tags_all_text: '',
    keyword_regex: '',
    targets: [],
  }
  if (channels.value.length > 0) {
    addTargetGroup()
  }
  modalOpen.value = true
}

function openEdit(r: RoutingRule) {
  editingId.value = r.id
  formError.value = ''
  const c = r.match_conditions || {}
  form.value = {
    name: r.name,
    priority: r.priority,
    enabled: r.enabled,
    stop_on_match: r.stop_on_match,
    description: r.description || '',
    endpoint_ids: [...(c.endpoint_ids || [])],
    source_types: [...(c.source_types || [])],
    levels: [...(c.levels || [])],
    tags_any_text: (c.tags_any || []).join(', '),
    tags_all_text: (c.tags_all || []).join(', '),
    keyword_regex: c.keyword_regex || '',
    targets: r.targets.map((t) => ({
      primary_channel_id: t.primary_channel_id,
      fallback_channel_ids: [...(t.fallback_channel_ids || [])],
      max_retries: t.max_retries || 3,
    })),
  }
  modalOpen.value = true
}

async function saveRule() {
  formError.value = ''
  const validTargets = form.value.targets.filter((t) => t.primary_channel_id > 0)
  if (validTargets.length === 0) {
    formError.value = '请至少配置一个目标主渠道'
    return
  }
  saving.value = true
  try {
    const body = {
      name: form.value.name,
      priority: Number(form.value.priority) || 100,
      enabled: form.value.enabled,
      stop_on_match: form.value.stop_on_match,
      description: form.value.description,
      match_conditions: {
        endpoint_ids: form.value.endpoint_ids,
        source_types: form.value.source_types,
        levels: form.value.levels,
        tags_any: form.value.tags_any_text.split(',').map((s) => s.trim()).filter(Boolean),
        tags_all: form.value.tags_all_text.split(',').map((s) => s.trim()).filter(Boolean),
        keyword_regex: form.value.keyword_regex.trim(),
      },
      targets: validTargets.map((t) => ({
        primary_channel_id: Number(t.primary_channel_id),
        fallback_channel_ids: t.fallback_channel_ids.filter((id) => id !== Number(t.primary_channel_id)),
        max_retries: Number(t.max_retries) || 3,
      })),
    }
    if (editingId.value) {
      await apiRequest(`/api/v1/rules/${editingId.value}`, { method: 'PUT', body })
    } else {
      await apiRequest('/api/v1/rules', { method: 'POST', body })
    }
    modalOpen.value = false
    await loadData()
  } catch (e: any) {
    formError.value = e.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function removeRule(r: RoutingRule) {
  if (!confirm(`确定删除路由规则「${r.name}」吗？`)) return
  await apiRequest(`/api/v1/rules/${r.id}`, { method: 'DELETE' })
  await loadData()
}

onMounted(loadData)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">路由规则</h1>
        <p class="text-sm text-slate-500 mt-0.5">按来源端点、告警级别、标签与关键字正则分发消息，支持多路并发与主备故障转移</p>
      </div>
      <button class="btn-primary" @click="openCreate">
        <Plus class="w-4 h-4" />
        新建路由规则
      </button>
    </div>

    <div v-if="loading" class="text-sm text-slate-500 py-8 text-center">加载中...</div>

    <div v-else-if="rules.length === 0" class="card p-10 text-center space-y-3">
      <div class="text-slate-500 text-sm">暂无路由规则，创建一条兜底规则即可将所有入站消息自动分发到目标渠道</div>
      <button class="btn-primary" @click="openCreate">新建第一条路由规则</button>
    </div>

    <div v-else class="space-y-3">
      <div v-for="r in rules" :key="r.id" class="card p-5 space-y-3">
        <div class="flex items-start justify-between gap-3">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="rounded bg-slate-900 text-white px-2 py-0.5 text-xs font-mono">P{{ r.priority }}</span>
              <span class="font-semibold text-slate-900">{{ r.name }}</span>
              <span
                class="rounded-full px-2 py-0.5 text-[11px] font-medium"
                :class="r.enabled ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-400'"
              >
                {{ r.enabled ? '启用' : '停用' }}
              </span>
              <span v-if="r.stop_on_match" class="rounded-full bg-amber-50 text-amber-700 px-2 py-0.5 text-[11px]">
                命中后停止后续规则
              </span>
            </div>
            <p v-if="r.description" class="text-xs text-slate-500 mt-1">{{ r.description }}</p>
          </div>
          <div class="flex items-center gap-1">
            <button class="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-indigo-600" @click="openEdit(r)">
              <Pencil class="w-4 h-4" />
            </button>
            <button class="p-1.5 rounded-lg text-slate-500 hover:bg-red-50 hover:text-red-600" @click="removeRule(r)">
              <Trash2 class="w-4 h-4" />
            </button>
          </div>
        </div>

        <!-- Conditions summary -->
        <div class="flex flex-wrap gap-1.5 text-xs">
          <span v-if="r.match_conditions.endpoint_ids?.length" class="rounded bg-slate-100 text-slate-700 px-2 py-0.5">
            端点：{{ r.match_conditions.endpoint_ids.map((id) => endpointMap[id]?.name || `#${id}`).join(', ') }}
          </span>
          <span v-if="r.match_conditions.levels?.length" class="rounded bg-indigo-50 text-indigo-700 px-2 py-0.5">
            级别：{{ r.match_conditions.levels.join(', ') }}
          </span>
          <span v-if="r.match_conditions.tags_any?.length" class="rounded bg-sky-50 text-sky-700 px-2 py-0.5">
            任一标签：{{ r.match_conditions.tags_any.join(', ') }}
          </span>
          <span v-if="r.match_conditions.keyword_regex" class="rounded bg-purple-50 text-purple-700 px-2 py-0.5 font-mono">
            正则：/{{ r.match_conditions.keyword_regex }}/
          </span>
          <span
            v-if="
              !r.match_conditions.endpoint_ids?.length &&
              !r.match_conditions.levels?.length &&
              !r.match_conditions.tags_any?.length &&
              !r.match_conditions.keyword_regex
            "
            class="rounded bg-slate-100 text-slate-500 px-2 py-0.5"
          >
            匹配全部消息（兜底规则）
          </span>
        </div>

        <!-- Failover target chains -->
        <div class="space-y-1.5 pt-2 border-t border-slate-100">
          <div v-for="(tg, idx) in r.targets" :key="idx" class="flex flex-wrap items-center gap-1.5 text-xs">
            <span class="text-slate-400">路径 {{ idx + 1 }}:</span>
            <span class="rounded bg-emerald-50 border border-emerald-200 text-emerald-800 px-2 py-0.5 font-medium">
              主：{{ channelMap[tg.primary_channel_id]?.name || `渠道 #${tg.primary_channel_id}` }}
            </span>
            <template v-for="fid in tg.fallback_channel_ids" :key="fid">
              <ArrowRight class="w-3.5 h-3.5 text-slate-400" />
              <span class="rounded bg-amber-50 border border-amber-200 text-amber-800 px-2 py-0.5">
                备：{{ channelMap[fid]?.name || `渠道 #${fid}` }}
              </span>
            </template>
            <span class="text-slate-400 ml-1">(重试 {{ tg.max_retries }} 次)</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Rule Modal -->
    <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 overflow-y-auto">
      <div class="card w-full max-w-2xl my-8 overflow-hidden">
        <div class="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 class="font-semibold text-slate-900">{{ editingId ? '编辑路由规则' : '新建路由规则' }}</h3>
          <button class="text-slate-400 hover:text-slate-600" @click="modalOpen = false"><X class="w-5 h-5" /></button>
        </div>

        <div class="p-6 space-y-4 max-h-[75vh] overflow-y-auto">
          <div v-if="formError" class="rounded-lg bg-red-50 text-red-700 px-3 py-2 text-sm">{{ formError }}</div>

          <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div class="sm:col-span-2">
              <label class="block text-xs font-medium text-slate-700 mb-1">规则名称 *</label>
              <input v-model="form.name" class="input-base" placeholder="例如：高优告警钉钉+飞书主备" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1">优先级（越小越先）</label>
              <input v-model.number="form.priority" type="number" class="input-base" />
            </div>
          </div>

          <!-- Match Conditions -->
          <div class="rounded-lg border border-slate-200 p-4 space-y-3 bg-slate-50/50">
            <div class="text-xs font-semibold text-slate-700">匹配条件（留空表示不限制，已选维度为 AND 关系）</div>

            <div>
              <label class="block text-xs text-slate-600 mb-1">告警级别</label>
              <div class="flex flex-wrap gap-3">
                <label v-for="lv in allLevels" :key="lv" class="inline-flex items-center gap-1.5 text-xs cursor-pointer">
                  <input v-model="form.levels" type="checkbox" :value="lv" class="rounded border-slate-300 text-indigo-600" />
                  <span class="uppercase">{{ lv }}</span>
                </label>
              </div>
            </div>

            <div v-if="endpoints.length > 0">
              <label class="block text-xs text-slate-600 mb-1">限定来源入站端点</label>
              <div class="flex flex-wrap gap-3">
                <label v-for="ep in endpoints" :key="ep.id" class="inline-flex items-center gap-1.5 text-xs cursor-pointer">
                  <input v-model="form.endpoint_ids" type="checkbox" :value="ep.id" class="rounded border-slate-300 text-indigo-600" />
                  {{ ep.name }}
                </label>
              </div>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="block text-xs text-slate-600 mb-1">包含任一标签（逗号分隔）</label>
                <input v-model="form.tags_any_text" class="input-base text-xs" placeholder="nas, disk, monitor" />
              </div>
              <div>
                <label class="block text-xs text-slate-600 mb-1">关键字 / 正则匹配（标题或正文）</label>
                <input v-model="form.keyword_regex" class="input-base font-mono text-xs" placeholder="RAID|SMART|异常" />
              </div>
            </div>
          </div>

          <!-- Target Groups & Failover -->
          <div class="space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-semibold text-slate-700">分发目标与主备故障转移链</span>
              <button type="button" class="btn-secondary !px-2.5 !py-1 text-xs" @click="addTargetGroup">
                <Plus class="w-3.5 h-3.5" />
                增加一路并行目标
              </button>
            </div>

            <div v-if="channels.length === 0" class="text-xs text-amber-700 bg-amber-50 p-3 rounded-lg">
              请先前往「推送渠道」创建至少一个渠道。
            </div>

            <div v-for="(tg, idx) in form.targets" :key="idx" class="rounded-lg border border-slate-200 p-3.5 space-y-2.5 bg-white">
              <div class="flex items-center justify-between">
                <span class="text-xs font-medium text-slate-600">目标组 #{{ idx + 1 }}</span>
                <button v-if="form.targets.length > 1" type="button" class="text-xs text-rose-600 hover:underline" @click="removeTargetGroup(idx)">
                  移除
                </button>
              </div>

              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div class="sm:col-span-2">
                  <label class="block text-xs text-slate-600 mb-1">主渠道 *</label>
                  <select v-model.number="tg.primary_channel_id" class="input-base text-xs">
                    <option v-for="ch in channels" :key="ch.id" :value="ch.id">
                      {{ ch.name }} ({{ ch.is_public ? '公共' : '个人' }})
                    </option>
                  </select>
                </div>
                <div>
                  <label class="block text-xs text-slate-600 mb-1">最大重试次数 (1-5)</label>
                  <input v-model.number="tg.max_retries" type="number" min="1" max="5" class="input-base text-xs" />
                </div>
              </div>

              <div>
                <label class="block text-xs text-slate-600 mb-1">主渠道失败后自动切换的备用渠道（可选多选）</label>
                <div class="flex flex-wrap gap-2">
                  <button
                    v-for="ch in channels.filter((c) => c.id !== tg.primary_channel_id)"
                    :key="ch.id"
                    type="button"
                    class="rounded-md px-2.5 py-1 text-xs border transition"
                    :class="
                      tg.fallback_channel_ids.includes(ch.id)
                        ? 'bg-amber-50 border-amber-400 text-amber-800 font-medium'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    "
                    @click="toggleFallbackChannel(tg, ch.id)"
                  >
                    {{ ch.name }}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-5 pt-1">
            <label class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
              <input v-model="form.enabled" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
              启用规则
            </label>
            <label class="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
              <input v-model="form.stop_on_match" type="checkbox" class="rounded border-slate-300 text-indigo-600" />
              命中后停止继续匹配低优先级规则
            </label>
          </div>
        </div>

        <div class="px-6 py-3.5 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
          <button class="btn-secondary" @click="modalOpen = false">取消</button>
          <button class="btn-primary" :disabled="saving" @click="saveRule">{{ saving ? '保存中...' : '保存规则' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>
