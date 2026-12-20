import { createTr } from '../i18n'
import React, { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Clock,
  ListTodo,
  Moon,
  Play,
  Plus,
  RotateCcw,
  Square,
  Trash2,
  Workflow,
  X,
  XCircle,
  Zap,
} from 'lucide-react'
import { invokeAction } from '../api'
import type { AppState, TaskCenterItem, VramPolicy } from '../types'
import { useAppDialog } from '../components/AppDialogProvider'
import { DateTimePickerRow, toLocalDatetimeInputValue } from '../components/DateTimePickerRow'
import { Badge, SegmentedControl, Select, ToggleSwitch } from '../components/UiPrimitives'

type TaskViewTab = 'all' | 'running' | 'queued' | 'history'

function formatClock(ts: number | null): string {
  if (!ts) return '--'
  const d = new Date(ts * 1000)
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(
    d.getHours(),
  ).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export function TaskCenterPage({ state }: { state: AppState }) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const { showConfirm } = useAppDialog()

  const [viewTab, setViewTab] = useState<TaskViewTab>('all')
  const [modalOpen, setModalOpen] = useState(false)
  const [showAdvancedTask, setShowAdvancedTask] = useState(false)
  const [creating, setCreating] = useState(false)
  const [busyTaskMap, setBusyTaskMap] = useState<Record<string, boolean>>({})
  const dlgRef = useRef<HTMLDialogElement | null>(null)

  const runTaskOp = async (key: string, fn: () => Promise<unknown>) => {
    if (busyTaskMap[key]) return
    setBusyTaskMap((prev) => ({ ...prev, [key]: true }))
    try {
      await fn()
    } finally {
      setBusyTaskMap((prev) => {
        const next = { ...prev }
        delete next[key]
        return next
      })
    }
  }

  const [name, setName] = useState('')
  const [taskType, setTaskType] = useState<'media_gen' | 'coding_ready' | 'comfy_workflow'>('media_gen')
  const [triggerMode, setTriggerMode] = useState<'on_server_ready' | 'scheduled'>('on_server_ready')
  const [schedTimeStr, setSchedTimeStr] = useState(() => toLocalDatetimeInputValue(Date.now() + 30 * 60 * 1000))
  const [targetGpus, setTargetGpus] = useState<string[]>(['A100', 'L4'])
  const [autoPoll, setAutoPoll] = useState(true)
  const [taskVramPolicy, setTaskVramPolicy] = useState<VramPolicy>(state.vram_policy)
  const [modelId, setModelId] = useState(state.selected_model_id)
  const [contextK, setContextK] = useState(state.context_length_k)
  const [prompt, setPrompt] = useState(state.visual_prompt)
  const [comfyPackId, setComfyPackId] = useState(state.comfy_preset_packs[0]?.id || 'wan22_i2v_pack')

  useEffect(() => {
    const dlg = dlgRef.current
    if (!dlg) return
    if (modalOpen && !dlg.open) {
      dlg.showModal()
    } else if (!modalOpen && dlg.open) {
      dlg.close()
    }
  }, [modalOpen])

  const selectedTaskModel = state.all_models.find((m) => m.id === modelId)
  const ctxMinK = Math.max(1, selectedTaskModel?.min_ctx_k || 4)
  const ctxMaxK = Math.max(ctxMinK, selectedTaskModel?.max_ctx_k || 256)
  const ctxDefaultK = Math.max(ctxMinK, Math.min(ctxMaxK, selectedTaskModel?.default_ctx_k || 32))

  const clampTaskCtxK = (raw: number) =>
    Number.isFinite(raw) ? Math.max(ctxMinK, Math.min(ctxMaxK, Math.round(raw))) : ctxDefaultK

  const runningTasks = state.tasks.filter((t) => t.status === 'running')
  const queuedTasks = state.tasks.filter((t) => t.status === 'pending' || t.status === 'waiting_server')
  const historyTasks = state.tasks.filter(
    (t) => t.status === 'completed' || t.status === 'failed' || t.status === 'cancelled',
  )

  const filteredTasks: TaskCenterItem[] = (() => {
    if (viewTab === 'running') return runningTasks
    if (viewTab === 'queued') return queuedTasks
    if (viewTab === 'history') return historyTasks
    return [...runningTasks, ...queuedTasks, ...historyTasks]
  })()

  const toggleGpu = (gid: string) => {
    setTargetGpus((prev) => (prev.includes(gid) ? prev.filter((x) => x !== gid) : [...prev, gid]))
  }

  const openBlankCreate = () => {
    setName('')
    setTaskVramPolicy(state.vram_policy)
    setModelId(state.selected_model_id)
    setContextK(state.context_length_k)
    setModalOpen(true)
  }

  const applyPresetScenario = (preset: 'nightly_video' | 'coding_auto' | 'comfy_auto') => {
    if (preset === 'nightly_video') {
      const mediaModel =
        state.all_models.find((m) => m.modality === 'video_audio' || m.modality === 'video' || m.modality === 'image') ||
        state.all_models[0]
      setName(tr('定时媒体生成', 'Scheduled Media'))
      setTaskType('media_gen')
      setTriggerMode('scheduled')
      setSchedTimeStr(toLocalDatetimeInputValue(Date.now() + 2 * 60 * 60 * 1000))
      setTargetGpus(['A100', 'L4'])
      setTaskVramPolicy('exclusive')
      setAutoPoll(true)
      if (mediaModel) setModelId(mediaModel.id)
    } else if (preset === 'coding_auto') {
      const llmModel = state.all_models.find((m) => m.modality === 'llm_vlm')
      setName(tr('加载编程模型', 'Load Coding Model'))
      setTaskType('coding_ready')
      setTriggerMode('on_server_ready')
      setTargetGpus(['G4', 'H100', 'A100'])
      setTaskVramPolicy('coexist')
      setAutoPoll(true)
      if (llmModel) {
        setModelId(llmModel.id)
        setContextK(llmModel.default_ctx_k || 32)
      }
    } else {
      setName(tr('启动 ComfyUI', 'Start ComfyUI'))
      setTaskType('comfy_workflow')
      setTriggerMode('on_server_ready')
      setTargetGpus(['A100', 'L4'])
      setTaskVramPolicy('exclusive')
      setAutoPoll(true)
    }
    setModalOpen(true)
  }

  const handleCreate = async () => {
    if (creating) return
    setCreating(true)
    try {
      const schedTs =
        triggerMode === 'scheduled' && schedTimeStr
          ? Math.floor(new Date(schedTimeStr).getTime() / 1000)
          : null
      const defaultTitle =
        taskType === 'coding_ready'
          ? tr('加载编程模型', 'Load Coding Model')
          : taskType === 'comfy_workflow'
            ? tr('启动 ComfyUI', 'Start ComfyUI')
            : tr('媒体生成', 'Media Generation')
      await invokeAction('add_task', {
        name: name.trim() || defaultTitle,
        task_type: taskType,
        trigger_mode: triggerMode,
        scheduled_ts: schedTs,
        target_gpus: targetGpus,
        auto_poll_if_offline: autoPoll,
        vram_policy: taskVramPolicy,
        model_id: modelId,
        context_k: contextK,
        prompt,
        comfy_pack_id: comfyPackId,
      })
      setName('')
      setModalOpen(false)
      if (viewTab === 'history') setViewTab('all')
    } finally {
      setCreating(false)
    }
  }

  const handleRerunTask = async (t: TaskCenterItem) => {
    await runTaskOp(`rerun_${t.id}`, async () => {
      await invokeAction('add_task', {
        name: t.name,
        task_type: t.task_type,
        trigger_mode: 'on_server_ready',
        scheduled_ts: null,
        target_gpus: t.target_gpus,
        auto_poll_if_offline: t.auto_poll_if_offline,
        vram_policy: t.vram_policy || state.vram_policy,
        model_id: t.model_id,
        context_k: t.context_k,
        prompt: t.prompt,
        comfy_pack_id: t.comfy_pack_id,
      })
      if (viewTab === 'history') setViewTab('all')
    })
  }

  const taskTypeLabel = (tt: TaskCenterItem['task_type']) => {
    if (tt === 'coding_ready') return tr('编程模型', 'Coding')
    if (tt === 'comfy_workflow') return 'ComfyUI'
    return tr('媒体生成', 'Media')
  }

  const modelNameById = (mid: string) => state.all_models.find((m) => m.id === mid)?.name || mid

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-[var(--bg-app)]">
      {/* Unified 52px Glass Topbar */}
      <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-3 px-6">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex shrink-0 items-center gap-2">
            <ListTodo className="h-4 w-4 text-[var(--accent)]" />
            <h1 className="text-[14.5px] font-semibold tracking-tight text-[var(--text-primary)]">
              {tr('计划任务', 'Tasks')}
            </h1>
          </div>

          <SegmentedControl<TaskViewTab>
            value={viewTab}
            onChange={setViewTab}
            options={[
              { id: 'all', label: tr(`全部 ${state.tasks.length}`, `All ${state.tasks.length}`) },
              { id: 'running', label: tr(`运行 ${runningTasks.length}`, `Running ${runningTasks.length}`) },
              { id: 'queued', label: tr(`排队 ${queuedTasks.length}`, `Queued ${queuedTasks.length}`) },
              { id: 'history', label: tr(`历史 ${historyTasks.length}`, `History ${historyTasks.length}`) },
            ]}
          />
        </div>

        <div className="flex shrink-0 items-center gap-2.5">
          <div
            className="hidden items-center gap-1.5 md:flex"
            title={tr('后台自动调度任务时的显存管理规则', 'Background GPU memory policy for scheduled tasks')}
          >
              <span className="text-[11.5px] font-medium text-[var(--text-muted)]">
                {tr('显存占用', 'VRAM Mode')}
              </span>
              <Select
                value={state.vram_policy}
                onChange={(pid) => invokeAction('set_vram_policy', { policy: pid })}
                className="w-[132px]"
                options={[
                  { id: 'exclusive', value: 'exclusive', label: tr('优先独占', 'Exclusive') },
                  { id: 'coexist', value: 'coexist', label: tr('尽量共存', 'Coexist') },
                  {
                    id: 'idle_reclaim',
                    value: 'idle_reclaim',
                    label: tr(`闲置 ${state.idle_reclaim_minutes}m 回收`, `Idle ${state.idle_reclaim_minutes}m`),
                  },
                ].map((o) => ({ value: o.value, label: o.label }))}
              />
          </div>

          <button
            type="button"
            onClick={openBlankCreate}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
            {tr('新建任务', 'New Task')}
          </button>
        </div>
      </header>

      {/* Main Scrollable Content */}
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto flex w-full max-w-[1160px] flex-col gap-5 pb-6">
          {/* Quick Presets Row (Always accessible) */}
          <div>
            <div className="mb-2.5 text-[11.5px] font-semibold tracking-wide text-[var(--text-muted)]">
              {tr('预设模板', 'Presets')}
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <button
                type="button"
                onClick={() => applyPresetScenario('nightly_video')}
                className="flex items-center gap-3 rounded-2xl bg-[var(--bg-card)] px-4 py-3.5 text-left shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)] cursor-pointer"
              >
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[var(--bg-subtle)] text-[var(--accent)]">
                  <Moon className="h-4 w-4" />
                </div>
                <span className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                  {tr('定时媒体生成', 'Scheduled Media')}
                </span>
              </button>

              <button
                type="button"
                onClick={() => applyPresetScenario('coding_auto')}
                className="flex items-center gap-3 rounded-2xl bg-[var(--bg-card)] px-4 py-3.5 text-left shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)] cursor-pointer"
              >
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[var(--bg-subtle)] text-[var(--accent)]">
                  <Zap className="h-4 w-4" />
                </div>
                <span className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                  {tr('加载编程模型', 'Load Coding Model')}
                </span>
              </button>

              <button
                type="button"
                onClick={() => applyPresetScenario('comfy_auto')}
                className="flex items-center gap-3 rounded-2xl bg-[var(--bg-card)] px-4 py-3.5 text-left shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)] cursor-pointer"
              >
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[var(--bg-subtle)] text-[var(--accent)]">
                  <Workflow className="h-4 w-4" />
                </div>
                <span className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                  {tr('启动 ComfyUI', 'Start ComfyUI')}
                </span>
              </button>
            </div>
          </div>

          {/* Unified Tasks List */}
          <div>
            <div className="mb-2.5 flex items-center justify-between">
              <span className="text-[11.5px] font-semibold tracking-wide text-[var(--text-muted)]">
                {viewTab === 'all'
                  ? tr('全部任务', 'All Tasks')
                  : viewTab === 'running'
                    ? tr('运行中任务', 'Running Tasks')
                    : viewTab === 'queued'
                      ? tr('排队等待中', 'Queued Tasks')
                      : tr('执行历史', 'History')}
              </span>
            </div>

            {filteredTasks.length === 0 ? (
              <div className="flex flex-col items-center justify-center gap-3 rounded-2xl bg-[var(--bg-card)] py-14 text-center shadow-[var(--shadow-card)]">
                <Clock className="h-7 w-7 text-[var(--text-muted)] opacity-55" />
                <div className="text-xs text-[var(--text-muted)]">
                  {viewTab === 'all' ? tr('暂无计划任务', 'No tasks') : tr('暂无任务', 'No tasks')}
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-3">
                {filteredTasks.map((t) => {
                  const isRunning = t.status === 'running'
                  const isQueued = t.status === 'pending' || t.status === 'waiting_server'
                  const isDone = t.status === 'completed'
                  const isFailed = t.status === 'failed'
                  const durSec =
                    t.started_ts && t.finished_ts ? Math.max(1, Math.round(t.finished_ts - t.started_ts)) : null

                  return (
                    <div
                      key={t.id}
                      className={`flex flex-col gap-3 rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)] transition-all duration-150 hover:shadow-[var(--shadow-card-hover)] ${
                        isRunning ? 'ring-2 ring-[var(--accent)]/60' : ''
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                          <span className="truncate text-[13.5px] font-semibold text-[var(--text-primary)]">
                            {t.name}
                          </span>

                          {isRunning ? (
                            <Badge tone="accent">{t.matched_gpu || tr('执行中', 'Running')}</Badge>
                          ) : isQueued ? (
                            <Badge tone={t.status === 'pending' ? 'warning' : 'accent'}>
                              {t.status === 'pending' ? (
                                <span className="font-kpi-num inline-flex items-center gap-1">
                                  <CalendarClock className="h-3 w-3" />
                                  {formatClock(t.scheduled_ts)}
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1">
                                  <Clock className="h-3 w-3" />
                                  {tr('等待显卡就绪', 'Waiting GPU')}
                                </span>
                              )}
                            </Badge>
                          ) : (
                            <Badge tone={isDone ? 'success' : isFailed ? 'danger' : 'neutral'}>
                              {isDone ? <CheckCircle2 className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}
                              {isDone ? tr('已完成', 'Done') : isFailed ? tr('失败', 'Failed') : tr('已取消', 'Cancelled')}
                            </Badge>
                          )}

                          <Badge tone="neutral">{taskTypeLabel(t.task_type)}</Badge>
                          <Badge tone="neutral">
                            {t.target_gpus.length > 0 ? t.target_gpus.join(' / ') : tr('任意显卡', 'Any GPU')}
                          </Badge>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          {isRunning && (
                            <button
                              type="button"
                              disabled={Boolean(busyTaskMap[`cancel_${t.id}`])}
                              onClick={() => void runTaskOp(`cancel_${t.id}`, () => invokeAction('cancel_task', { task_id: t.id }))}
                              className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--danger-soft)] px-2.5 text-[11px] font-semibold text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white disabled:opacity-45 cursor-pointer"
                            >
                              <Square className="h-3 w-3" />
                              {busyTaskMap[`cancel_${t.id}`] ? tr('中止中…', 'Stopping…') : tr('中止', 'Stop')}
                            </button>
                          )}

                          {isQueued && (
                            <>
                              <button
                                type="button"
                                disabled={
                                  !state.is_connected ||
                                  state.polling_state.active ||
                                  state.is_waking_colab ||
                                  Boolean(busyTaskMap[`run_${t.id}`])
                                }
                                onClick={() => void runTaskOp(`run_${t.id}`, () => invokeAction('trigger_task_now', { task_id: t.id }))}
                                className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                              >
                                <Play className="h-3 w-3" />
                                {busyTaskMap[`run_${t.id}`] ? tr('启动中…', 'Starting…') : tr('立即执行', 'Run')}
                              </button>
                              <button
                                type="button"
                                disabled={Boolean(busyTaskMap[`cancel_${t.id}`])}
                                onClick={() => void runTaskOp(`cancel_${t.id}`, () => invokeAction('cancel_task', { task_id: t.id }))}
                                className="inline-flex h-7 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2.5 text-[11px] font-medium text-[var(--text-secondary)] hover:text-[var(--danger)] disabled:opacity-45 cursor-pointer"
                              >
                                {busyTaskMap[`cancel_${t.id}`] ? tr('取消中…', 'Cancelling…') : tr('取消', 'Cancel')}
                              </button>
                            </>
                          )}

                          {!isRunning && !isQueued && (
                            <>
                              {t.output_media_path && (
                                <button
                                  type="button"
                                  onClick={async () => {
                                    await invokeAction('select_local_media', { path: t.output_media_path })
                                    await invokeAction('set_nav_page', { page: 'media_studio' })
                                  }}
                                  className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--success)] px-2.5 text-[11px] font-semibold text-white hover:opacity-90 cursor-pointer"
                                >
                                  {tr('查看成片', 'View')}
                                  <ArrowRight className="h-3 w-3" />
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={Boolean(busyTaskMap[`rerun_${t.id}`])}
                                onClick={() => void handleRerunTask(t)}
                                className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:opacity-45 cursor-pointer"
                              >
                                <RotateCcw className="h-3 w-3" />
                                {busyTaskMap[`rerun_${t.id}`]
                                  ? tr('提交中…', 'Working…')
                                  : isFailed
                                    ? tr('重试', 'Retry')
                                    : tr('再次执行', 'Rerun')}
                              </button>
                              <button
                                type="button"
                                disabled={Boolean(busyTaskMap[`del_${t.id}`])}
                                title={tr('删除', 'Delete')}
                                onClick={async () => {
                                  const ok = await showConfirm({
                                    tone: 'danger',
                                    title: tr('删除任务', 'Delete Task'),
                                    message: tr(`确认删除任务「${t.name}」？`, `Delete task "${t.name}"?`),
                                    confirmLabel: tr('删除', 'Delete'),
                                  })
                                  if (!ok) return
                                  await runTaskOp(`del_${t.id}`, () => invokeAction('delete_task', { task_id: t.id }))
                                }}
                                className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] disabled:opacity-45 cursor-pointer"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </>
                          )}
                        </div>
                      </div>

                      {isRunning && (
                        <div className="flex flex-col gap-1.5">
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                            <div
                              className="h-full bg-[var(--accent)] transition-all duration-300"
                              style={{ width: `${Math.max(5, Math.round(t.progress * 100))}%` }}
                            />
                          </div>
                          <div className="text-[11.5px] font-medium text-[var(--accent)]">{t.step_text}</div>
                        </div>
                      )}

                      {!isRunning && (
                        <div className="font-kpi-num flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[var(--text-muted)]">
                          <div className="flex flex-wrap items-center gap-2">
                            {t.task_type !== 'comfy_workflow' && t.model_id && (
                              <span>{modelNameById(t.model_id)}</span>
                            )}
                            {!isQueued && (
                              <span>
                                {t.matched_gpu || '--'}
                                {durSec !== null ? ` · ${durSec}s` : ''} · {formatClock(t.finished_ts)}
                              </span>
                            )}
                            {isQueued && t.step_text && <span>{t.step_text}</span>}
                          </div>
                          {(t.error_message || t.result_summary) && (
                            <span className={isFailed ? 'text-[var(--danger)]' : 'text-[var(--text-secondary)]'}>
                              {t.error_message || t.result_summary}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Centered Modal for New Task */}
      <dialog
        ref={dlgRef}
        onCancel={(e) => {
          e.preventDefault()
          setModalOpen(false)
        }}
        onClick={(e) => {
          if (e.target === dlgRef.current) setModalOpen(false)
        }}
        className="m-auto box-border w-[min(680px,94vw)] max-w-[94vw] overflow-hidden rounded-2xl bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-[var(--shadow-float)] backdrop:bg-black/45 backdrop:backdrop-blur-[2px]"
      >
        <div className="flex max-h-[86vh] flex-col overflow-hidden">
          <div className="flex shrink-0 items-center justify-between border-b border-[var(--border)] px-5 py-3.5">
            <div className="flex items-center gap-2">
              <ListTodo className="h-4 w-4 text-[var(--accent)]" />
              <span className="text-sm font-bold">{tr('新建计划任务', 'New Task')}</span>
            </div>
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex-1 space-y-3.5 overflow-y-auto p-5">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div className="flex flex-col gap-1.5">
                <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                  {tr('任务名称', 'Task Name')}
                </span>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={tr('例如：凌晨用 A100 生成视频', 'e.g., Nightly A100 render')}
                  className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs outline-none focus:border-[var(--accent)]"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                  {tr('任务类型', 'Task Type')}
                </span>
                <Select
                  value={taskType}
                  onChange={(v) => setTaskType(v as 'media_gen' | 'coding_ready' | 'comfy_workflow')}
                  options={[
                    { value: 'media_gen', label: tr('媒体生成', 'Media Generation') },
                    { value: 'coding_ready', label: tr('加载编程模型', 'Load Coding Model') },
                    { value: 'comfy_workflow', label: tr('启动 ComfyUI', 'Start ComfyUI') },
                  ]}
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                  {tr('触发方式', 'Trigger')}
                </span>
                <Select
                  value={triggerMode}
                  onChange={(v) => setTriggerMode(v as 'on_server_ready' | 'scheduled')}
                  options={[
                    { value: 'on_server_ready', label: tr('显卡就绪时', 'On GPU Ready') },
                    { value: 'scheduled', label: tr('定时执行', 'Scheduled') },
                  ]}
                />
              </div>
            </div>

            {triggerMode === 'scheduled' && (
              <div className="flex flex-col gap-1.5">
                <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                  {tr('预约启动时间', 'Scheduled At')}
                </span>
                <DateTimePickerRow value={schedTimeStr} onChange={setSchedTimeStr} isEn={isEn} language={state.language} />
              </div>
            )}

            <div className="grid grid-cols-1 gap-3">
              {taskType === 'comfy_workflow' ? (
                <div className="flex flex-col gap-1.5">
                  <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                    {tr('ComfyUI 工作流', 'Workflow Pack')}
                  </span>
                  <Select
                    value={comfyPackId}
                    onChange={setComfyPackId}
                    options={state.comfy_preset_packs.map((p) => ({ value: p.id, label: p.title }))}
                  />
                </div>
              ) : (
                <div className="flex flex-col gap-1.5">
                  <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                    {tr('选用模型', 'Model')}
                  </span>
                  <Select
                    value={modelId}
                    onChange={(nextId) => {
                      setModelId(nextId)
                      const nextSpec = state.all_models.find((m) => m.id === nextId)
                      if (nextSpec && nextSpec.modality === 'llm_vlm') {
                        const mn = Math.max(1, nextSpec.min_ctx_k || 4)
                        const mx = Math.max(mn, nextSpec.max_ctx_k || 256)
                        setContextK(Math.max(mn, Math.min(mx, nextSpec.default_ctx_k || 32)))
                      }
                    }}
                    options={state.all_models
                      .filter((m) => (taskType === 'coding_ready' ? m.modality === 'llm_vlm' : m.modality !== 'comfyui'))
                      .map((m) => ({ value: m.id, label: `${m.name} (${m.approx_size_gb.toFixed(1)}G)` }))}
                  />
                </div>
              )}
            </div>

            {taskType === 'media_gen' && (
              <div className="flex flex-col gap-1.5">
                <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                  {tr('提示词', 'Prompt')}
                </span>
                <textarea
                  rows={3}
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  placeholder={tr('输入提示词...', 'Enter prompt...')}
                  className="w-full rounded-xl border border-[var(--border)] bg-[var(--bg-input)] p-2.5 text-xs outline-none focus:border-[var(--accent)]"
                />
              </div>
            )}

            <div className="border-t border-[var(--border)] pt-2.5">
              <button
                type="button"
                onClick={() => setShowAdvancedTask((v) => !v)}
                className="flex w-fit items-center gap-1 text-[11.5px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <span>{showAdvancedTask ? '▾' : '▸'}</span>
                <span>{tr('高级调度', 'Advanced Scheduling')}</span>
              </button>

              {showAdvancedTask && (
                <div className="mt-3 flex flex-col gap-3">
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    <div className="flex flex-col gap-1.5">
                      <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                        {tr('目标显卡', 'Target GPUs')}
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {state.gpu_choices.map((g) => {
                          const active = targetGpus.includes(g.id)
                          return (
                            <button
                              key={g.id}
                              type="button"
                              onClick={() => toggleGpu(g.id)}
                              className={`h-7 rounded-lg px-2.5 text-[11px] font-semibold transition-colors cursor-pointer ${
                                active
                                  ? 'bg-[var(--accent)] text-white'
                                  : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                              }`}
                            >
                              {g.id}
                            </button>
                          )
                        })}
                      </div>
                    </div>

                    <div className="flex flex-col gap-1.5">
                      <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                        {tr('显存占用', 'VRAM Mode')}
                      </span>
                      <Select
                        value={taskVramPolicy}
                        onChange={(v) => setTaskVramPolicy(v as VramPolicy)}
                        options={[
                          { value: 'exclusive', label: tr('优先独占', 'Exclusive') },
                          { value: 'coexist', label: tr('尽量共存', 'Coexist') },
                          { value: 'idle_reclaim', label: tr('闲置回收', 'Idle Reclaim') },
                        ]}
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3">
                    {taskType === 'coding_ready' && (
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                          {tr('上下文长度', 'Context Length')}
                        </span>
                        <input
                          type="number"
                          min={ctxMinK}
                          max={ctxMaxK}
                          step={1}
                          value={contextK}
                          onChange={(e) => {
                            const val = parseInt(e.target.value, 10)
                            setContextK(Number.isFinite(val) ? val : ctxDefaultK)
                          }}
                          onBlur={() => setContextK((prev) => clampTaskCtxK(prev))}
                          className="font-kpi-num h-8 w-20 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-xs font-semibold text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                        />
                        <span className="font-mono text-xs text-[var(--text-muted)]">K</span>
                      </div>
                    )}
                    <ToggleSwitch
                      checked={autoPoll}
                      label={tr('自动连接显卡', 'Auto-connect GPU')}
                      onChange={setAutoPoll}
                    />
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center justify-end gap-2 border-t border-[var(--border)] bg-[var(--bg-card)] px-5 py-3">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="h-8 rounded-lg border border-[var(--border)] px-3.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              {tr('取消', 'Cancel')}
            </button>
            <button
              type="button"
              disabled={creating}
              onClick={handleCreate}
              className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
            >
              {creating ? tr('创建中…', 'Creating…') : tr('创建任务', 'Create Task')}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  )
}
