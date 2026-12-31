<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { Send, CheckCircle2, Webhook, GitBranch, AlertTriangle, RefreshCw } from 'lucide-vue-next'
import { apiRequest } from '@/api/client'
import type { DashboardStats } from '@/types'

const router = useRouter()
const stats = ref<DashboardStats | null>(null)
const loading = ref(true)

async function loadStats() {
  loading.value = true
  try {
    stats.value = await apiRequest<DashboardStats>('/api/v1/dashboard/stats')
  } finally {
    loading.value = false
  }
}

const maxTrend = computed(() => {
  if (!stats.value) return 1
  return Math.max(1, ...stats.value.daily_trend.map((d) => d.total))
})

function formatTime(iso?: string | null) {
  if (!iso) return '-'
  return new Date(iso).toLocaleString('zh-CN')
}

onMounted(loadStats)
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">概览仪表盘</h1>
        <p class="text-sm text-slate-500 mt-0.5">实时掌握 NAS 消息吞吐、渠道健康度与近期异常</p>
      </div>
      <button class="btn-secondary" :disabled="loading" @click="loadStats">
        <RefreshCw class="w-4 h-4" :class="{ 'animate-spin': loading }" />
        刷新
      </button>
    </div>

    <div v-if="stats" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <div class="card p-5">
        <div class="flex items-center justify-between text-slate-500 text-sm">
          <span>今日推送 / 累计</span>
          <Send class="w-4 h-4 text-indigo-600" />
        </div>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-3xl font-bold text-slate-900">{{ stats.today_messages }}</span>
          <span class="text-xs text-slate-400">/ 累计 {{ stats.total_messages }}</span>
        </div>
      </div>

      <div class="card p-5">
        <div class="flex items-center justify-between text-slate-500 text-sm">
          <span>近 7 日投递成功率</span>
          <CheckCircle2 class="w-4 h-4 text-emerald-600" />
        </div>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-3xl font-bold text-slate-900">{{ stats.success_rate_7d }}%</span>
          <span class="text-xs text-slate-400">共 {{ stats.deliveries_7d }} 次投递</span>
        </div>
      </div>

      <div class="card p-5 cursor-pointer hover:border-indigo-300 transition" @click="router.push('/channels')">
        <div class="flex items-center justify-between text-slate-500 text-sm">
          <span>可用推送渠道</span>
          <Webhook class="w-4 h-4 text-sky-600" />
        </div>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-3xl font-bold text-slate-900">{{ stats.active_channels }}</span>
          <span class="text-xs text-slate-400">含公共与个人渠道</span>
        </div>
      </div>

      <div class="card p-5 cursor-pointer hover:border-indigo-300 transition" @click="router.push('/rules')">
        <div class="flex items-center justify-between text-slate-500 text-sm">
          <span>入站端点 / 路由规则</span>
          <GitBranch class="w-4 h-4 text-amber-600" />
        </div>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-3xl font-bold text-slate-900">{{ stats.active_endpoints }}</span>
          <span class="text-xs text-slate-400">端点 · {{ stats.active_rules }} 条规则</span>
        </div>
      </div>
    </div>

    <div v-if="stats" class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <!-- 7-day trend chart -->
      <div class="card p-5 lg:col-span-2">
        <h2 class="font-semibold text-slate-900 mb-4">近 7 日消息量趋势</h2>
        <div class="h-48 flex items-end justify-between gap-3 pt-4">
          <div
            v-for="day in stats.daily_trend"
            :key="day.date"
            class="flex-1 flex flex-col items-center gap-2 h-full justify-end"
          >
            <div class="text-xs text-slate-500 font-medium">{{ day.total }}</div>
            <div class="w-full max-w-[44px] bg-slate-100 rounded-t-lg overflow-hidden flex flex-col justify-end h-32">
              <div
                v-if="day.failed > 0"
                class="bg-rose-400 w-full transition-all"
                :style="{ height: `${Math.max(4, (day.failed / maxTrend) * 100)}%` }"
                :title="`异常 ${day.failed}`"
              />
              <div
                v-if="day.success > 0"
                class="bg-indigo-500 w-full transition-all"
                :style="{ height: `${Math.max(4, (day.success / maxTrend) * 100)}%` }"
                :title="`成功 ${day.success}`"
              />
            </div>
            <div class="text-xs text-slate-400">{{ day.date }}</div>
          </div>
        </div>
      </div>

      <!-- Recent Failures -->
      <div class="card p-5 flex flex-col">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-semibold text-slate-900 flex items-center gap-1.5">
            <AlertTriangle class="w-4 h-4 text-rose-500" />
            近期异常推送
          </h2>
          <RouterLink to="/logs" class="text-xs text-indigo-600 hover:underline">查看全部</RouterLink>
        </div>
        <div v-if="stats.recent_failures.length === 0" class="flex-1 flex items-center justify-center text-sm text-slate-400 py-8">
          暂无失败记录，运行平稳
        </div>
        <div v-else class="space-y-2.5">
          <div
            v-for="m in stats.recent_failures"
            :key="m.id"
            class="rounded-lg border border-rose-100 bg-rose-50/50 p-3 cursor-pointer hover:bg-rose-50"
            @click="router.push('/logs')"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-sm font-medium text-slate-900 truncate">{{ m.title || '(无标题)' }}</span>
              <span class="text-[11px] px-1.5 py-0.5 rounded bg-rose-100 text-rose-700 shrink-0">{{ m.status }}</span>
            </div>
            <div class="text-xs text-slate-500 mt-1 truncate">{{ m.content }}</div>
            <div class="text-[11px] text-slate-400 mt-1">{{ formatTime(m.created_at) }}</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
