import type { AppState } from '../types'
import { createTr } from '../i18n'

export interface UiCapabilities {
  isLoggedIn: boolean
  isPolling: boolean
  isWaking: boolean
  isPollingOrWaking: boolean
  isOnline: boolean
  isBusyModel: boolean
  activeTaskModelId: string
  isSelectedModelBusy: boolean

  canWake: boolean
  canStartPolling: boolean
  canStopPolling: boolean
  canEditGpuPool: boolean
  canManualConnect: boolean
  canReleaseVm: boolean

  canDownloadWeights: boolean
  canLoadVram: boolean
  canUnloadVram: boolean
  canGenerateMedia: boolean
  canControlComfy: boolean
  canUseAgent: boolean
  canProbeGateway: boolean
  canSyncApiKey: boolean

  loadedLlmModel: { id: string; name: string; repo_id: string } | null

  disabledReasonWake: string
  disabledReasonPoll: string
  disabledReasonVram: string
  disabledReasonGenerate: string
  disabledReasonComfy: string
  disabledReasonAgent: string
}

export function computeCapabilities(state: AppState): UiCapabilities {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)

  const isLoggedIn = state.cli_logged_in
  const isPolling = Boolean(state.polling_state?.active)
  const isWaking = state.is_waking_colab
  const isPollingOrWaking = isPolling || isWaking
  const isOnline = state.is_connected
  const isBusyModel = state.is_downloading_weights || state.is_loading_model
  const activeTaskModelId = state.is_downloading_weights
    ? state.downloading_model_id || ''
    : state.is_loading_model
      ? state.loading_model_id || ''
      : ''
  const isSelectedModelBusy = isBusyModel && (!activeTaskModelId || activeTaskModelId === state.selected_model_id)

  const canWake = isLoggedIn && !isPollingOrWaking && !isOnline
  const canStartPolling = isLoggedIn && !isPollingOrWaking && !isOnline
  const canStopPolling = isPolling
  const canEditGpuPool = !isPollingOrWaking && !isOnline
  const canManualConnect = !isPollingOrWaking
  const canReleaseVm = (isOnline || state.active_vm_count > 0) && !state.is_releasing_colab && !isPollingOrWaking

  const canDownloadWeights = isOnline && !isPollingOrWaking && !isBusyModel
  const canLoadVram = isOnline && !isPollingOrWaking && !isBusyModel && state.all_downloaded
  const canUnloadVram = isOnline && !isPollingOrWaking && !isBusyModel && state.is_selected_model_loaded_in_vram

  const canGenerateMedia =
    isOnline && !isPollingOrWaking && !state.is_generating && state.is_selected_model_loaded_in_vram
  const canControlComfy = isOnline && !isPollingOrWaking
  const loadedLlmSpec = state.all_models.find(
    (m) => m.modality === 'llm_vlm' && state.loaded_model_ids.includes(m.id),
  )
  const loadedLlmModel = loadedLlmSpec
    ? { id: loadedLlmSpec.id, name: loadedLlmSpec.name, repo_id: loadedLlmSpec.repo_id }
    : null
  const canUseAgent =
    state.claude_cli_installed && isOnline && !isPollingOrWaking && Boolean(loadedLlmModel) && state.local_gateway_running
  const canProbeGateway = state.local_gateway_running && !state.gateway_probe_busy
  const canSyncApiKey = isOnline

  const disabledReasonWake = !isLoggedIn
    ? tr('请先在左上角菜单绑定 Google 账号', 'Sign in with Google first')
    : isPollingOrWaking
      ? tr('正在连接/轮询调度中，请先停止轮询', 'Polling/waking in progress')
      : isOnline
        ? tr('已有实例在线，无需重复唤醒', 'Runtime already online')
        : ''

  const disabledReasonPoll = !isLoggedIn
    ? tr('请先绑定 Google 账号', 'Sign in with Google first')
    : isOnline
      ? tr('已有实例在线', 'Runtime already online')
      : isPollingOrWaking
        ? tr('轮询或唤醒正在运行中', 'Already running')
        : ''

  const busyModelName = activeTaskModelId
    ? state.all_models.find((m) => m.id === activeTaskModelId)?.name || activeTaskModelId
    : ''
  const busyPct = Math.max(1, Math.min(100, Math.round((state.model_task_progress || 0) * 100)))

  const disabledReasonVram = !isOnline
    ? tr('需先连接云端 GPU 实例', 'Connect a GPU runtime first')
    : isPollingOrWaking
      ? tr('轮询中不可操作 GPU 模型', 'Disabled while polling')
      : isBusyModel
        ? isSelectedModelBusy
          ? state.is_downloading_weights
            ? state.is_verifying_weights
              ? tr(`正在校验当前模型文件 (${busyPct}%)...`, `Verifying selected model (${busyPct}%)...`)
              : tr(`正在下载当前模型 (${busyPct}%)...`, `Downloading selected model (${busyPct}%)...`)
            : tr(`正在加载当前模型到 GPU (${busyPct}%)...`, `Loading selected model to GPU (${busyPct}%)...`)
          : state.is_downloading_weights
            ? state.is_verifying_weights
              ? tr(`正在校验 ${busyModelName} (${busyPct}%)，完成后可操作`, `Verifying ${busyModelName} (${busyPct}%), please wait`)
              : tr(`正在下载 ${busyModelName} (${busyPct}%)，完成后可操作`, `Downloading ${busyModelName} (${busyPct}%), please wait`)
            : tr(`正在加载 ${busyModelName} 到 GPU (${busyPct}%)，完成后可操作`, `Loading ${busyModelName} to GPU (${busyPct}%), please wait`)
        : ''

  const disabledReasonGenerate = !isOnline
    ? tr('需先连接云端 GPU 实例', 'Connect a GPU runtime first')
    : isPollingOrWaking
      ? tr('正在轮询抢卡，暂不可推理', 'Disabled while polling')
      : !state.is_selected_model_loaded_in_vram
        ? tr('需先将当前模型加载到 GPU', 'Load selected model to GPU first')
        : state.is_generating
          ? tr('任务正在执行中', 'Task running')
          : ''

  const disabledReasonComfy = !isOnline
    ? tr('需先连接云端 GPU 实例', 'Connect a GPU runtime first')
    : isPollingOrWaking
      ? tr('轮询中不可操作 ComfyUI', 'Disabled while polling')
      : ''

  const disabledReasonAgent = !state.claude_cli_installed
    ? tr('本机未检测到 Claude Code CLI，请先安装', 'Install Claude Code CLI first')
    : !isOnline
      ? tr('请先连接云端 GPU 实例', 'Connect a GPU runtime first')
      : isPollingOrWaking
        ? tr('正在轮询调度算力中，暂不可发送任务', 'Busy polling GPU runtime')
        : !loadedLlmModel
          ? tr('请先在算力页加载编程或语言模型', 'Load a coding/LLM model first')
          : !state.local_gateway_running
            ? tr('本地网关未运行，请在外部网关设置中开启', 'Local gateway is stopped')
            : ''

  return {
    isLoggedIn,
    isPolling,
    isWaking,
    isPollingOrWaking,
    isOnline,
    isBusyModel,
    activeTaskModelId,
    isSelectedModelBusy,
    canWake,
    canStartPolling,
    canStopPolling,
    canEditGpuPool,
    canManualConnect,
    canReleaseVm,
    canDownloadWeights,
    canLoadVram,
    canUnloadVram,
    canGenerateMedia,
    canControlComfy,
    canUseAgent,
    canProbeGateway,
    canSyncApiKey,
    loadedLlmModel,
    disabledReasonWake,
    disabledReasonPoll,
    disabledReasonVram,
    disabledReasonGenerate,
    disabledReasonComfy,
    disabledReasonAgent,
  }
}
