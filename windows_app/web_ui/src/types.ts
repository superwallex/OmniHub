export type ThemeId = 'sky-light' | 'midnight-dark' | 'vercel-mono' | 'warm-paper'
export type NavPageId =
  | 'research'
  | 'media_studio'
  | 'comfyui'
  | 'agent_workbench'
  | 'task_center'
  | 'cloud_models'
  | 'ai_services'
  | 'settings'
export type SettingsGroupId = 'general' | 'account' | 'storage' | 'keys_tools' | 'compute'
export type SettingsTabId = 'general' | 'account' | 'polling' | 'vram' | 'storage' | 'claude' | 'comfyui' | 'keys_tools' | 'compute'
export type ResearchNotebookEngine = 'google_notebooklm' | 'omnihub_notebook'
export type VramPolicy = 'exclusive' | 'coexist' | 'idle_reclaim'
export type AgentPermissionMode = 'smart' | 'auto' | 'plan'
export type AgentEffortLevel = 'low' | 'medium' | 'high' | 'xhigh' | 'max'

export interface ModelModeSpec {
  id: string
  title: string
  subtitle: string
  icon: string
}

export interface ModelFileSpec {
  name: string
  desc: string
  exists: boolean
  size_gb: number
}

export interface GpuFitEntry {
  gpu: string
  tier: string
  status: 'recommended' | 'compatible' | 'tight' | 'incompatible'
}

export interface ModelGpuFit {
  min_vram_gb: number
  recommended_gpus: string[]
  gpu_advice: string
  gpu_matrix: GpuFitEntry[]
}

export interface QuantOption {
  quant: string
  file_pattern: string
  size_gb: number
  shard_count: number
  est_vram_gb: number
  recommended: boolean
  tier_zh: string
  tier_en: string
  gpu_fit?: ModelGpuFit
}

export interface CuratedHubModel {
  repo_id: string
  name: string
  source_channel: string
  modality: 'video_audio' | 'video' | 'image' | 'audio' | 'llm_vlm'
  category: string
  is_gguf: boolean
  file_pattern: string
  approx_size_gb: number
  param_label: string
  summary: string
  requires_hf_token: boolean
  installed: boolean
  gpu_fit: ModelGpuFit
}

export interface ModelSpec {
  id: string
  name: string
  repo_id: string
  badge: string
  summary: string
  source_channel?: string
  gpu_fit?: ModelGpuFit
  approx_size_gb: number
  modality: 'video_audio' | 'video' | 'image' | 'audio' | 'llm_vlm' | 'comfyui'
  category_tag: string
  default_ctx_k: number
  min_ctx_k: number
  max_ctx_k: number
  supports_vision: boolean
  supports_thinking: boolean
  is_custom: boolean
  default_steps?: number
  modes: ModelModeSpec[]
}

export interface LoadedModelDetail {
  id: string
  name: string
  vram_gb: number
}

export interface ChatTurn {
  id: string
  role: 'user' | 'assistant'
  content: string
  thinking: string
  has_image: boolean
  timestamp: string
}

export type MediaCategory = 'none' | 'character' | 'scene'

export interface MediaCollection {
  id: string
  name: string
  created_ts: number
}

export interface MediaProject {
  id: string
  name: string
  archive_dir?: string
  created_ts: number
  updated_ts: number
}

export interface FlowActiveDownload {
  id: string
  filename: string
  media_type: string
  progress_pct: number
  downloaded_mb: number
  total_mb: number
  speed_mbps: number
  threads: number
  phase?: 'probing' | 'downloading'
  target_dir: string
}

export interface FlowArchivedItem {
  id: string
  filename: string
  path: string
  media_type: string
  size_mb: number
  project_id: string
  ts: number
}

export interface FlowDetectedItem {
  key: string
  url: string
  filename: string
  media_type: string
  total_mb: number
  status: 'baseline' | 'downloading' | 'archived' | 'needs_manual' | 'failed'
  page_url?: string
  error?: string
  ts: number
}

export interface FlowArchiveStatus {
  active_downloads: FlowActiveDownload[]
  recent_archived: FlowArchivedItem[]
  recent_detected: FlowDetectedItem[]
  total_archived_count: number
  active_count: number
}

export interface CustomOpenTool {
  id: string
  name: string
  template_id: string
  command: string
  port: number
  workdir?: string
  drive_dir: string
  repo_url?: string
}

export interface OpenToolRuntimeState {
  id: string
  name: string
  template_id: string
  status: 'stopped' | 'starting' | 'running' | 'error'
  internal_port?: number
  requested_port?: number
  workdir?: string
  message: string
  pid?: number
  started_ts?: number
  logs: string[]
  local_url?: string
}

export interface ResearchTaskItem {
  id: string
  kind: 'deep_research' | 'gemini_search' | 'media_srt' | 'media_storyboard'
  title: string
  prompt: string
  status: 'running' | 'completed' | 'failed' | 'cancelled'
  step_text: string
  interaction_id: string
  report_markdown: string
  output_path: string
  source_media_path: string
  drive_synced: boolean
  drive_file_id: string
  drive_web_link: string
  drive_error: string
  error: string
  created_ts: number
  updated_ts: number
}

export interface LocalMediaItem {
  filename: string
  path: string
  url: string
  is_image: boolean
  is_audio?: boolean
  size_mb: number
  created_ts: number
  elapsed_seconds: number | null
  category: MediaCategory
  is_uploaded: boolean
  collections: string[]
  project_id?: string
}

export interface TrashMediaItem {
  trash_id: string
  filename: string
  path: string
  original_dir: string
  url: string
  is_image: boolean
  is_audio?: boolean
  size_mb: number
  deleted_ts: number
  elapsed_seconds: number | null
}

export interface ComfyPresetPack {
  id: string
  title: string
  badge: string
  scenario: string
  approx_size_gb: number
  installed_models: number
  total_models: number
  ready: boolean
  is_primary_recommended: boolean
  workflows: string[]
}

export interface ComfyOutputItem {
  rel_path: string
  filename: string
  media_type: string
  size_mb: number
}

export interface ResolutionOption {
  id: string
  label: string
  width: number
  height: number
}

export interface PresetTemplate {
  id: string
  title: string
  modality: string
  visual: string
  soundscape: string
  music: string
}

export interface PollingConfig {
  gpu_pool: string[]
  interval_sec: number
  max_attempts_per_wave: number
  max_wave_minutes: number
  cooldown_minutes: number
  max_waves: number
  risk_warnings: string[]
}

export interface PollingState {
  active: boolean
  phase: 'idle' | 'scheduled' | 'probing' | 'waiting_interval' | 'cooldown'
  scheduled_target_ts: number | null
  scheduled_remaining_sec: number
  current_wave: number
  current_attempt: number
  current_gpu: string
  next_action_remaining_sec: number
  last_error: string
  gpu_pool: string[]
}

export interface GmailConfig {
  enabled: boolean
  smtp_host: string
  smtp_port: number
  sender_email: string
  app_password: string
  recipient_email: string
  effective_sender?: string
  effective_recipient: string
}

export interface TaskCenterItem {
  id: string
  name: string
  task_type: 'media_gen' | 'coding_ready' | 'comfy_workflow'
  trigger_mode: 'on_server_ready' | 'scheduled'
  scheduled_ts: number | null
  target_gpus: string[]
  auto_poll_if_offline: boolean
  vram_policy: VramPolicy
  model_id: string
  context_k: number
  prompt: string
  soundscape: string
  music: string
  comfy_pack_id: string
  status: 'pending' | 'waiting_server' | 'running' | 'completed' | 'failed' | 'cancelled'
  step_text: string
  progress: number
  matched_gpu: string
  created_ts: number
  started_ts: number | null
  finished_ts: number | null
  result_summary: string
  output_media_path: string
  error_message: string
}

export type AppLockUnlockMethod = 'passcode' | 'windows_hello'

export interface AppLockState {
  enabled: boolean
  has_passcode: boolean
  locked: boolean
  unlock_method: AppLockUnlockMethod
  auto_lock_minutes: number
  windows_hello_available: boolean
  windows_hello_status: string
  dpapi_supported: boolean
}

export interface GeminiTtsModel {
  id: string
  label_zh: string
  label_en: string
  supports_speech_metadata?: boolean
  input_usd_per_1m?: number
  audio_output_usd_per_1m?: number
  free_tier_rpd?: number | null
}

export interface GeminiTtsUsage {
  day_pt: string
  day_requests: number
  day_cost_usd: number
  month_pt: string
  month_requests: number
  month_cost_usd: number
  last_cost_usd: number
  last_prompt_tokens: number
  last_output_tokens: number
  last_model_id: string
  rate_limit_reset_ts: number
  rate_limit_daily_cap: number
  rate_limit_model_id: string
}

export interface GeminiTtsVoice {
  id: string
  label_zh: string
  label_en: string
  gender?: 'female' | 'male' | 'ungendered'
  trait_zh?: string
  trait_en?: string
  pitch_zh?: string
  pitch_en?: string
}

export interface GeminiCustomVoice {
  id: string
  name: string
  base_voice: string
  style_instruct: string
  cloud_voice_id?: string
}

export interface CloneVoicePreset {
  id: string
  name: string
  ref_audio_path: string
  ref_filename: string
  ref_text: string
  exaggeration: number
  pace_cfg: number
  notes: string
  audio_url?: string
  created_at?: string
}

export type AppLanguage = 'en' | 'de' | 'fr' | 'es' | 'ja' | 'ko' | 'zh'

export interface AppState {
  language: AppLanguage
  supported_languages?: Array<{ code: AppLanguage; label: string }>
  theme_id: ThemeId
  dark_mode: boolean
  app_lock?: AppLockState
  active_nav_page: NavPageId
  model_category_filter: string
  has_seen_onboarding: boolean

  // Account & Connection
  cli_logged_in: boolean
  account_email: string
  display_account_label: string
  show_oauth_code_input: boolean
  is_waking_colab: boolean
  is_releasing_colab: boolean
  is_connected: boolean
  colab_server_url: string
  masked_server_url: string
  mask_server_url: boolean
  admin_password: string
  wake_gpu_choice: string
  gpu_choices: Array<{ id: string; label: string }>

  // Telemetry & CU
  gpu_name: string
  vram_used_gb: number
  vram_total_gb: number
  vram_free_gb: number
  ram_used_gb: number
  ram_total_gb: number
  ram_free_gb: number
  disk_used_gb: number
  disk_total_gb: number
  disk_free_gb: number
  shm_total_gb: number
  shm_free_gb: number
  drive_total_gb: number
  drive_free_gb: number
  drive_persisted: boolean
  drive_backup_models: boolean
  drive_backup_pending_count?: number
  drive_backup_completed_count?: number
  drive_backup_total_count?: number
  drive_backup_current_file?: string
  drive_backup_paused_reason?: string
  drive_config_ready: boolean
  drive_config_mode: string
  drive_client_id_masked: string
  drive_auth_busy: boolean
  drive_auth_message: string
  drive_auth_error: string
  vram_history_pct: number[]
  ram_history_pct: number[]
  disk_history_pct: number[]
  combined_chart_mode: boolean

  display_remaining_cu: number
  official_cu_balance: number | null
  official_burn_rate: number | null
  display_burn_rate: number
  uptime_seconds: number
  active_vm_count: number
  active_sessions: ColabActiveSession[]
  keepalive_proxy_ws_connected?: boolean
  idle_timeout_minutes: number
  idle_remaining_seconds: number
  idle_choices: Array<{ minutes: number; label: string }>

  // Models & VRAM
  all_models: ModelSpec[]
  curated_hub_models?: CuratedHubModel[]
  selected_model_id: string
  task_mode_id: string
  model_files: ModelFileSpec[]
  downloaded_count: number
  total_count: number
  all_downloaded: boolean
  total_size_gb: number
  is_downloading_weights: boolean
  is_verifying_weights: boolean
  is_loading_model: boolean
  downloading_model_id: string
  loading_model_id: string
  model_task_progress: number
  loaded_model_ids: string[]
  loaded_models_detail: LoadedModelDetail[]
  is_selected_model_loaded_in_vram: boolean
  loaded_context_length: number
  context_length_k: number
  hf_token: string

  // Local Gateway & Claude
  local_gateway_enabled: boolean
  local_gateway_port: number
  local_gateway_url: string
  local_gateway_running: boolean
  local_gateway_error: string
  local_gateway_forwarded: number
  sse_keepalive_enabled: boolean
  sse_keepalive_interval_sec: number
  gateway_probe_busy: boolean
  gateway_probe_ok: boolean | null
  gateway_probe_message: string
  api_access_key: string
  claude_project_dir: string
  claude_cli_installed: boolean
  claude_cli_version: string
  claude_desktop_installed: boolean
  claude_settings_has_backup: boolean
  current_claude_model_repo: string
  claude_env_vars: Record<string, string>

  // Media Studio & Chat
  visual_prompt: string
  soundscape_prompt: string
  music_prompt: string
  audio_duration?: number
  audio_lyrics?: string
  audio_voice?: string
  audio_gemini_model?: string
  gemini_tts_models?: GeminiTtsModel[]
  gemini_tts_usage?: GeminiTtsUsage
  audio_gemini_voice?: string
  active_gemini_custom_voice_id?: string
  gemini_custom_voices?: GeminiCustomVoice[]
  audio_language?: string
  audio_instruct?: string
  audio_ref_text?: string
  audio_cfg_scale?: number
  audio_exaggeration?: number
  audio_pace_cfg?: number
  clone_voice_presets?: CloneVoicePreset[]
  active_clone_voice_id?: string
  gemini_tts_voices?: GeminiTtsVoice[]
  video_resolutions: ResolutionOption[]
  image_resolutions: ResolutionOption[]
  selected_video_res_id: string
  selected_image_res_id: string
  num_frames: number
  inference_steps: number
  seed: number
  randomize_seed: boolean
  batch_count: number
  denoising_strength: number
  enable_thinking: boolean
  max_new_tokens: number
  temperature: number
  top_p: number
  reasoning_effort: string
  is_generating: boolean
  progress_value: number
  current_job_elapsed: number
  chat_history: ChatTurn[]
  preset_templates: PresetTemplate[]

  // Local Media Library
  local_media_dir: string
  default_local_media_dir?: string
  local_media_items: LocalMediaItem[]
  media_collections: MediaCollection[]
  media_projects?: MediaProject[]
  active_media_project_id?: string
  trash_media_items: TrashMediaItem[]
  current_media_path: string | null
  current_media_url: string | null
  current_media_is_image: boolean
  current_media_is_audio?: boolean
  current_media_elapsed: number | null

  // Google AI Studio & Extensible Open Tools
  ai_studio_key_configured?: boolean
  ai_studio_api_key_masked?: string
  ai_studio_test_busy?: boolean
  ai_studio_test_ok?: boolean | null
  ai_studio_test_message?: string
  local_research_dir?: string
  default_local_research_dir?: string
  research_notebook_engine?: ResearchNotebookEngine
  embedded_notebooklm_supported?: boolean
  agent_workbench_mode?: 'claude_code' | 'google_aistudio'
  embedded_aistudio_supported?: boolean
  embedded_flow_supported?: boolean
  flow_auto_capture_video?: boolean
  flow_intercept_downloads?: boolean
  flow_download_threads?: number
  flow_archive_dir?: string
  effective_flow_archive_dir?: string
  flow_archive_status?: FlowArchiveStatus
  research_tasks?: ResearchTaskItem[]
  notebooks?: NotebookWorkspaceState
  custom_open_tools?: CustomOpenTool[]
  open_tools_runtime?: Record<string, OpenToolRuntimeState>

  // ComfyUI
  comfy_running: boolean
  comfy_starting: boolean
  comfy_syncing_drive: boolean
  comfy_downloading_weight: boolean
  comfy_installing_pack_id: string
  comfy_progress: number
  comfy_status_message: string
  comfy_public_url: string
  masked_comfy_public_url?: string
  comfy_local_url?: string
  comfy_proxy_port?: number
  comfy_proxy_legacy_fallback?: boolean
  comfy_queue_running: number
  comfy_queue_pending: number
  comfy_custom_nodes_count: number
  comfy_models_count: number
  comfy_workflows_count: number
  comfy_unload_others_on_start: boolean
  comfy_preset_packs: ComfyPresetPack[]
  comfy_recent_outputs: ComfyOutputItem[]
  comfy_weight_subfolders: string[]

  // Polling, Gmail & Task Center
  polling_config: PollingConfig
  polling_state: PollingState
  gmail_config: GmailConfig
  desktop_notify_enabled: boolean
  manual_auth_required: boolean
  last_connection_event: { ts?: number; gpu?: string; url?: string; via_polling?: boolean }
  orphan_guard?: {
    active: boolean
    remaining_sec: number
    gpu: string
    reason: string
    event_ts: number
    burn_rate: number
  }
  vram_policy: VramPolicy
  idle_reclaim_minutes: number
  tasks: TaskCenterItem[]
  agent_workbench: AgentWorkbenchState

  // Status & Logs
  model_action_error?: string
  status_message: string
  close_prompt?: {
    open: boolean
    blocked: boolean
    gpu_items: string[]
    task_items: string[]
  }
  live_console_lines: string[]
}

export interface ColabActiveSession {
  name: string
  endpoint: string
  accelerator: string
  variant: string
  shape: string
}

export interface AgentProject {
  id: string
  name: string
  path: string
  created_ts: number
}

export interface AgentToolCall {
  id: string
  name: string
  input_summary: string
  input_data: Record<string, unknown>
  output: string
  status: 'running' | 'done' | 'error' | 'denied'
}

export interface AgentMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  thinking: string
  tool_calls: AgentToolCall[]
  created_ts: number
  is_error?: boolean
}

export interface AgentPendingApproval {
  request_id: string
  tool_name: string
  tool_input: Record<string, unknown>
  summary: string
  created_ts: number
}

export interface AgentSession {
  id: string
  project_id: string
  title: string
  engine_type: string
  permission_mode: AgentPermissionMode
  model_id: string
  effort: AgentEffortLevel
  archived: boolean
  claude_session_id: string
  status: 'idle' | 'running' | 'waiting_approval' | 'error'
  status_detail: string
  created_ts: number
  updated_ts: number
  messages: AgentMessage[]
  pending_approval: AgentPendingApproval | null
  pending_approval_count?: number
  session_allowed_tools: string[]
}

export interface AgentWorkbenchState {
  projects: AgentProject[]
  sessions: AgentSession[]
  active_session_id: string
  running_count: number
  waiting_approval_count: number
}

export type StudioOutputType =
  | 'audio_overview'
  | 'video_overview'
  | 'slides'
  | 'mind_map'
  | 'report'
  | 'flashcards'
  | 'quiz'
  | 'infographic'

export interface NotebookSource {
  id: string
  kind: 'file' | 'url' | 'text' | 'web_search' | 'note' | 'media'
  title: string
  content: string
  preview?: string
  url: string
  file_path: string
  selected: boolean
  status: 'loading' | 'ready' | 'failed'
  error: string
  created_ts: number
}

export interface NotebookChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: string[]
  created_ts: number
  is_error?: boolean
}

export interface NotebookStudioOutput {
  id: string
  type: StudioOutputType
  title: string
  status: 'running' | 'completed' | 'failed'
  step_text: string
  markdown: string
  structured: any
  output_path: string
  audio_path: string
  audio_url?: string
  audio_note?: string
  drive_synced: boolean
  drive_web_link: string
  drive_error: string
  error: string
  created_ts: number
}

export interface NotebookItem {
  id: string
  title: string
  created_ts: number
  updated_ts: number
  chat_busy: boolean
  sources: NotebookSource[]
  chat_messages: NotebookChatMessage[]
  studio_outputs: NotebookStudioOutput[]
}

export interface NotebookWorkspaceState {
  active_notebook_id: string
  notebooks: NotebookItem[]
}
