import { createTr } from '../i18n'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  Check,
  ChevronDown,
  ChevronUp,
  Cpu,
  Download,
  Eye,
  EyeOff,
  HardDrive,
  Link2,
  MoreHorizontal,
  Plus,
  Power,
  RefreshCw,
  Search,
  Square,
  Trash2,
} from 'lucide-react'
import { invokeAction } from '../api'
import { useAppDialog } from '../components/AppDialogProvider'
import { QuantPickerModal } from '../components/Modals'
import type { AppState, GpuFitEntry, ModelSpec, SettingsTabId } from '../types'
import { computeCapabilities } from '../utils/capability'
import { DateTimePickerRow, toLocalDatetimeInputValue } from '../components/DateTimePickerRow'
import { Badge, SegmentedControl } from '../components/UiPrimitives'

function formatUptime(sec: number): string {
  const s = Math.max(0, Math.floor(sec))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = s % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`
}

function formatSecShort(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return m > 0 ? `${m}m ${s}s` : `${s}s`
}

function formatStorageCapacity(usedGb: number, totalGb: number): string {
  if (totalGb >= 1024) {
    const usedTb = usedGb / 1024
    const totalTb = totalGb / 1024
    return `${usedTb.toFixed(totalTb >= 10 ? 1 : 2)}/${totalTb.toFixed(totalTb >= 10 ? 1 : 2)} TB`
  }
  return `${usedGb.toFixed(0)}/${totalGb.toFixed(0)} GB`
}

function detectCurrentColabGpuLabel(gpuName: string, vramTotalGb: number): string | null {
  const up = (gpuName || '').toUpperCase()
  if (!up || up.includes('NOT CONNECTED') || up.includes('尚未连接')) return null
  if (up.includes('PRO 6000') || up.includes('BLACKWELL') || up.includes('G4')) return 'G4 96G'
  if (up.includes('H100')) return 'A100/H100 80G'
  if (up.includes('A100')) return vramTotalGb >= 70 ? 'A100/H100 80G' : 'A100 40G'
  if (up.includes('L4')) return 'L4 24G'
  if (up.includes('T4')) return 'T4 16G'
  return null
}

function mapPoolIdToMatrixLabel(poolId: string): string {
  const up = (poolId || '').toUpperCase()
  if (up === 'G4') return 'G4 96G'
  if (up === 'H100' || up === 'A100_80G') return 'A100/H100 80G'
  if (up === 'A100') return 'A100 40G'
  if (up === 'L4') return 'L4 24G'
  if (up === 'T4') return 'T4 16G'
  return 'G4 96G'
}

const GPU_FILTER_OPTIONS = [
  { label: 'T4 16G', zh: 'T4 · 16GB', en: 'T4 · 16GB' },
  { label: 'L4 24G', zh: 'L4 · 24GB', en: 'L4 · 24GB' },
  { label: 'A100 40G', zh: 'A100 · 40GB', en: 'A100 · 40GB' },
  { label: 'A100/H100 80G', zh: 'A100/H100 · 80GB', en: 'A100/H100 · 80GB' },
  { label: 'G4 96G', zh: 'G4 · 96GB', en: 'G4 · 96GB' },
] as const

function matchesSelectedGpus(
  gpuFit: ModelSpec['gpu_fit'] | undefined,
  selectedGpuLabels: string[],
  isLora = false,
): boolean {
  if (selectedGpuLabels.length === 0) return true
  if (isLora) return false
  const matrix = gpuFit?.gpu_matrix
  if (!matrix || matrix.length === 0) {
    return (gpuFit?.min_vram_gb || 0) <= 0
  }
  return selectedGpuLabels.some((lbl) => {
    const entry = matrix.find((g) => g.gpu === lbl)
    return entry ? entry.status !== 'incompatible' : false
  })
}

function getSingleFitBadge(
  gpuFit: ModelSpec['gpu_fit'] | undefined,
  targetGpuLabel: string,
  lang: string,
  selectedGpuLabels: string[] = [],
): { label: string; tone: 'success' | 'accent' | 'warning' | 'neutral'; tooltip: string } | null {
  if (!gpuFit || !gpuFit.gpu_matrix || gpuFit.gpu_matrix.length === 0) return null
  const tr = createTr(lang)
  const rankStatus = (s: GpuFitEntry['status']) =>
    s === 'recommended' ? 0 : s === 'compatible' ? 1 : s === 'tight' ? 2 : 3

  let entry: GpuFitEntry | undefined
  if (selectedGpuLabels.length > 0) {
    const matched = gpuFit.gpu_matrix
      .filter((g) => selectedGpuLabels.includes(g.gpu))
      .sort((a, b) => rankStatus(a.status) - rankStatus(b.status))
    entry = matched[0]
  }
  if (!entry) {
    entry =
      gpuFit.gpu_matrix.find((g) => g.gpu === targetGpuLabel) ||
      gpuFit.gpu_matrix.find((g) => g.status === 'recommended') ||
      gpuFit.gpu_matrix[0]
  }

  const statusText =
    entry.status === 'recommended'
      ? tr('推荐', 'Best')
      : entry.status === 'compatible'
        ? tr('兼容', 'Fits')
        : entry.status === 'tight'
          ? tr('紧凑', 'Tight')
          : tr('显存不足', 'Low VRAM')

  const tone: 'success' | 'accent' | 'warning' | 'neutral' =
    entry.status === 'recommended'
      ? 'success'
      : entry.status === 'compatible'
        ? 'accent'
        : entry.status === 'tight'
          ? 'warning'
          : 'neutral'

  const shortGpu = entry.gpu.split(' ')[0]
  const fullTip =
    gpuFit.gpu_matrix
      .map((g) => {
        const s =
          g.status === 'recommended'
            ? tr('推荐', 'Best')
            : g.status === 'compatible'
              ? tr('可运行', 'Fits')
              : g.status === 'tight'
                ? tr('显存紧凑', 'Tight')
                : tr('显存不足', 'Too small')
        return `${g.gpu}: ${s}`
      })
      .join(' | ') + (gpuFit.gpu_advice ? `\n${gpuFit.gpu_advice}` : '')

  return {
    label: `${shortGpu} ${statusText}`,
    tone,
    tooltip: fullTip,
  }
}

interface HubExploreResult {
  repo_id: string
  name: string
  source_channel?: string
  pipeline_tag?: string
  modality?: string
  is_gguf?: boolean
  is_gated?: boolean
  is_lora?: boolean
  is_mainstream?: boolean
  is_dedup_duplicate?: boolean
  alt_count?: number
  variant_kind?: string
  variant_label_zh?: string
  variant_label_en?: string
  suggested_pattern?: string
  param_label?: string
  est_vram_gb?: number
  likes?: number
  summary_zh?: string
  summary_en?: string
  deploy_label_zh?: string
  deploy_label_en?: string
  gpu_fit?: ModelSpec['gpu_fit']
}

function parseDirectRepoCandidate(raw: string): string {
  let s = raw.trim()
  if (!s) return ''
  for (const prefix of [
    'https://huggingface.co/',
    'http://huggingface.co/',
    'https://hf.co/',
    'http://hf.co/',
    'huggingface.co/',
    'hf.co/',
  ]) {
    if (s.toLowerCase().startsWith(prefix)) {
      s = s.slice(prefix.length)
      break
    }
  }
  const parts = s.replace(/^\/+|\/+$/g, '').split('/').filter(Boolean)
  if (parts.length >= 2 && !/\s/.test(parts[0]) && !/\s/.test(parts[1])) {
    return `${parts[0]}/${parts[1]}`
  }
  return ''
}

type CategoryTabId = 'all' | 'coding' | 'chat' | 'media' | 'audio' | 'explore'

export function CloudModelsPage({
  state,
  onOpenCustomModal,
  onOpenSettings,
}: {
  state: AppState
  onOpenCustomModal: (initialRepo?: string) => void
  onOpenSettings: (tab: SettingsTabId) => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const caps = computeCapabilities(state)
  const { showConfirm } = useAppDialog()

  const [urlDraft, setUrlDraft] = useState<string | null>(null)
  const [manualPwdDraft, setManualPwdDraft] = useState('')
  const [gpuDropOpen, setGpuDropOpen] = useState(false)
  const [gpuFilterLabels, setGpuFilterLabels] = useState<string[]>([])
  const [gpuFilterOpen, setGpuFilterOpen] = useState(false)
  const [schedOpen, setSchedOpen] = useState(false)
  const [schedDatetimeStr, setSchedDatetimeStr] = useState(() =>
    toLocalDatetimeInputValue(Date.now() + 30 * 60 * 1000),
  )
  const [shardsOpen, setShardsOpen] = useState(false)
  const [ctxDraft, setCtxDraft] = useState<string>(String(state.context_length_k))
  const [manualTunnelOpen, setManualTunnelOpen] = useState(false)
  const [exploreMode, setExploreMode] = useState(false)
  const [localSearch, setLocalSearch] = useState('')
  const [hubQuery, setHubQuery] = useState('')
  const [pendingKey, setPendingKey] = useState<string>('')

  const runPending = async (key: string, fn: () => Promise<unknown>) => {
    if (pendingKey === key) return
    setPendingKey(key)
    try {
      await fn()
    } finally {
      setPendingKey((cur) => (cur === key ? '' : cur))
    }
  }
  const [hubCategory, setHubCategory] = useState<'all' | 'gguf' | 'llm' | 'image_video' | 'audio'>('all')
  const [onlyMainstream, setOnlyMainstream] = useState(true)
  const [hubItems, setHubItems] = useState<HubExploreResult[]>([])
  const [hubSearching, setHubSearching] = useState(false)
  const [hubSearched, setHubSearched] = useState(false)
  const [addingRepo, setAddingRepo] = useState('')
  const [quantTarget, setQuantTarget] = useState<{
    repo_id: string
    name: string
    modality: string
    suggested_pattern?: string
  } | null>(null)
  const [cardMenuModelId, setCardMenuModelId] = useState<string | null>(null)

  const gpuDropRef = useRef<HTMLDivElement>(null)
  const gpuFilterRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    setCtxDraft(String(state.context_length_k))
    setCardMenuModelId(null)
  }, [state.selected_model_id, state.context_length_k])

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (gpuDropRef.current && !gpuDropRef.current.contains(e.target as Node)) {
        setGpuDropOpen(false)
      }
      if (gpuFilterRef.current && !gpuFilterRef.current.contains(e.target as Node)) {
        setGpuFilterOpen(false)
      }
      const targetEl = e.target as HTMLElement | null
      if (!targetEl?.closest('[data-model-card-menu]')) {
        setCardMenuModelId(null)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  const clampCtxK = (raw: string, m: ModelSpec): number => {
    const minK = Math.max(1, m.min_ctx_k || 4)
    const maxK = Math.max(minK, m.max_ctx_k || 256)
    const parsed = parseInt(raw.trim(), 10)
    if (!Number.isFinite(parsed)) {
      return Math.max(minK, Math.min(maxK, m.default_ctx_k || 32))
    }
    return Math.max(minK, Math.min(maxK, parsed))
  }

  const commitContextLength = (raw: string, m: ModelSpec) => {
    const clamped = clampCtxK(raw, m)
    setCtxDraft(String(clamped))
    if (clamped !== state.context_length_k) {
      invokeAction('set_context_length_k', { k: clamped, sync_remote: true })
    }
  }

  const activeCategoryFilter = state.model_category_filter === 'comfy' ? 'all' : state.model_category_filter
  const activeTab: CategoryTabId = exploreMode
    ? 'explore'
    : (['all', 'coding', 'chat', 'media', 'audio'].includes(activeCategoryFilter)
        ? (activeCategoryFilter as CategoryTabId)
        : 'all')

  const gpuPool = state.polling_config.gpu_pool
  const ps = state.polling_state
  const hasActiveVm = state.active_vm_count > 0 || state.active_sessions.length > 0
  const activeVmCountDisplay = Math.max(state.active_vm_count, state.active_sessions.length)
  const activeGpuLabel =
    state.active_sessions
      .map((s) => s.accelerator)
      .filter(Boolean)
      .join(' / ') || 'GPU'

  const backupPendingCount = Math.max(0, state.drive_backup_pending_count || 0)
  const backupTotalCount = Math.max(backupPendingCount, state.drive_backup_total_count || 0)
  const backupCurrentName = (state.drive_backup_current_file || '').split('/').pop() || ''

  const confirmAndReleaseVm = async (zhDefault: string, enDefault: string) => {
    const promptMsg =
      backupPendingCount > 0
        ? tr(
            `当前仍有 ${backupPendingCount} 个模型文件正在同步至 Google Drive${backupCurrentName ? `（${backupCurrentName}）` : ''}。\n\n立即释放实例将中断同步，确认继续吗？`,
            `${backupPendingCount} model file(s) are still syncing to Google Drive.\n\nRelease VM anyway?`,
          )
        : tr(zhDefault, enDefault)
    const ok = await showConfirm({
      tone: 'danger',
      title: tr('释放显卡', 'Release GPU'),
      message: promptMsg,
      confirmLabel: tr('确认释放', 'Release'),
    })
    if (ok) {
      void invokeAction('release_all_vms')
    }
  }

  const targetGpuLabel = useMemo(() => {
    if (caps.isOnline) {
      return detectCurrentColabGpuLabel(state.gpu_name, state.vram_total_gb) || mapPoolIdToMatrixLabel(gpuPool[0] || 'G4')
    }
    return mapPoolIdToMatrixLabel(gpuPool[0] || state.wake_gpu_choice || 'G4')
  }, [caps.isOnline, state.gpu_name, state.vram_total_gb, gpuPool, state.wake_gpu_choice])

  const visibleModels = useMemo(() => {
    const q = localSearch.trim().toLowerCase()
    return state.all_models.filter((m) => {
      if (m.modality === 'comfyui') return false
      if (activeCategoryFilter === 'coding' && m.category_tag !== 'coding') return false
      if (activeCategoryFilter === 'chat' && !(m.modality === 'llm_vlm' && m.category_tag !== 'coding')) return false
      if (activeCategoryFilter === 'media' && !['video_audio', 'video', 'image'].includes(m.modality)) return false
      if (activeCategoryFilter === 'audio' && m.modality !== 'audio') return false
      if (!matchesSelectedGpus(m.gpu_fit, gpuFilterLabels)) return false
      if (q && !m.name.toLowerCase().includes(q) && !m.repo_id.toLowerCase().includes(q) && !m.summary.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [state.all_models, activeCategoryFilter, localSearch, gpuFilterLabels])

  const filteredCuratedModels = useMemo(() => {
    return (state.curated_hub_models || []).filter((item) => {
      if (hubCategory === 'gguf' && !item.is_gguf) return false
      if (hubCategory === 'llm' && item.modality !== 'llm_vlm') return false
      if (hubCategory === 'image_video' && !['video_audio', 'video', 'image'].includes(item.modality)) return false
      if (hubCategory === 'audio' && item.modality !== 'audio') return false
      if (!matchesSelectedGpus(item.gpu_fit, gpuFilterLabels)) return false
      return true
    })
  }, [state.curated_hub_models, hubCategory, gpuFilterLabels])

  const filteredHubItems = useMemo(() => {
    return hubItems.filter((item) => {
      if (onlyMainstream && (item.is_mainstream === false || item.is_dedup_duplicate)) return false
      if (!matchesSelectedGpus(item.gpu_fit, gpuFilterLabels, Boolean(item.is_lora))) return false
      return true
    })
  }, [hubItems, onlyMainstream, gpuFilterLabels])

  const directRepoCandidate = useMemo(() => parseDirectRepoCandidate(hubQuery), [hubQuery])

  const toggleGpuFilterLabel = (lbl: string) => {
    setGpuFilterLabels((prev) => (prev.includes(lbl) ? prev.filter((x) => x !== lbl) : [...prev, lbl]))
  }

  const gpuFilterSummary = useMemo(() => {
    if (gpuFilterLabels.length === 0) return tr('全部机型', 'All GPUs')
    if (gpuFilterLabels.length <= 2) {
      return gpuFilterLabels.map((l) => l.split(' ')[0]).join(', ')
    }
    return tr(`已选 ${gpuFilterLabels.length} 项`, `${gpuFilterLabels.length} GPUs`)
  }, [gpuFilterLabels, state.language])

  const loadedSet = new Set(state.loaded_model_ids)
  const installedReposSet = new Set(state.all_models.map((m) => m.repo_id.trim().toLowerCase()))
  const selectedModel = state.all_models.find((m) => m.id === state.selected_model_id) || null

  const searchHfHub = async (q: string, cat: 'all' | 'gguf' | 'llm' | 'image_video' | 'audio' = hubCategory) => {
    setHubSearching(true)
    setHubSearched(true)
    try {
      const resp = await invokeAction<{ items?: HubExploreResult[] }>('fetch_hf_trending', {
        query: q.trim(),
        category: cat,
      })
      setHubItems(resp.items || [])
    } catch {
      setHubItems([])
    } finally {
      setHubSearching(false)
    }
  }

  const registerFromHub = async (params: {
    repo_id: string
    name: string
    modality: string
    file_pattern: string
  }) => {
    setAddingRepo(params.repo_id)
    try {
      await invokeAction('register_custom_model', {
        repo_id: params.repo_id,
        display_name: params.name,
        modality: params.modality || 'llm_vlm',
        file_pattern: params.file_pattern || '',
      })
      setExploreMode(false)
    } finally {
      setAddingRepo('')
    }
  }

  const handleHubAddClick = async (item: {
    repo_id: string
    name: string
    modality?: string
    is_gguf?: boolean
    is_lora?: boolean
    suggested_pattern?: string
    file_pattern?: string
  }) => {
    if (item.is_gguf) {
      setQuantTarget({
        repo_id: item.repo_id,
        name: item.name || item.repo_id.split('/').pop() || item.repo_id,
        modality: item.modality || 'llm_vlm',
        suggested_pattern: item.suggested_pattern || item.file_pattern || '',
      })
      return
    }
    if (item.is_lora) {
      const ok = await showConfirm({
        title: tr('确认添加风格扩展 (LoRA)', 'Add LoRA Adapter'),
        message: tr(
          '该模型为风格扩展 (LoRA)，需搭配对应底模使用，无法独立运行。确认仍要添加吗？',
          'This repository is a LoRA adapter and requires a matching base model. Add anyway?',
        ),
        confirmLabel: tr('仍要添加', 'Add Anyway'),
      })
      if (!ok) return
    }
    await registerFromHub({
      repo_id: item.repo_id,
      name: item.name || item.repo_id.split('/').pop() || item.repo_id,
      modality: item.modality || 'llm_vlm',
      file_pattern: item.suggested_pattern || item.file_pattern || '',
    })
  }

  const togglePoolGpu = (gid: string) => {
    if (!caps.canEditGpuPool) return
    const next = gpuPool.includes(gid) ? gpuPool.filter((g) => g !== gid) : [...gpuPool, gid]
    if (next.length === 0) return
    invokeAction('update_polling_config', { gpu_pool: next })
    invokeAction('set_gpu', { gpu: next[0] })
  }

  const urlValue =
    urlDraft !== null ? urlDraft : state.mask_server_url ? state.masked_server_url : state.colab_server_url

  const vramPct = state.vram_total_gb > 0 ? Math.min(100, Math.round((state.vram_used_gb / state.vram_total_gb) * 100)) : 0
  const ramPct = state.ram_total_gb > 0 ? Math.min(100, Math.round((state.ram_used_gb / state.ram_total_gb) * 100)) : 0
  const diskPct = state.disk_total_gb > 0 ? Math.min(100, Math.round((state.disk_used_gb / state.disk_total_gb) * 100)) : 0

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* 52px Glass Topbar */}
      <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-3 px-6">
        <div className="flex items-center gap-2.5">
          <h1 className="text-[15px] font-semibold tracking-tight text-[var(--text-primary)]">
            {tr('算力与模型', 'Compute & Models')}
          </h1>
          <Badge tone={caps.isOnline ? 'success' : caps.isPolling ? 'accent' : hasActiveVm ? 'warning' : 'neutral'}>
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                caps.isOnline
                  ? 'bg-[var(--success)]'
                  : caps.isPolling
                    ? 'animate-pulse bg-[var(--accent)]'
                    : hasActiveVm
                      ? 'bg-[var(--warning)]'
                      : 'bg-[var(--text-muted)]'
              }`}
            />
            {caps.isOnline
              ? state.gpu_name || tr('在线', 'Online')
              : caps.isPolling
                ? tr('自动排队中', 'Queuing')
                : hasActiveVm
                  ? tr('待重连', 'Reconnect')
                  : tr('离线', 'Idle')}
          </Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!caps.isOnline ? (
            <>
              {/* GPU Priority Dropdown */}
              <div className="relative" ref={gpuDropRef}>
                <button
                  type="button"
                  disabled={!caps.canEditGpuPool}
                  onClick={() => setGpuDropOpen((v) => !v)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-50 cursor-pointer"
                >
                  <span className="text-[var(--text-muted)]">GPU:</span>
                  <span className="font-mono font-semibold">{gpuPool.join(' → ')}</span>
                  <ChevronDown className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                </button>
                {gpuDropOpen && caps.canEditGpuPool && (
                  <div className="anim-pop-down absolute right-0 top-9 z-40 w-48 rounded-2xl bg-[var(--bg-card)] p-1.5 shadow-[var(--shadow-float)]">
                    {state.gpu_choices.map((g) => {
                      const checked = gpuPool.includes(g.id)
                      return (
                        <button
                          key={g.id}
                          type="button"
                          onClick={() => togglePoolGpu(g.id)}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs cursor-pointer ${
                            checked
                              ? 'bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                              : 'text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
                          }`}
                        >
                          <span>{g.label}</span>
                          {checked && <Check className="h-3.5 w-3.5" />}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>

              {caps.canStopPolling ? (
                <button
                  type="button"
                  onClick={() => invokeAction('stop_polling')}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--danger)] px-3 text-xs font-semibold text-white hover:brightness-110 cursor-pointer"
                >
                  <Square className="h-3.5 w-3.5" />
                  {tr('停止轮询', 'Stop Polling')}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!caps.canStartPolling}
                  title={caps.disabledReasonPoll}
                  onClick={() => invokeAction('start_polling', { gpu_pool: gpuPool })}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${caps.isWaking ? 'animate-spin' : ''}`} />
                  {caps.isWaking ? tr('连接中...', 'Connecting...') : tr('连接显卡', 'Launch GPU')}
                </button>
              )}

              <button
                type="button"
                disabled={!caps.canStartPolling}
                onClick={() => setSchedOpen((v) => !v)}
                className={`inline-flex h-8 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium cursor-pointer disabled:opacity-45 ${
                  schedOpen
                    ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                    : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                }`}
              >
                <CalendarClock className="h-3.5 w-3.5" />
                {tr('定时', 'Schedule')}
              </button>

              <button
                type="button"
                onClick={() => setManualTunnelOpen((v) => !v)}
                className={`inline-flex h-8 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
                  manualTunnelOpen
                    ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                    : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                }`}
              >
                <Link2 className="h-3.5 w-3.5" />
                {tr('手动连接', 'Connect URL')}
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={state.is_waking_colab || state.is_releasing_colab}
                onClick={() => invokeAction('hot_redeploy_colab')}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${state.is_waking_colab ? 'animate-spin' : ''}`} />
                {state.is_waking_colab ? tr('更新中...', 'Updating...') : tr('更新服务', 'Update')}
              </button>
              {caps.canReleaseVm && (
                <button
                  type="button"
                  disabled={state.is_releasing_colab}
                  onClick={() =>
                    confirmAndReleaseVm(
                      '确认立即释放当前云端实例并停止计费？',
                      'Release active Colab VM now?',
                    )
                  }
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--danger-soft)] px-3 text-xs font-semibold text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white disabled:opacity-45 cursor-pointer"
                >
                  <Power className="h-3.5 w-3.5" />
                  {tr('释放显卡', 'Release GPU')}
                </button>
              )}
            </>
          )}
        </div>
      </header>

      {/* Main Scrollable Content */}
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto flex max-w-[1360px] flex-col gap-5 pb-6">
          {/* Inline Drawers (Active only when needed) */}
          {!caps.isOnline && (hasActiveVm || state.orphan_guard?.active) && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-[var(--warning-soft)] px-4 py-3 text-xs">
              <div className="font-medium text-[var(--text-primary)]">
                {state.orphan_guard?.active
                  ? tr(
                      `云端 ${state.orphan_guard.gpu || activeGpuLabel} 正在计费 (${state.display_burn_rate.toFixed(2)} CU/h) · ${state.orphan_guard.remaining_sec}s 后无操作将自动释放`,
                      `Cloud ${state.orphan_guard.gpu || activeGpuLabel} billing (${state.display_burn_rate.toFixed(2)} CU/h) · Auto-releasing in ${state.orphan_guard.remaining_sec}s`,
                    )
                  : tr(
                      `检测到云端有 ${activeVmCountDisplay} 台未连接实例（${activeGpuLabel}）运行中`,
                      `${activeVmCountDisplay} unconnected VM(s) (${activeGpuLabel}) running`,
                    )}
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={state.is_waking_colab || state.is_releasing_colab || !state.cli_logged_in}
                  onClick={() => invokeAction('hot_redeploy_colab')}
                  className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-3 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                >
                  <RefreshCw className="h-3 w-3" />
                  {tr('恢复连接', 'Recover VM')}
                </button>
                {state.orphan_guard?.active && (
                  <button
                    type="button"
                    onClick={() => invokeAction('cancel_orphan_guard')}
                    className="h-7 rounded-lg bg-[var(--bg-card)] px-2.5 text-[11px] font-medium shadow-[var(--shadow-card)] cursor-pointer"
                  >
                    {tr('暂不释放', 'Keep VM')}
                  </button>
                )}
                <button
                  type="button"
                  disabled={state.is_releasing_colab}
                  onClick={() =>
                    confirmAndReleaseVm('确认立即销毁云端实例？', 'Release all active Colab VMs now?')
                  }
                  className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--danger)] px-3 text-[11px] font-semibold text-white cursor-pointer"
                >
                  <Power className="h-3 w-3" />
                  {tr('立即释放', 'Release')}
                </button>
              </div>
            </div>
          )}

          {schedOpen && !caps.isOnline && caps.canStartPolling && (
            <div className="anim-pop-down flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-[var(--bg-card)] px-4 py-3 text-xs shadow-[var(--shadow-card)]">
              <span className="font-medium text-[var(--text-primary)]">
                {tr('预约启动时间', 'Schedule Start Time')}
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <DateTimePickerRow value={schedDatetimeStr} onChange={setSchedDatetimeStr} isEn={isEn} language={state.language} />
                <button
                  type="button"
                  onClick={() => setSchedOpen(false)}
                  className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] cursor-pointer"
                >
                  {tr('取消', 'Cancel')}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const targetMs = new Date(schedDatetimeStr).getTime()
                    const targetTs = Number.isFinite(targetMs)
                      ? Math.max(Math.floor(Date.now() / 1000) + 5, Math.floor(targetMs / 1000))
                      : Math.floor(Date.now() / 1000) + 1800
                    invokeAction('start_polling', { gpu_pool: gpuPool, scheduled_ts: targetTs })
                    setSchedOpen(false)
                  }}
                  className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white cursor-pointer"
                >
                  {tr('确认预约', 'Confirm')}
                </button>
              </div>
            </div>
          )}

          {ps.active && (
            <div className="rounded-2xl bg-[var(--accent-soft)] px-4 py-3 text-xs">
              <div className="flex items-center justify-between font-semibold text-[var(--accent)]">
                <span>
                  {ps.phase === 'scheduled'
                    ? tr(
                        `已预约 ${ps.scheduled_target_ts ? toLocalDatetimeInputValue(ps.scheduled_target_ts * 1000).replace('T', ' ') : ''} 启动 (${formatSecShort(ps.scheduled_remaining_sec)})`,
                        `Scheduled (${formatSecShort(ps.scheduled_remaining_sec)})`,
                      )
                    : ps.phase === 'cooldown'
                      ? tr(`暂停冷却中 (${formatSecShort(ps.next_action_remaining_sec)})`, `Cooldown (${formatSecShort(ps.next_action_remaining_sec)})`)
                      : tr(
                          `排队第 ${ps.current_wave}/${state.polling_config.max_waves} 轮 · 第 ${ps.current_attempt}/${state.polling_config.max_attempts_per_wave} 次 · ${ps.current_gpu}`,
                          `Round ${ps.current_wave}/${state.polling_config.max_waves} · #${ps.current_attempt}/${state.polling_config.max_attempts_per_wave} · ${ps.current_gpu}`,
                        )}
                </span>
                {ps.phase === 'waiting_interval' && <span className="font-mono">{ps.next_action_remaining_sec}s</span>}
              </div>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white/60">
                <div
                  className="h-full bg-[var(--accent)] transition-all duration-300"
                  style={{
                    width: `${Math.min(
                      100,
                      Math.max(
                        6,
                        Math.round((ps.current_attempt / Math.max(1, state.polling_config.max_attempts_per_wave)) * 100),
                      ),
                    )}%`,
                  }}
                />
              </div>
            </div>
          )}

          {state.polling_config.risk_warnings.length > 0 && (
            <button
              type="button"
              onClick={() => onOpenSettings('polling')}
              className="flex items-center justify-between gap-2 rounded-2xl bg-[var(--warning-soft)] px-4 py-2.5 text-left text-xs font-medium text-[var(--warning)] cursor-pointer"
            >
              <span className="flex items-center gap-2">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                {state.polling_config.risk_warnings[0]}
              </span>
              <span className="shrink-0 underline">{tr('调整策略', 'Adjust')}</span>
            </button>
          )}

          {(manualTunnelOpen || (state.manual_auth_required && !caps.isOnline)) && (
            <div className="anim-pop-down flex flex-col gap-2 rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)] text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-[var(--text-secondary)]">
                  {tr('服务地址', 'Server URL')}
                </span>
                <input
                  type={state.mask_server_url && urlDraft === null ? 'password' : 'text'}
                  disabled={!caps.canManualConnect}
                  value={urlValue}
                  onChange={(e) => setUrlDraft(e.target.value)}
                  onBlur={() => {
                    if (urlDraft !== null) {
                      invokeAction('set_server_url', { url: urlDraft })
                      setUrlDraft(null)
                    }
                  }}
                  placeholder="https://xxxx.gradio.live"
                  className="h-8 min-w-[240px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                />
                <button
                  type="button"
                  onClick={() => {
                    setUrlDraft(null)
                    invokeAction('toggle_mask_url')
                  }}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  {state.mask_server_url ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                </button>
                <button
                  type="button"
                  disabled={!caps.canManualConnect}
                  onClick={() => {
                    const u = urlDraft !== null ? urlDraft : state.colab_server_url
                    setUrlDraft(null)
                    invokeAction('connect_colab', { url: u })
                  }}
                  className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                >
                  {tr('连接', 'Connect')}
                </button>
              </div>
              {state.manual_auth_required && !caps.isOnline && (
                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="password"
                    value={manualPwdDraft}
                    onChange={(e) => setManualPwdDraft(e.target.value)}
                    placeholder={tr('输入访问密码...', 'Enter access password...')}
                    className="h-8 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none"
                  />
                  <button
                    type="button"
                    disabled={pendingKey === 'verify_pwd'}
                    onClick={() =>
                      void runPending('verify_pwd', async () => {
                        await invokeAction('set_admin_password', { password: manualPwdDraft })
                        await invokeAction('connect_colab', { url: urlDraft !== null ? urlDraft : state.colab_server_url })
                      })
                    }
                    className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white disabled:opacity-50 cursor-pointer"
                  >
                    {pendingKey === 'verify_pwd' ? tr('验证中…', 'Verifying…') : tr('验证', 'Verify')}
                  </button>
                </div>
              )}
            </div>
          )}

          {/* ── TOP 4-CARD KPI STRIP (TripSentry Style) ── */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {/* KPI 1: Instance & Uptime */}
            <div className="flex flex-col justify-between rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
              <div className="flex items-center justify-between text-[11.5px] font-medium text-[var(--text-muted)]">
                <span>{tr('云端实例', 'Cloud Runtime')}</span>
                <span className="font-mono text-[11px]">{state.active_vm_count} {tr('台', 'VMs')}</span>
              </div>
              <div className="mt-2 truncate text-[18px] font-semibold tracking-tight text-[var(--text-primary)]">
                {caps.isOnline ? state.gpu_name : tr('未连接', 'Offline')}
              </div>
              <div className="mt-1.5 flex items-center justify-between text-[11.5px] text-[var(--text-secondary)]">
                <span className="font-kpi-num font-mono">{formatUptime(state.uptime_seconds)}</span>
                {state.drive_persisted ? (
                  <span className="font-medium text-[var(--success)]">Drive {tr('已挂载', 'Mounted')}</span>
                ) : caps.isOnline ? (
                  <button
                    type="button"
                    onClick={() => (state.drive_config_ready ? invokeAction('hot_redeploy_colab') : onOpenSettings('storage'))}
                    className="font-medium text-[var(--accent)] hover:underline cursor-pointer"
                  >
                    {state.drive_config_ready ? tr('挂载云盘', 'Mount Drive') : tr('绑定云盘', 'Setup Drive')}
                  </button>
                ) : (
                  <span className="text-[var(--text-muted)]">{tr('待机中', 'Standing by')}</span>
                )}
              </div>
            </div>

            {/* KPI 2: Compute Balance & Burn Rate */}
            <div className="flex flex-col justify-between rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
              <div className="flex items-center justify-between text-[11.5px] font-medium text-[var(--text-muted)]">
                <span>{tr('算力余额', 'Compute Balance')}</span>
                <button
                  type="button"
                  disabled={!state.cli_logged_in}
                  onClick={() => invokeAction('refresh_account')}
                  title={tr('刷新算力余额', 'Refresh balance')}
                  className="rounded p-0.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--accent)] disabled:opacity-40 cursor-pointer"
                >
                  <RefreshCw className="h-3 w-3" />
                </button>
              </div>
              <div className="font-kpi-num mt-2 font-mono text-[22px] font-semibold tracking-tight text-[var(--text-primary)]">
                {state.display_remaining_cu.toFixed(1)} <span className="text-xs font-normal text-[var(--text-muted)]">CU</span>
              </div>
              <div className="mt-1.5 flex items-center justify-between text-[11.5px]">
                <span className="text-[var(--text-muted)]">{tr('当前消耗', 'Burn rate')}</span>
                <span className={`font-kpi-num font-mono font-medium ${state.display_burn_rate > 0 ? 'text-[var(--warning)]' : 'text-[var(--text-secondary)]'}`}>
                  {state.display_burn_rate.toFixed(2)} CU/h
                </span>
              </div>
            </div>

            {/* KPI 3: Hardware Usage Bars */}
            <div className="flex flex-col justify-between rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
              <div className="flex items-center justify-between text-[11.5px] font-medium text-[var(--text-muted)]">
                <span>{tr('硬件占用', 'Hardware')}</span>
                {backupPendingCount > 0 && (
                  <span className="text-[10.5px] text-[var(--warning)]">
                    {tr(`同步中 ${backupPendingCount}/${backupTotalCount}`, `Sync ${backupPendingCount}/${backupTotalCount}`)}
                  </span>
                )}
              </div>
              <div className="mt-2.5 flex flex-col gap-2 text-[11px]">
                <div>
                  <div className="mb-0.5 flex justify-between">
                    <span className="text-[var(--text-secondary)]">{tr('显存', 'VRAM')}</span>
                    <span className="font-kpi-num font-mono text-[var(--text-primary)]">
                      {state.vram_total_gb > 0 ? `${state.vram_used_gb.toFixed(0)}/${state.vram_total_gb.toFixed(0)} GB` : '--'}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                    <div className="h-full rounded-full bg-[var(--accent)] transition-all" style={{ width: `${vramPct}%` }} />
                  </div>
                </div>
                <div>
                  <div className="mb-0.5 flex justify-between">
                    <span className="text-[var(--text-secondary)]">{tr('内存', 'RAM')}</span>
                    <span className="font-kpi-num font-mono text-[var(--text-primary)]">
                      {state.ram_total_gb > 0 ? `${state.ram_used_gb.toFixed(0)}/${state.ram_total_gb.toFixed(0)} GB` : '--'}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                    <div className="h-full rounded-full bg-[var(--success)] transition-all" style={{ width: `${ramPct}%` }} />
                  </div>
                </div>
                <div>
                  <div className="mb-0.5 flex justify-between">
                    <span className="text-[var(--text-secondary)]">{state.drive_persisted && state.drive_total_gb > 0 ? 'Drive' : tr('磁盘', 'Disk')}</span>
                    <span className="font-kpi-num font-mono text-[var(--text-primary)]">
                      {state.drive_persisted && state.drive_total_gb > 0
                        ? formatStorageCapacity(Math.max(0, state.drive_total_gb - state.drive_free_gb), state.drive_total_gb)
                        : state.disk_total_gb > 0
                          ? `${state.disk_used_gb.toFixed(0)}/${state.disk_total_gb.toFixed(0)} GB`
                          : '--'}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                    <div className="h-full rounded-full bg-[var(--warning)] transition-all" style={{ width: `${diskPct}%` }} />
                  </div>
                </div>
              </div>
            </div>

            {/* KPI 4: Loaded Models */}
            <div className="flex flex-col justify-between rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
              <div className="flex items-center justify-between text-[11.5px] font-medium text-[var(--text-muted)]">
                <span>{tr('显存已加载', 'Loaded Models')}</span>
                <span className="font-mono text-[11px]">{state.loaded_models_detail.length}</span>
              </div>
              {state.loaded_models_detail.length === 0 ? (
                <div className="my-auto py-3 text-xs text-[var(--text-muted)]">
                  {tr('暂无加载到显卡的模型', 'No model loaded in VRAM')}
                </div>
              ) : (
                <div className="mt-2 flex max-h-[82px] flex-col gap-1.5 overflow-y-auto">
                  {state.loaded_models_detail.map((d) => (
                    <div
                      key={d.id}
                      className="flex items-center justify-between gap-2 rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1 text-xs"
                    >
                      <span className="truncate font-medium text-[var(--text-primary)]">{d.name}</span>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {d.vram_gb > 0 && <span className="font-mono text-[11px] text-[var(--text-muted)]">{d.vram_gb.toFixed(1)}G</span>}
                        <button
                          type="button"
                          disabled={caps.isPollingOrWaking || caps.isBusyModel}
                          title={tr('从显存卸载', 'Unload')}
                          onClick={() => invokeAction('unload_vram', { model_id: d.id })}
                          className="text-[var(--danger)] hover:opacity-80 disabled:opacity-40 cursor-pointer"
                        >
                          ×
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* ── MODEL LIBRARY FILTER & SEARCH ROW ── */}
          <div className="flex flex-wrap items-center justify-between gap-2.5 pt-1">
            <div className="flex flex-wrap items-center gap-2">
              <SegmentedControl<CategoryTabId>
                value={activeTab}
                onChange={(next) => {
                  if (next === 'explore') {
                    setExploreMode(true)
                  } else {
                    setExploreMode(false)
                    invokeAction('set_model_filter', { filter: next })
                  }
                }}
                options={[
                  { id: 'all', label: tr('全部', 'All') },
                  { id: 'coding', label: tr('编程', 'Coding') },
                  { id: 'chat', label: tr('对话', 'Chat') },
                  { id: 'media', label: tr('图片与视频', 'Image & Video') },
                  { id: 'audio', label: tr('音频', 'Audio') },
                  { id: 'explore', label: tr('发现', 'Discover') },
                ]}
              />

              {/* Multi-select GPU compatibility filter (blue box position) */}
              <div className="relative" ref={gpuFilterRef}>
                <button
                  type="button"
                  onClick={() => setGpuFilterOpen((v) => !v)}
                  className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium cursor-pointer transition-colors ${
                    gpuFilterLabels.length > 0
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                      : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                  }`}
                >
                  <Cpu className="h-3.5 w-3.5 shrink-0 opacity-75" />
                  <span>{gpuFilterSummary}</span>
                  <ChevronDown className="h-3.5 w-3.5 opacity-65" />
                </button>
                {gpuFilterOpen && (
                  <div className="anim-pop-down absolute left-0 top-9 z-40 w-52 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-1.5 shadow-[var(--shadow-float)]">
                    <button
                      type="button"
                      onClick={() => setGpuFilterLabels([])}
                      className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs cursor-pointer ${
                        gpuFilterLabels.length === 0
                          ? 'bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                          : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                      }`}
                    >
                      <span>{tr('全部机型（不限）', 'All GPUs')}</span>
                      {gpuFilterLabels.length === 0 && <Check className="h-3.5 w-3.5" />}
                    </button>
                    <div className="my-1 border-t border-[var(--border)]" />
                    {GPU_FILTER_OPTIONS.map((opt) => {
                      const checked = gpuFilterLabels.includes(opt.label)
                      return (
                        <button
                          key={opt.label}
                          type="button"
                          onClick={() => toggleGpuFilterLabel(opt.label)}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-xs cursor-pointer ${
                            checked
                              ? 'bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                              : 'text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
                          }`}
                        >
                          <span>{tr(opt.zh, opt.en)}</span>
                          <span
                            className={`flex h-3.5 w-3.5 items-center justify-center rounded border ${
                              checked
                                ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                                : 'border-[var(--border-strong)] bg-[var(--bg-card)]'
                            }`}
                          >
                            {checked && <Check className="h-2.5 w-2.5" />}
                          </span>
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>
            </div>

            {!exploreMode ? (
              <div className="relative w-60">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                <input
                  type="text"
                  value={localSearch}
                  onChange={(e) => setLocalSearch(e.target.value)}
                  placeholder={tr('搜索已添加模型...', 'Filter models...')}
                  className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-card)] pl-8 pr-3 text-xs outline-none focus:border-[var(--accent)]"
                />
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-1 rounded-lg bg-[var(--seg-bg)] p-0.5 text-[11px]">
                  {(
                    [
                      ['all', tr('推荐', 'Featured')],
                      ['gguf', 'GGUF'],
                      ['llm', tr('语言/编程', 'LLM')],
                      ['image_video', tr('视觉', 'Visual')],
                      ['audio', tr('音频', 'Audio')],
                    ] as const
                  ).map(([cid, clabel]) => (
                    <button
                      key={cid}
                      type="button"
                      onClick={() => {
                        setHubCategory(cid)
                        if (hubSearched) void searchHfHub(hubQuery, cid)
                      }}
                      className={`rounded-md px-2.5 py-1 cursor-pointer ${
                        hubCategory === cid
                          ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                          : 'text-[var(--text-secondary)]'
                      }`}
                    >
                      {clabel}
                    </button>
                  ))}
                </div>
                {hubSearched && (
                  <button
                    type="button"
                    onClick={() => setOnlyMainstream((v) => !v)}
                    title={tr(
                      '优先显示官方原版与主流量化仓库，隐藏个人小众微调和风格扩展 (LoRA)',
                      'Show official and trusted quantized repos only',
                    )}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-medium cursor-pointer transition-colors ${
                      onlyMainstream
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                    }`}
                  >
                    <Check className={`h-3 w-3 ${onlyMainstream ? 'opacity-100' : 'opacity-30'}`} />
                    {tr('只看官方/主流', 'Mainstream Only')}
                  </button>
                )}
                <div className="flex items-center gap-1.5">
                  <input
                    type="text"
                    value={hubQuery}
                    onChange={(e) => setHubQuery(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && void searchHfHub(hubQuery)}
                    placeholder={tr('搜索模型或作者/仓库名...', 'Search models or owner/repo...')}
                    className="h-8 w-52 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs outline-none focus:border-[var(--accent)]"
                  />
                  <button
                    type="button"
                    disabled={hubSearching}
                    onClick={() => void searchHfHub(hubQuery)}
                    className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
                  >
                    <Search className="h-3.5 w-3.5" />
                    {hubSearching ? tr('检索中...', 'Searching...') : tr('搜索', 'Search')}
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenCustomModal(directRepoCandidate)}
                    title={tr('手动填写 HuggingFace 仓库地址与文件规则', 'Manually add a HuggingFace repository')}
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    {tr('手动添加', 'Manual')}
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* ── MODEL CARDS GRID (Clean, 1 Fit Badge Only) ── */}
          {exploreMode ? (
            <div className="flex flex-col gap-3">
              {directRepoCandidate && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-4 py-2.5 text-xs">
                  <span className="text-[var(--text-secondary)]">
                    {tr('检测到具体仓库地址：', 'Repository detected: ')}
                    <span className="font-mono font-semibold text-[var(--text-primary)]">{directRepoCandidate}</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => onOpenCustomModal(directRepoCandidate)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2.5 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                  >
                    <Plus className="h-3 w-3" />
                    {tr('直接配置并添加', 'Configure & Add')}
                  </button>
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {hubSearched ? (
                  hubSearching ? (
                    <div className="col-span-full py-12 text-center text-xs text-[var(--text-muted)]">
                      {tr('正在搜索模型库...', 'Searching HuggingFace Hub...')}
                    </div>
                  ) : hubItems.length === 0 ? (
                    <div className="col-span-full py-12 text-center text-xs text-[var(--text-muted)]">
                      {tr('没有找到匹配的模型', 'No models found')}
                    </div>
                  ) : filteredHubItems.length === 0 ? (
                    <div className="col-span-full flex flex-col items-center gap-2.5 rounded-2xl bg-[var(--bg-card)] py-10 text-center text-xs text-[var(--text-muted)] shadow-[var(--shadow-card)]">
                      <span>
                        {tr(
                          `当前检索到 ${hubItems.length} 条结果，但被「${onlyMainstream ? '只看官方/主流' : ''}${onlyMainstream && gpuFilterLabels.length > 0 ? ' + ' : ''}${gpuFilterLabels.length > 0 ? 'GPU 机型' : ''}」条件过滤。`,
                          `All ${hubItems.length} result(s) were filtered out by your active filters.`,
                        )}
                      </span>
                      <div className="flex flex-wrap items-center justify-center gap-2">
                        {onlyMainstream && (
                          <button
                            type="button"
                            onClick={() => setOnlyMainstream(false)}
                            className="h-7 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-3 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                          >
                            {tr('显示含社区衍生版本', 'Show All Variants')}
                          </button>
                        )}
                        {gpuFilterLabels.length > 0 && (
                          <button
                            type="button"
                            onClick={() => setGpuFilterLabels([])}
                            className="h-7 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-3 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                          >
                            {tr('清空 GPU 筛选', 'Clear GPU Filter')}
                          </button>
                        )}
                      </div>
                    </div>
                  ) : (
                    filteredHubItems.map((item) => {
                      const alreadyAdded = installedReposSet.has(item.repo_id.trim().toLowerCase())
                      const itemSummary = tr(item.summary_zh || '', item.summary_en || '') || ''
                      const fit = item.is_lora
                        ? null
                        : getSingleFitBadge(item.gpu_fit, targetGpuLabel, state.language, gpuFilterLabels)
                      const variantLabel = (item.variant_label_zh || item.variant_label_en) ? tr(item.variant_label_zh || '', item.variant_label_en || '') : ''
                      const variantTone: 'success' | 'accent' | 'warning' | 'neutral' =
                        item.variant_kind === 'official' || item.variant_kind === 'official_quant'
                          ? 'accent'
                          : item.variant_kind === 'trusted_quant'
                            ? 'success'
                            : item.variant_kind === 'uncensored' || item.variant_kind === 'lora'
                              ? 'warning'
                              : 'neutral'
                      return (
                        <div
                          key={item.repo_id}
                          className="flex flex-col justify-between gap-3 rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)]"
                        >
                          <div>
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="truncate text-[13.5px] font-semibold text-[var(--text-primary)]">
                                  {item.name || item.repo_id}
                                </div>
                                <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--text-muted)]">
                                  {item.repo_id}
                                </div>
                              </div>
                              {fit ? (
                                <span title={fit.tooltip}>
                                  <Badge tone={fit.tone}>{fit.label}</Badge>
                                </span>
                              ) : item.is_lora ? (
                                <Badge tone="warning">{tr('风格扩展 (LoRA)', 'LoRA')}</Badge>
                              ) : null}
                            </div>

                            {variantLabel && (
                              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                                <Badge tone={variantTone}>{variantLabel}</Badge>
                                {item.is_gguf && (
                                  <span className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--text-secondary)]">
                                    {tr('可选量化档位', 'Multi-Quant')}
                                  </span>
                                )}
                              </div>
                            )}

                            {itemSummary ? (
                              <p className="mt-2 line-clamp-2 min-h-[2.3rem] text-xs leading-relaxed text-[var(--text-secondary)]">
                                {itemSummary}
                              </p>
                            ) : (
                              <p className="mt-2 min-h-[2.3rem] text-xs leading-relaxed text-[var(--text-muted)]">
                                {((item.deploy_label_zh || item.deploy_label_en) ? tr(item.deploy_label_zh || '', item.deploy_label_en || '') : '') || item.pipeline_tag || ''}
                              </p>
                            )}
                          </div>
                          <div className="flex items-center justify-between border-t border-[var(--border)] pt-2.5 text-[11px] text-[var(--text-muted)]">
                            <span className="font-mono">
                              {item.param_label ? `${item.param_label} · ` : ''}
                              {item.est_vram_gb && item.est_vram_gb > 0 ? `~${Math.round(item.est_vram_gb)}G · ` : ''}
                              ♥ {item.likes || 0}
                            </span>
                            <button
                              type="button"
                              disabled={alreadyAdded || addingRepo === item.repo_id}
                              onClick={() => void handleHubAddClick(item)}
                              className="h-7 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:bg-[var(--bg-subtle)] disabled:text-[var(--text-muted)] cursor-pointer"
                            >
                              {alreadyAdded
                                ? tr('已添加', 'Added')
                                : addingRepo === item.repo_id
                                  ? tr('添加中...', 'Adding...')
                                  : item.is_gguf
                                    ? tr('选择添加', 'Select')
                                    : tr('添加', 'Add')}
                            </button>
                          </div>
                        </div>
                      )
                    })
                  )
                ) : filteredCuratedModels.length === 0 ? (
                  <div className="col-span-full flex flex-col items-center gap-2 rounded-2xl bg-[var(--bg-card)] py-10 text-center text-xs text-[var(--text-muted)] shadow-[var(--shadow-card)]">
                    <span>{tr('当前分类和 GPU 筛选下暂无推荐模型', 'No featured models match your filters')}</span>
                    {gpuFilterLabels.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setGpuFilterLabels([])}
                        className="h-7 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-3 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                      >
                        {tr('清空 GPU 筛选', 'Clear GPU Filter')}
                      </button>
                    )}
                  </div>
                ) : (
                  filteredCuratedModels.map((item) => {
                    const alreadyAdded = item.installed || installedReposSet.has(item.repo_id.trim().toLowerCase())
                    const fit = getSingleFitBadge(item.gpu_fit, targetGpuLabel, state.language, gpuFilterLabels)
                    return (
                      <div
                        key={item.repo_id}
                        className="flex flex-col justify-between gap-3 rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)]"
                      >
                        <div>
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <div className="truncate text-[13.5px] font-semibold text-[var(--text-primary)]">
                                {item.name}
                              </div>
                              <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--text-muted)]">
                                {item.repo_id}
                              </div>
                            </div>
                            {fit && (
                              <span title={fit.tooltip}>
                                <Badge tone={fit.tone}>{fit.label}</Badge>
                              </span>
                            )}
                          </div>
                          <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                            {item.summary}
                          </p>
                        </div>
                        <div className="flex items-center justify-between border-t border-[var(--border)] pt-2.5 text-[11px] text-[var(--text-muted)]">
                          <span className="font-mono">
                            {item.param_label || item.source_channel}
                            {item.approx_size_gb > 0 ? ` · ${item.approx_size_gb.toFixed(1)} GB` : ''}
                          </span>
                          <button
                            type="button"
                            disabled={alreadyAdded || addingRepo === item.repo_id}
                            onClick={() => void handleHubAddClick(item)}
                            className="h-7 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:bg-[var(--bg-subtle)] disabled:text-[var(--text-muted)] cursor-pointer"
                          >
                            {alreadyAdded
                              ? tr('已添加', 'Added')
                              : addingRepo === item.repo_id
                                ? tr('添加中...', 'Adding...')
                                : tr('添加', 'Add')}
                          </button>
                        </div>
                      </div>
                    )
                  })
                )}
              </div>
            </div>
          ) : (
            <>
              {/* ── SELECTED MODEL INSPECTOR BAR (Keeps cards uniform height) ── */}
              {selectedModel && (() => {
                const minK = Math.max(1, selectedModel.min_ctx_k || 4)
                const maxK = Math.max(minK, selectedModel.max_ctx_k || 256)
                const defK = Math.max(minK, Math.min(maxK, selectedModel.default_ctx_k || 32))
                return (
                  <div className="flex flex-col gap-2 rounded-2xl bg-[var(--bg-card)] px-4 py-2.5 shadow-[var(--shadow-card)]">
                    <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
                      <div className="flex flex-wrap items-center gap-3">
                        <span className="font-semibold text-[var(--text-primary)]">{selectedModel.name}</span>
                        <button
                          type="button"
                          onClick={() => setShardsOpen((v) => !v)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1 font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                        >
                          <HardDrive className="h-3.5 w-3.5 text-[var(--accent)]" />
                          {tr(
                            `文件 ${state.downloaded_count}/${state.total_count}`,
                            `Files ${state.downloaded_count}/${state.total_count}`,
                          )}
                          {state.total_size_gb > 0 && (
                            <span className="font-mono text-[var(--success)]">({state.total_size_gb.toFixed(1)}G)</span>
                          )}
                          {shardsOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                        </button>
                      </div>

                      <div className="flex flex-wrap items-center gap-3">
                        {selectedModel.modality === 'llm_vlm' && (
                          <div className="flex items-center gap-1.5">
                            <span className="text-[11px] text-[var(--text-muted)]">{tr('上下文', 'Context')}</span>
                            <input
                              type="number"
                              min={minK}
                              max={maxK}
                              step={1}
                              value={ctxDraft}
                              onChange={(e) => setCtxDraft(e.target.value)}
                              onBlur={() => commitContextLength(ctxDraft, selectedModel)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                  commitContextLength(ctxDraft, selectedModel)
                                  ;(e.target as HTMLInputElement).blur()
                                }
                              }}
                              title={tr(`范围 ${minK}~${maxK}K，默认 ${defK}K`, `Range ${minK}-${maxK}K`)}
                              className="h-6 w-14 rounded-md border border-[var(--border)] bg-[var(--bg-input)] px-1.5 text-right font-mono text-[11px] font-semibold text-[var(--accent)] outline-none focus:border-[var(--accent)]"
                            />
                            <span className="font-mono text-[11px] text-[var(--text-secondary)]">K</span>
                          </div>
                        )}

                        {caps.isOnline && !state.drive_persisted && (
                          <div className="flex items-center gap-2 rounded-lg bg-[var(--warning-soft)] px-2.5 py-1 text-[11px] text-[var(--warning)]">
                            <span>
                              {state.drive_config_ready
                                ? tr('云盘未挂载', 'Drive not mounted')
                                : tr('未绑定云盘', 'Drive unlinked')}
                            </span>
                            <button
                              type="button"
                              disabled={state.drive_auth_busy || state.is_waking_colab}
                              onClick={() =>
                                invokeAction(state.drive_config_ready ? 'hot_redeploy_colab' : 'start_drive_quick_auth')
                              }
                              className="rounded bg-[var(--accent)] px-2 py-0.5 text-[10.5px] font-semibold text-white cursor-pointer"
                            >
                              {state.drive_config_ready ? tr('挂载', 'Mount') : tr('绑定', 'Bind')}
                            </button>
                          </div>
                        )}
                      </div>
                    </div>

                    {caps.isSelectedModelBusy && (
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                        <div
                          className="h-full bg-[var(--accent)] transition-all duration-200"
                          style={{ width: `${Math.max(4, Math.round(state.model_task_progress * 100))}%` }}
                        />
                      </div>
                    )}

                    {shardsOpen && (
                      <div className="max-h-32 overflow-y-auto rounded-xl bg-[var(--bg-subtle)] p-2.5 font-mono text-[11px]">
                        {state.model_files.map((f) => (
                          <div key={f.name} className="flex items-center justify-between py-0.5">
                            <span className={f.exists ? 'text-[var(--success)]' : 'text-[var(--text-secondary)]'}>
                              {f.exists ? '✓' : '○'} {f.name.split('/').pop()}
                            </span>
                            <span className="text-[var(--text-muted)]">
                              {f.exists && f.size_gb > 0 ? `${f.size_gb.toFixed(1)}G` : f.exists ? 'OK' : '--'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })()}

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 items-stretch">
                {visibleModels.map((m) => {
                  const isSelected = m.id === state.selected_model_id
                  const isLoaded = loadedSet.has(m.id)
                  const isDownloadingThis = state.is_downloading_weights && state.downloading_model_id === m.id
                  const isVerifyingThis = isDownloadingThis && state.is_verifying_weights
                  const isLoadingThis = state.is_loading_model && state.loading_model_id === m.id
                  const taskPct = Math.max(1, Math.min(100, Math.round((state.model_task_progress || 0) * 100)))
                  const fit = getSingleFitBadge(m.gpu_fit, targetGpuLabel, state.language, gpuFilterLabels)
                  const menuOpen = isSelected && cardMenuModelId === m.id

                  const statusBadge = isVerifyingThis ? (
                    <Badge tone="accent">{tr(`校验 ${taskPct}%`, `Verify ${taskPct}%`)}</Badge>
                  ) : isDownloadingThis ? (
                    <Badge tone="accent">{tr(`下载 ${taskPct}%`, `DL ${taskPct}%`)}</Badge>
                  ) : isLoadingThis ? (
                    <Badge tone="accent">{tr(`加载 ${taskPct}%`, `Load ${taskPct}%`)}</Badge>
                  ) : isLoaded ? (
                    <Badge tone="success">{tr('运行中', 'Loaded')}</Badge>
                  ) : fit ? (
                    <span title={fit.tooltip}>
                      <Badge tone={fit.tone}>{fit.label}</Badge>
                    </span>
                  ) : null

                  // Primary action buttons chosen by GPU & download state; less-used ones fold into "..." menu
                  const renderSelectedTopActions = () => {
                    if (isDownloadingThis || isVerifyingThis || isLoadingThis) {
                      return (
                        <>
                          {statusBadge}
                          <button
                            type="button"
                            onClick={() => invokeAction('navigate_workspace', { model_id: m.id })}
                            className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--success)] px-2.5 text-[11px] font-semibold text-white hover:opacity-90 cursor-pointer"
                          >
                            {tr('工作台', 'Open')}
                            <ArrowRight className="h-3 w-3" />
                          </button>
                        </>
                      )
                    }

                    if (!caps.isOnline) {
                      return (
                        <button
                          type="button"
                          onClick={() => invokeAction('navigate_workspace', { model_id: m.id })}
                          className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--success)] px-2.5 text-[11px] font-semibold text-white hover:opacity-90 cursor-pointer"
                        >
                          {tr('工作台', 'Open')}
                          <ArrowRight className="h-3 w-3" />
                        </button>
                      )
                    }

                    if (isLoaded) {
                      return (
                        <>
                          {caps.canUnloadVram && (
                            <button
                              type="button"
                              disabled={pendingKey === `unload_${m.id}`}
                              onClick={() => void runPending(`unload_${m.id}`, () => invokeAction('unload_vram', { model_id: m.id }))}
                              className="h-7 rounded-lg bg-[var(--danger-soft)] px-2.5 text-[11px] font-semibold text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white disabled:opacity-45 cursor-pointer"
                            >
                              {pendingKey === `unload_${m.id}` ? tr('卸载中…', 'Unloading…') : tr('卸载', 'Unload')}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => invokeAction('navigate_workspace', { model_id: m.id })}
                            className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--success)] px-2.5 text-[11px] font-semibold text-white hover:opacity-90 cursor-pointer"
                          >
                            {tr('工作台', 'Open')}
                            <ArrowRight className="h-3 w-3" />
                          </button>
                        </>
                      )
                    }

                    if (state.all_downloaded) {
                      return (
                        <button
                          type="button"
                          disabled={!caps.canLoadVram || pendingKey === `load_${m.id}`}
                          title={caps.disabledReasonVram || (!state.all_downloaded ? tr('请先下载模型', 'Download first') : '')}
                          onClick={() => void runPending(`load_${m.id}`, () => invokeAction('load_vram'))}
                          className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                        >
                          <Cpu className="h-3 w-3" />
                          {pendingKey === `load_${m.id}` ? tr('加载中…', 'Loading…') : tr('加载显存', 'Load')}
                        </button>
                      )
                    }

                    return (
                      <button
                        type="button"
                        disabled={!caps.canDownloadWeights || pendingKey === `dl_${m.id}`}
                        title={caps.disabledReasonVram}
                        onClick={() => void runPending(`dl_${m.id}`, () => invokeAction('download_weights'))}
                        className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                      >
                        <Download className="h-3 w-3" />
                        {pendingKey === `dl_${m.id}` ? tr('开始中…', 'Starting…') : tr('下载', 'Download')}
                      </button>
                    )
                  }

                  return (
                    <div
                      key={m.id}
                      onClick={() => {
                        if (!isSelected) invokeAction('select_model', { model_id: m.id })
                      }}
                      className={`relative flex flex-col justify-between gap-2.5 rounded-2xl bg-[var(--bg-card)] p-4 transition-all duration-150 cursor-pointer ${
                        isSelected
                          ? 'ring-2 ring-[var(--accent)] shadow-[var(--shadow-card-hover)]'
                          : 'shadow-[var(--shadow-card)] hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)]'
                      }`}
                    >
                      {/* Title + Right Status / Compact Actions */}
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-[14px] font-semibold text-[var(--text-primary)]">{m.name}</div>
                          <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--text-muted)]">
                            {m.repo_id}
                          </div>
                        </div>

                        {isSelected ? (
                          <div
                            data-model-card-menu="true"
                            onClick={(e) => e.stopPropagation()}
                            className="relative flex shrink-0 items-center gap-1.5"
                          >
                            {renderSelectedTopActions()}
                            <button
                              type="button"
                              title={tr('更多操作', 'More actions')}
                              onClick={() => setCardMenuModelId(menuOpen ? null : m.id)}
                              className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                            >
                              <MoreHorizontal className="h-3.5 w-3.5" />
                            </button>

                            {menuOpen && (
                              <div className="absolute right-0 top-full z-30 mt-1.5 flex min-w-[144px] flex-col gap-0.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1.5 shadow-[var(--shadow-float)]">
                                <button
                                  type="button"
                                  disabled={!caps.canDownloadWeights}
                                  onClick={() => {
                                    setCardMenuModelId(null)
                                    invokeAction('download_weights')
                                  }}
                                  className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                                >
                                  <Download className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                                  {state.all_downloaded ? tr('校验文件', 'Verify Files') : tr('下载权重', 'Download')}
                                </button>

                                <button
                                  type="button"
                                  disabled={!caps.canLoadVram}
                                  onClick={() => {
                                    setCardMenuModelId(null)
                                    invokeAction('load_vram')
                                  }}
                                  className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                                >
                                  <Cpu className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                                  {isLoaded ? tr('重新加载', 'Reload') : tr('加载显存', 'Load VRAM')}
                                </button>

                                <button
                                  type="button"
                                  onClick={() => {
                                    setCardMenuModelId(null)
                                    invokeAction('navigate_workspace', { model_id: m.id })
                                  }}
                                  className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                                >
                                  <ArrowRight className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                                  {tr('进入工作台', 'Open Workspace')}
                                </button>

                                {m.is_custom && (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setCardMenuModelId(null)
                                      invokeAction('remove_custom_model', { model_id: m.id })
                                    }}
                                    className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--danger)] hover:bg-[var(--danger-soft)] cursor-pointer"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                    {tr('删除模型', 'Remove')}
                                  </button>
                                )}
                              </div>
                            )}
                          </div>
                        ) : (
                          <div className="flex shrink-0 items-center gap-1.5">
                            {statusBadge}
                            {m.is_custom && (
                              <button
                                type="button"
                                onClick={async (e) => {
                                  e.stopPropagation()
                                  const ok = await showConfirm({
                                    tone: 'danger',
                                    title: tr('移除自定义模型', 'Remove Custom Model'),
                                    message: tr(`确认从列表移除「${m.name}」？`, `Remove "${m.name}" from list?`),
                                    confirmLabel: tr('移除', 'Remove'),
                                  })
                                  if (ok) void invokeAction('remove_custom_model', { model_id: m.id })
                                }}
                                className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Concise Meta & Fit Tag */}
                      <div className="flex items-center justify-between gap-2 text-[11.5px] text-[var(--text-muted)]">
                        <div className="flex min-w-0 items-center gap-2">
                          <span className="truncate">{m.badge}</span>
                        </div>
                        {m.approx_size_gb > 0 && <span className="shrink-0 font-mono">{m.approx_size_gb.toFixed(1)} GB</span>}
                      </div>

                      <p className="line-clamp-2 min-h-[2.3rem] text-xs leading-relaxed text-[var(--text-secondary)]">
                        {m.summary || ' '}
                      </p>
                    </div>
                  )
                })}
                {visibleModels.length === 0 && (
                  <div className="col-span-full flex flex-col items-center gap-2 rounded-2xl bg-[var(--bg-card)] py-10 text-center text-xs text-[var(--text-muted)] shadow-[var(--shadow-card)]">
                    <span>{tr('没有符合当前筛选条件的已添加模型', 'No models match your active filters')}</span>
                    {gpuFilterLabels.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setGpuFilterLabels([])}
                        className="h-7 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-3 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                      >
                        {tr('清空 GPU 筛选', 'Clear GPU Filter')}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      <QuantPickerModal
        open={quantTarget !== null}
        state={state}
        target={quantTarget}
        targetGpuLabel={targetGpuLabel}
        onClose={() => setQuantTarget(null)}
        onConfirm={async (filePattern) => {
          if (!quantTarget) return
          await registerFromHub({
            repo_id: quantTarget.repo_id,
            name: quantTarget.name,
            modality: quantTarget.modality,
            file_pattern: filePattern,
          })
        }}
      />
    </div>
  )
}
