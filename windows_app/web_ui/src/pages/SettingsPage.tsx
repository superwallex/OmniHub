import { createTr } from '../i18n'
import { LanguageSelector } from '../components/LanguageSelector'
import React, { useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Bell,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Cpu,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  FolderOpen,
  FolderSync,
  HardDrive,
  HelpCircle,
  KeyRound,
  Languages,
  LogIn,
  LogOut,
  Mail,
  Fingerprint,
  Lock,
  RefreshCw,
  RotateCcw,
  Send,
  Shield,
  ShieldCheck,
  Sliders,
  Terminal,
  Trash2,
  UserCheck,
  Wrench,
} from 'lucide-react'
import { copyToClipboard, invokeAction, pickLocalDirectory } from '../api'
import { useAppDialog } from '../components/AppDialogProvider'
import type { AppLockUnlockMethod, AppState, ResearchNotebookEngine, SettingsGroupId, ThemeId, VramPolicy } from '../types'
import { computeCapabilities } from '../utils/capability'
import { Badge, SectionGroup, SegmentedControl, Select, SettingRow, Stepper, ToggleSwitch } from '../components/UiPrimitives'

const THEME_CARDS: Array<{ id: ThemeId; zh: string; en: string; surface: string; rail: string; accent: string }> = [
  { id: 'sky-light', zh: '浅色轻玻璃', en: 'Light Glass', surface: '#f7f7f7', rail: '#ebebeb', accent: '#007aff' },
  { id: 'midnight-dark', zh: '深邃暗夜', en: 'Midnight Dark', surface: '#171920', rail: '#121318', accent: '#6e7bf2' },
]

interface Props {
  state: AppState
  activeGroup: SettingsGroupId
  onSelectGroup: (group: SettingsGroupId) => void
  onOpenGuide: () => void
}

export const SettingsPage: React.FC<Props> = ({ state, activeGroup, onSelectGroup, onOpenGuide }) => {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const caps = computeCapabilities(state)
  const { showAlert, showConfirm } = useAppDialog()

  // Account & Gmail drafts
  const [oauthCode, setOauthCode] = useState('')
  const [gmailPass, setGmailPass] = useState(state.gmail_config.app_password)
  const [sendingTest, setSendingTest] = useState(false)

  // App lock & local security drafts
  const appLock = state.app_lock
  const [lockSetupPending, setLockSetupPending] = useState(false)
  const [lockPanelMode, setLockPanelMode] = useState<'change' | 'disable' | 'forgot' | null>(null)
  const [curPinDraft, setCurPinDraft] = useState('')
  const [newPinDraft, setNewPinDraft] = useState('')
  const [confirmPinDraft, setConfirmPinDraft] = useState('')
  const [lockBusy, setLockBusy] = useState(false)
  const lockSwitchOn = Boolean(appLock?.enabled || lockSetupPending)

  // Storage & Directories drafts
  const [mediaDirDraft, setMediaDirDraft] = useState<string | null>(null)
  const [researchDirDraft, setResearchDirDraft] = useState<string | null>(null)
  const [flowDirDraft, setFlowDirDraft] = useState<string | null>(null)
  const [driveAdvancedOpen, setDriveAdvancedOpen] = useState(false)
  const [driveAuthTab, setDriveAuthTab] = useState<'oauth' | 'rclone'>('oauth')
  const [driveClientId, setDriveClientId] = useState('')
  const [driveClientSecret, setDriveClientSecret] = useState('')
  const [driveOAuthJson, setDriveOAuthJson] = useState('')
  const [driveRcloneRaw, setDriveRcloneRaw] = useState('')

  // Keys & External Tools drafts
  const [aiStudioDraft, setAiStudioDraft] = useState('')
  const [hfDraft, setHfDraft] = useState<string | null>(null)
  const [portDraft, setPortDraft] = useState<number | null>(null)
  const [keyDraft, setKeyDraft] = useState<string | null>(null)
  const [showApiKey, setShowApiKey] = useState(false)
  const [claudeDirDraft, setClaudeDirDraft] = useState<string | null>(null)
  const [gatewayAdvOpen, setGatewayAdvOpen] = useState(false)
  const [snippetTab, setSnippetTab] = useState<'ps' | 'bash' | 'py'>('ps')

  // ComfyUI Engine drafts
  const [comfySubfolder, setComfySubfolder] = useState(state.comfy_weight_subfolders[0] || 'diffusion_models')
  const [comfySrcUrl, setComfySrcUrl] = useState('')
  const [comfyFname, setComfyFname] = useState('')
  const [showPollingAdv, setShowPollingAdv] = useState(false)
  const [showComfyDlAdv, setShowComfyDlAdv] = useState(false)

  useEffect(() => {
    setGmailPass(state.gmail_config.app_password)
  }, [state.gmail_config.app_password])

  const navGroups: Array<{ id: SettingsGroupId; label: string; icon: React.ReactNode }> = [
    { id: 'general', label: tr('通用', 'General'), icon: <Sliders className="h-4 w-4" /> },
    { id: 'account', label: tr('账号与安全', 'Account & Security'), icon: <UserCheck className="h-4 w-4" /> },
    { id: 'storage', label: tr('存储', 'Storage'), icon: <HardDrive className="h-4 w-4" /> },
    { id: 'keys_tools', label: tr('密钥与接口', 'Keys & API'), icon: <KeyRound className="h-4 w-4" /> },
    { id: 'compute', label: tr('算力与引擎', 'Compute & Engine'), icon: <Cpu className="h-4 w-4" /> },
  ]

  const pc = state.polling_config
  const gwBase = state.local_gateway_url
  const modelName = caps.loadedLlmModel?.repo_id || state.current_claude_model_repo || ''
  const portValue = portDraft !== null ? portDraft : state.local_gateway_port
  const keyValue = keyDraft !== null ? keyDraft : state.api_access_key
  const effectiveShowApiKey = showApiKey && !state.mask_server_url
  const maskedApiKey = state.api_access_key.startsWith('sk-colab-') ? 'sk-colab-••••••••••••' : '••••••••••••'

  const snippets = {
    ps: `$env:ANTHROPIC_BASE_URL="${gwBase}"\n$env:ANTHROPIC_AUTH_TOKEN="${state.api_access_key}"\n$env:ANTHROPIC_MODEL="${modelName}"\nRemove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue\nclaude`,
    bash: `export ANTHROPIC_BASE_URL="${gwBase}"\nexport ANTHROPIC_AUTH_TOKEN="${state.api_access_key}"\nexport ANTHROPIC_MODEL="${modelName}"\nunset ANTHROPIC_API_KEY\nclaude`,
    py: `from anthropic import Anthropic\n\nclient = Anthropic(\n    base_url="${gwBase}",\n    api_key="${state.api_access_key}",\n)\nmsg = client.messages.create(\n    model="${modelName}",\n    max_tokens=1024,\n    messages=[{"role": "user", "content": "Hello"}],\n)`,
  }
  const displaySnippets = effectiveShowApiKey
    ? snippets
    : {
        ps: snippets.ps.replace(state.api_access_key, maskedApiKey),
        bash: snippets.bash.replace(state.api_access_key, maskedApiKey),
        py: snippets.py.replace(state.api_access_key, maskedApiKey),
      }

  const formatStorageGb = (gb: number) =>
    gb >= 1024 ? `${(gb / 1024).toFixed(gb >= 10240 ? 1 : 2)} TB` : `${gb.toFixed(1)} GB`

  const handleOAuthJsonInput = (txt: string) => {
    setDriveOAuthJson(txt)
    try {
      const parsed = JSON.parse(txt)
      const block = parsed.installed || parsed.web || parsed
      if (block && typeof block === 'object') {
        if (block.client_id) setDriveClientId(String(block.client_id))
        if (block.client_secret) setDriveClientSecret(String(block.client_secret))
      }
    } catch {
      // ignore partial JSON while typing
    }
  }

  const commitMediaDir = async (rawPath: string) => {
    const trimmed = rawPath.trim()
    setMediaDirDraft(null)
    if (trimmed && trimmed === state.local_media_dir) return
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('set_local_media_dir', {
        path: trimmed,
      })
      if (res && res.ok === false) {
        void showAlert({ tone: 'error', title: tr('目录无效', 'Invalid Folder'), message: res.message || tr('目录设置失败', 'Failed to update folder') })
      }
    } catch (err) {
      void showAlert({
        tone: 'error',
        title: tr('目录无效', 'Invalid Folder'),
        message: err instanceof Error ? err.message : tr('目录设置失败', 'Failed to update folder'),
      })
    }
  }

  const commitFlowDir = async (rawPath: string) => {
    const trimmed = rawPath.trim()
    setFlowDirDraft(null)
    if (trimmed && trimmed === (state.flow_archive_dir || '')) return
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('set_flow_settings', {
        archive_dir: trimmed,
      })
      if (res && res.ok === false) {
        void showAlert({ tone: 'error', title: tr('目录无效', 'Invalid Folder'), message: res.message || tr('目录设置失败', 'Failed to update folder') })
      }
    } catch (err) {
      void showAlert({
        tone: 'error',
        title: tr('目录无效', 'Invalid Folder'),
        message: err instanceof Error ? err.message : tr('目录设置失败', 'Failed to update folder'),
      })
    }
  }

  const commitResearchDir = async (rawPath: string) => {
    const trimmed = rawPath.trim()
    setResearchDirDraft(null)
    if (trimmed && trimmed === (state.local_research_dir || '')) return
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('set_local_research_dir', {
        path: trimmed,
      })
      if (res && res.ok === false) {
        void showAlert({ tone: 'error', title: tr('目录无效', 'Invalid Folder'), message: res.message || tr('目录设置失败', 'Failed to update folder') })
      }
    } catch (err) {
      void showAlert({
        tone: 'error',
        title: tr('目录无效', 'Invalid Folder'),
        message: err instanceof Error ? err.message : tr('目录设置失败', 'Failed to update folder'),
      })
    }
  }

  const handleSaveAiStudioKey = async () => {
    const trimmed = aiStudioDraft.trim()
    await invokeAction('set_ai_studio_api_key', { api_key: trimmed })
    setAiStudioDraft('')
    void showAlert({ tone: 'success', title: 'Google AI Studio', message: tr('API Key 已保存。', 'API Key saved.') })
  }

  const saveGmailPassword = async (val: string) => {
    await invokeAction('update_gmail_config', {
      sender_email: '',
      recipient_email: '',
      smtp_port: 465,
      app_password: val,
    })
  }

  const currentTitle = navGroups.find((g) => g.id === activeGroup)?.label || tr('设置', 'Settings')

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* 52px Glass Topbar */}
      <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between px-6">
        <div className="flex items-center gap-3">
          <h1 className="text-[15px] font-semibold tracking-tight text-[var(--text-primary)]">
            {tr('设置', 'Settings')}
          </h1>
          <span className="text-xs text-[var(--text-muted)]">·</span>
          <span className="text-xs font-medium text-[var(--text-secondary)]">{currentTitle}</span>
        </div>

        <div className="flex items-center gap-3 text-xs text-[var(--text-secondary)]">
          {state.cli_logged_in && (
            <span className="font-kpi-num font-mono text-[11.5px] text-[var(--text-muted)]">
              {state.display_account_label} · {state.display_remaining_cu.toFixed(1)} CU
            </span>
          )}
        </div>
      </header>

      {/* Body: Left Group Rail + Generous Right Scroll Canvas */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <aside className="w-[216px] shrink-0 overflow-y-auto border-r border-[var(--border)] bg-[var(--bg-subrail)]/55 p-3">
          <nav className="flex flex-col gap-1">
            {navGroups.map((g) => {
              const active = activeGroup === g.id
              return (
                <button
                  key={g.id}
                  type="button"
                  onClick={() => onSelectGroup(g.id)}
                  className={`flex h-9 items-center gap-2.5 rounded-[10px] px-3 text-left text-[12.5px] transition-all cursor-pointer ${
                    active
                      ? 'bg-[var(--bg-card)] font-semibold text-[var(--accent)] shadow-[var(--shadow-nav-active)]'
                      : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {g.icon}
                  <span className="truncate">{g.label}</span>
                </button>
              )
            })}
          </nav>
        </aside>

        <div className="min-h-0 flex-1 overflow-y-auto px-8 py-6">
          <div className="mx-auto flex max-w-[740px] flex-col gap-6 pb-8">
            {/* 1. GENERAL & APPEARANCE */}
            {activeGroup === 'general' && (
              <>
                <SectionGroup title={tr('外观', 'Appearance')}>
                  <div className="grid grid-cols-2 gap-3 p-4">
                    {THEME_CARDS.map((t) => {
                      const active = state.theme_id === t.id
                      return (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => invokeAction('set_theme', { theme_id: t.id })}
                          className={`flex flex-col gap-2.5 rounded-xl p-3 text-left transition-all cursor-pointer ${
                            active
                              ? 'bg-[var(--accent-soft)] ring-2 ring-[var(--accent)]'
                              : 'bg-[var(--bg-subtle)]/70 hover:bg-[var(--bg-hover)]'
                          }`}
                        >
                          <div
                            className="flex h-12 w-full overflow-hidden rounded-lg border border-black/10"
                            style={{ backgroundColor: t.surface }}
                          >
                            <div className="w-8 shrink-0" style={{ backgroundColor: t.rail }} />
                            <div className="flex flex-1 items-end justify-end p-1.5">
                              <span className="h-2.5 w-6 rounded-full" style={{ backgroundColor: t.accent }} />
                            </div>
                          </div>
                          <div className="flex items-center justify-between text-xs font-semibold">
                            <span className={active ? 'text-[var(--accent)]' : 'text-[var(--text-primary)]'}>
                              {tr(t.zh, t.en)}
                            </span>
                            {active && <CheckCircle2 className="h-3.5 w-3.5 text-[var(--accent)]" />}
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </SectionGroup>

                <SectionGroup title={tr('偏好', 'Preferences')}>
                  <SettingRow icon={<BookOpen className="h-4 w-4" />} title={tr('笔记引擎', 'Notebook Engine')}>
                    <SegmentedControl<ResearchNotebookEngine>
                      value={state.research_notebook_engine || 'google_notebooklm'}
                      onChange={(next) => invokeAction('set_research_notebook_engine', { engine: next })}
                      options={[
                        { id: 'google_notebooklm', label: 'Google NotebookLM' },
                        { id: 'omnihub_notebook', label: tr('OmniHub 笔记本', 'OmniHub Notebook') },
                      ]}
                    />
                  </SettingRow>

                  <SettingRow icon={<Languages className="h-4 w-4" />} title={tr('语言', 'Language')}>
                    <LanguageSelector language={state.language} />
                  </SettingRow>

                  <SettingRow icon={<Shield className="h-4 w-4" />} title={tr('信息遮罩', 'Privacy Masking')}>
                    <ToggleSwitch
                      checked={state.mask_server_url}
                      onChange={() => invokeAction('toggle_mask_url')}
                    />
                  </SettingRow>

                  <SettingRow icon={<HelpCircle className="h-4 w-4" />} title={tr('快速入门', 'Quick Start')}>
                    <button
                      type="button"
                      onClick={onOpenGuide}
                      className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs font-medium text-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer"
                    >
                      {tr('查看', 'View')}
                    </button>
                  </SettingRow>
                </SectionGroup>
              </>
            )}

            {/* 2. ACCOUNT & SECURITY */}
            {activeGroup === 'account' && (
              <>
                <SectionGroup title={tr('Google 账号', 'Google Account')}>
                  <SettingRow
                    icon={<UserCheck className="h-4 w-4" />}
                    title={state.cli_logged_in ? state.display_account_label : tr('未登录', 'Not Signed In')}
                    description={
                      state.cli_logged_in
                        ? tr(`可用算力 ${state.display_remaining_cu.toFixed(1)} CU`, `${state.display_remaining_cu.toFixed(1)} CU available`)
                        : undefined
                    }
                  >
                    {!state.cli_logged_in ? (
                      <button
                        type="button"
                        onClick={() => invokeAction('start_oauth')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                      >
                        <LogIn className="h-3.5 w-3.5" />
                        {tr('登录', 'Sign In')}
                      </button>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => invokeAction('refresh_account')}
                          className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                        >
                          {tr('刷新', 'Refresh')}
                        </button>
                        <button
                          type="button"
                          onClick={() => invokeAction('switch_account')}
                          className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                        >
                          {tr('切换', 'Switch')}
                        </button>
                        <button
                          type="button"
                          onClick={() => invokeAction('logout_account')}
                          className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--danger-soft)] px-2.5 text-xs font-semibold text-[var(--danger)] cursor-pointer"
                        >
                          <LogOut className="h-3.5 w-3.5" />
                          {tr('退出登录', 'Sign Out')}
                        </button>
                      </div>
                    )}
                  </SettingRow>

                  {state.show_oauth_code_input && (
                    <div className="flex items-center gap-2 border-t border-[var(--border)] bg-[var(--accent-soft)]/50 px-4 py-3">
                      <input
                        type="text"
                        value={oauthCode}
                        onChange={(e) => setOauthCode(e.target.value)}
                        placeholder={tr('粘贴授权码...', 'Paste authorization code...')}
                        className="h-8 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs outline-none focus:border-[var(--accent)]"
                      />
                      <button
                        type="button"
                        onClick={() => {
                          invokeAction('submit_oauth_code', { code: oauthCode })
                          setOauthCode('')
                        }}
                        className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white cursor-pointer"
                      >
                        {tr('提交', 'Submit')}
                      </button>
                    </div>
                  )}
                </SectionGroup>

                <SectionGroup title={tr('安全锁', 'App Lock')}>
                  <SettingRow icon={<Lock className="h-4 w-4" />} title={tr('锁屏保护', 'Screen Lock')}>
                    <ToggleSwitch
                      checked={lockSwitchOn}
                      disabled={lockBusy}
                      onChange={async (next) => {
                        setCurPinDraft('')
                        setNewPinDraft('')
                        setConfirmPinDraft('')
                        if (next) {
                          if (
                            appLock?.has_passcode ||
                            (appLock?.unlock_method === 'windows_hello' && appLock?.windows_hello_available)
                          ) {
                            setLockBusy(true)
                            try {
                              const res = await invokeAction<{ ok?: boolean; message?: string }>('configure_app_lock', {
                                enabled: true,
                              })
                              if (res?.ok === false) {
                                setLockSetupPending(true)
                                void showAlert({ tone: 'error', title: tr('开启失败', 'Enable Failed'), message: res.message || tr('开启失败', 'Failed') })
                              } else {
                                setLockSetupPending(false)
                                setLockPanelMode(null)
                              }
                            } finally {
                              setLockBusy(false)
                            }
                          } else {
                            setLockPanelMode(null)
                            setLockSetupPending(true)
                          }
                        } else {
                          if (!appLock?.enabled) {
                            setLockSetupPending(false)
                            setLockPanelMode(null)
                            return
                          }
                          if (
                            appLock?.windows_hello_available &&
                            (appLock?.unlock_method === 'windows_hello' || !appLock?.has_passcode)
                          ) {
                            setLockBusy(true)
                            try {
                              const res = await invokeAction<{ ok?: boolean; message?: string }>('reset_passcode_via_hello', {
                                disable_lock: true,
                              })
                              const ok = res?.ok !== false
                              if (ok) {
                                setLockSetupPending(false)
                                setLockPanelMode(null)
                              } else {
                                void showAlert({
                                  tone: 'error',
                                  title: tr('验证未通过', 'Verification Failed'),
                                  message: res?.message || tr('Windows Hello 验证未通过。', 'Verification failed.'),
                                })
                              }
                            } finally {
                              setLockBusy(false)
                            }
                          } else {
                            setLockPanelMode(lockPanelMode === 'disable' ? null : 'disable')
                          }
                        }
                      }}
                    />
                  </SettingRow>

                  {lockPanelMode === 'disable' && appLock?.enabled && (
                    <div className="border-t border-[var(--border)] bg-[var(--bg-subtle)] px-4 py-3 space-y-2.5">
                      <div className="text-xs font-medium text-[var(--text-primary)]">
                        {tr('验证密码以关闭锁屏保护', 'Verify passcode to disable')}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="password"
                          value={curPinDraft}
                          onChange={(e) => setCurPinDraft(e.target.value)}
                          placeholder={tr('当前密码', 'Current passcode')}
                          className="h-8 w-44 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                        />
                        <button
                          type="button"
                          disabled={lockBusy || !curPinDraft.trim()}
                          onClick={async () => {
                            setLockBusy(true)
                            try {
                              const res = await invokeAction<{ ok?: boolean; message?: string }>('configure_app_lock', {
                                enabled: false,
                                current_passcode: curPinDraft,
                              })
                              const ok = res?.ok !== false
                              if (ok) {
                                setLockPanelMode(null)
                                setLockSetupPending(false)
                                setCurPinDraft('')
                              } else {
                                void showAlert({
                                  tone: 'error',
                                  title: tr('验证未通过', 'Verification Failed'),
                                  message: res?.message || tr('密码校验失败', 'Incorrect passcode'),
                                })
                              }
                            } finally {
                              setLockBusy(false)
                            }
                          }}
                          className="h-8 rounded-lg bg-rose-600 px-3.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
                        >
                          {tr('验证并关闭', 'Verify & Disable')}
                        </button>
                        {appLock?.windows_hello_available && (
                          <button
                            type="button"
                            disabled={lockBusy}
                            onClick={async () => {
                              setLockBusy(true)
                              try {
                                const res = await invokeAction<{ ok?: boolean; message?: string }>('reset_passcode_via_hello', {
                                  disable_lock: true,
                                })
                                const ok = res?.ok !== false
                                if (ok) {
                                  setLockPanelMode(null)
                                  setLockSetupPending(false)
                                } else {
                                  void showAlert({
                                    tone: 'error',
                                    title: tr('验证未通过', 'Verification Failed'),
                                    message: res?.message || tr('Windows Hello 验证未通过。', 'Verification failed.'),
                                  })
                                }
                              } finally {
                                setLockBusy(false)
                              }
                            }}
                            className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] cursor-pointer hover:border-[var(--accent)]"
                          >
                            <Fingerprint className="h-3.5 w-3.5 text-[var(--accent)]" />
                            {tr('Windows Hello', 'Windows Hello')}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => setLockPanelMode('forgot')}
                          className="h-8 px-2 text-xs text-[var(--accent)] underline cursor-pointer"
                        >
                          {tr('忘记密码', 'Forgot')}
                        </button>
                        <button
                          type="button"
                          onClick={() => setLockPanelMode(null)}
                          className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] cursor-pointer"
                        >
                          {tr('取消', 'Cancel')}
                        </button>
                      </div>
                    </div>
                  )}

                  {lockSwitchOn && (
                    <>
                      <SettingRow icon={<Fingerprint className="h-4 w-4" />} title={tr('解锁方式', 'Unlock Method')}>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            title={tr('刷新 Windows Hello 状态', 'Refresh Windows Hello')}
                            onClick={async () => {
                              const res = await invokeAction<{ ok?: boolean; message?: string }>('refresh_windows_hello')
                              void showAlert({
                                tone: res?.ok ? 'success' : 'warning',
                                title: 'Windows Hello',
                                message: res?.message || tr('检测完成', 'Checked'),
                              })
                            }}
                            className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                          </button>
                          <SegmentedControl<AppLockUnlockMethod>
                            value={appLock?.unlock_method || 'passcode'}
                            onChange={async (v) => {
                              setLockPanelMode(null)
                              setLockBusy(true)
                              try {
                                if (v === 'windows_hello') {
                                  if (!appLock?.windows_hello_available) {
                                    void showAlert({
                                      tone: 'warning',
                                      title: 'Windows Hello',
                                      message: appLock?.windows_hello_status || tr('本机暂未配置 Windows Hello。', 'Windows Hello is not configured on this PC.'),
                                    })
                                    return
                                  }
                                  const res = await invokeAction<{ ok?: boolean; message?: string }>('configure_app_lock', {
                                    unlock_method: 'windows_hello',
                                    enabled: true,
                                  })
                                  const ok = res?.ok !== false
                                  if (ok) {
                                    setLockSetupPending(false)
                                  } else if (res?.message) {
                                    void showAlert({ tone: 'error', title: 'Windows Hello', message: res.message })
                                  }
                                } else {
                                  const res = await invokeAction<{ ok?: boolean; message?: string }>('configure_app_lock', {
                                    unlock_method: 'passcode',
                                  })
                                  if (res?.ok !== false && !appLock?.has_passcode) {
                                    setLockSetupPending(true)
                                  }
                                }
                              } finally {
                                setLockBusy(false)
                              }
                            }}
                            options={[
                              { id: 'passcode', label: tr('自定义密码', 'Passcode') },
                              { id: 'windows_hello', label: 'Windows Hello' },
                            ]}
                          />
                        </div>
                      </SettingRow>

                      {(appLock?.unlock_method || 'passcode') === 'passcode' && !appLock?.has_passcode && (
                        <div className="border-t border-[var(--border)] bg-[var(--bg-subtle)] px-4 py-3 space-y-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <input
                              type="password"
                              value={newPinDraft}
                              onChange={(e) => setNewPinDraft(e.target.value)}
                              placeholder={tr('新密码（至少 4 位）', 'New passcode (min 4)')}
                              className="h-8 w-44 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                            />
                            <input
                              type="password"
                              value={confirmPinDraft}
                              onChange={(e) => setConfirmPinDraft(e.target.value)}
                              placeholder={tr('确认密码', 'Confirm passcode')}
                              className="h-8 w-44 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                            />
                            <button
                              type="button"
                              disabled={lockBusy}
                              onClick={async () => {
                                if (newPinDraft.trim().length < 4) {
                                  void showAlert({ tone: 'warning', title: tr('密码格式', 'Invalid Passcode'), message: tr('密码长度至少为 4 位。', 'Passcode must be at least 4 characters.') })
                                  return
                                }
                                if (newPinDraft !== confirmPinDraft) {
                                  void showAlert({ tone: 'warning', title: tr('密码不一致', 'Mismatch'), message: tr('两次输入的密码不一致。', 'Passcodes do not match.') })
                                  return
                                }
                                setLockBusy(true)
                                try {
                                  const res = await invokeAction<{ ok?: boolean; message?: string }>('configure_app_lock', {
                                    enabled: true,
                                    unlock_method: 'passcode',
                                    new_passcode: newPinDraft,
                                  })
                                  const ok = res?.ok !== false
                                  if (ok) {
                                    setLockSetupPending(false)
                                    setNewPinDraft('')
                                    setConfirmPinDraft('')
                                    void showAlert({ tone: 'success', title: tr('安全锁', 'App Lock'), message: tr('密码已设置并开启锁屏保护。', 'Passcode saved and lock enabled.') })
                                  } else {
                                    void showAlert({ tone: 'error', title: tr('保存失败', 'Failed'), message: res?.message || tr('保存失败', 'Failed') })
                                  }
                                } catch (err) {
                                  void showAlert({
                                    tone: 'error',
                                    title: tr('保存失败', 'Failed'),
                                    message: err instanceof Error ? err.message : tr('保存失败', 'Failed'),
                                  })
                                } finally {
                                  setLockBusy(false)
                                }
                              }}
                              className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
                            >
                              {tr('保存并启用', 'Save & Enable')}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setLockSetupPending(false)
                                setNewPinDraft('')
                                setConfirmPinDraft('')
                              }}
                              className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] cursor-pointer"
                            >
                              {tr('取消', 'Cancel')}
                            </button>
                          </div>
                        </div>
                      )}

                      {(appLock?.unlock_method || 'passcode') === 'passcode' && appLock?.has_passcode && (
                        <SettingRow icon={<Shield className="h-4 w-4" />} title={tr('密码管理', 'Passcode')}>
                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setCurPinDraft('')
                                setNewPinDraft('')
                                setConfirmPinDraft('')
                                setLockPanelMode(lockPanelMode === 'change' ? null : 'change')
                              }}
                              className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] cursor-pointer hover:border-[var(--accent)]"
                            >
                              {tr('更改密码', 'Change')}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setCurPinDraft('')
                                setNewPinDraft('')
                                setConfirmPinDraft('')
                                setLockPanelMode(lockPanelMode === 'forgot' ? null : 'forgot')
                              }}
                              className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-secondary)] cursor-pointer hover:border-[var(--accent)] hover:text-[var(--accent)]"
                            >
                              {tr('忘记密码', 'Forgot')}
                            </button>
                          </div>
                        </SettingRow>
                      )}

                      {lockPanelMode === 'change' && appLock?.has_passcode && (
                        <div className="border-t border-[var(--border)] bg-[var(--bg-subtle)] px-4 py-3 space-y-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <input
                              type="password"
                              value={curPinDraft}
                              onChange={(e) => setCurPinDraft(e.target.value)}
                              placeholder={tr('当前密码', 'Current')}
                              className="h-8 w-40 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                            />
                            <input
                              type="password"
                              value={newPinDraft}
                              onChange={(e) => setNewPinDraft(e.target.value)}
                              placeholder={tr('新密码（至少 4 位）', 'New (min 4)')}
                              className="h-8 w-40 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                            />
                            <input
                              type="password"
                              value={confirmPinDraft}
                              onChange={(e) => setConfirmPinDraft(e.target.value)}
                              placeholder={tr('确认新密码', 'Confirm')}
                              className="h-8 w-40 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                            />
                            <button
                              type="button"
                              disabled={lockBusy}
                              onClick={async () => {
                                if (newPinDraft.trim().length < 4) {
                                  void showAlert({ tone: 'warning', title: tr('密码格式', 'Invalid Passcode'), message: tr('新密码长度至少为 4 位。', 'New passcode must be at least 4 characters.') })
                                  return
                                }
                                if (newPinDraft !== confirmPinDraft) {
                                  void showAlert({ tone: 'warning', title: tr('密码不一致', 'Mismatch'), message: tr('两次输入的新密码不一致。', 'Passcodes do not match.') })
                                  return
                                }
                                setLockBusy(true)
                                try {
                                  const res = await invokeAction<{ ok?: boolean; message?: string }>('configure_app_lock', {
                                    current_passcode: curPinDraft,
                                    new_passcode: newPinDraft,
                                  })
                                  const ok = res?.ok !== false
                                  if (ok) {
                                    setLockPanelMode(null)
                                    setCurPinDraft('')
                                    setNewPinDraft('')
                                    setConfirmPinDraft('')
                                    void showAlert({ tone: 'success', title: tr('密码管理', 'Passcode'), message: tr('密码已更新。', 'Passcode updated.') })
                                  } else {
                                    void showAlert({ tone: 'error', title: tr('修改失败', 'Failed'), message: res?.message || tr('修改失败', 'Failed') })
                                  }
                                } finally {
                                  setLockBusy(false)
                                }
                              }}
                              className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
                            >
                              {tr('保存', 'Save')}
                            </button>
                            <button
                              type="button"
                              onClick={() => setLockPanelMode(null)}
                              className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] cursor-pointer"
                            >
                              {tr('取消', 'Cancel')}
                            </button>
                          </div>
                        </div>
                      )}

                      {lockPanelMode === 'forgot' && (
                        <div className="border-t border-[var(--border)] bg-[var(--bg-subtle)] px-4 py-3 space-y-2.5">
                          {appLock?.windows_hello_available ? (
                            <div className="flex flex-wrap items-center gap-2">
                              <input
                                type="password"
                                value={newPinDraft}
                                onChange={(e) => setNewPinDraft(e.target.value)}
                                placeholder={tr('新密码（至少 4 位）', 'New passcode (min 4)')}
                                className="h-8 w-44 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                              />
                              <input
                                type="password"
                                value={confirmPinDraft}
                                onChange={(e) => setConfirmPinDraft(e.target.value)}
                                placeholder={tr('确认新密码', 'Confirm new')}
                                className="h-8 w-44 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)]"
                              />
                              <button
                                type="button"
                                disabled={lockBusy}
                                onClick={async () => {
                                  if (newPinDraft.trim().length < 4) {
                                    void showAlert({ tone: 'warning', title: tr('密码格式', 'Invalid Passcode'), message: tr('新密码长度至少为 4 位。', 'Passcode must be at least 4 characters.') })
                                    return
                                  }
                                  if (newPinDraft !== confirmPinDraft) {
                                    void showAlert({ tone: 'warning', title: tr('密码不一致', 'Mismatch'), message: tr('两次输入的新密码不一致。', 'Passcodes do not match.') })
                                    return
                                  }
                                  setLockBusy(true)
                                  try {
                                    const res = await invokeAction<{ ok?: boolean; message?: string }>('reset_passcode_via_hello', {
                                      new_passcode: newPinDraft,
                                    })
                                    const ok = res?.ok !== false
                                    if (ok) {
                                      setLockPanelMode(null)
                                      setNewPinDraft('')
                                      setConfirmPinDraft('')
                                      void showAlert({ tone: 'success', title: tr('密码管理', 'Passcode'), message: res?.message || tr('密码已重设。', 'Passcode reset.') })
                                    } else {
                                      void showAlert({ tone: 'error', title: tr('验证未通过', 'Failed'), message: res?.message || tr('Windows Hello 验证未通过。', 'Verification failed.') })
                                    }
                                  } finally {
                                    setLockBusy(false)
                                  }
                                }}
                                className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
                              >
                                <Fingerprint className="h-3.5 w-3.5" />
                                {tr('通过 Windows Hello 重设', 'Reset via Windows Hello')}
                              </button>
                              <button
                                type="button"
                                onClick={() => setLockPanelMode(null)}
                                className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] cursor-pointer"
                              >
                                {tr('取消', 'Cancel')}
                              </button>
                            </div>
                          ) : (
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-xs text-[var(--text-secondary)]">
                                {tr('重设需清除本地登录态与密钥。', 'Resetting clears local login state and saved keys.')}
                              </span>
                              <div className="flex items-center gap-2">
                                <button
                                  type="button"
                                  disabled={lockBusy}
                                  onClick={async () => {
                                    const confirmed = await showConfirm({
                                      tone: 'danger',
                                      title: tr('清除本地数据并重设', 'Erase Data & Reset'),
                                      message: tr('确定清空本地登录态、API 密钥与浏览器缓存以解除安全锁吗？', 'Clear local login state, saved keys & browser sessions to reset passcode?'),
                                      confirmLabel: tr('确认清除', 'Erase & Reset'),
                                    })
                                    if (confirmed) {
                                      void invokeAction('forgot_passcode_wipe_reset')
                                      setLockPanelMode(null)
                                      setLockSetupPending(false)
                                    }
                                  }}
                                  className="h-8 rounded-lg bg-rose-600 px-3 text-xs font-semibold text-white cursor-pointer"
                                >
                                  {tr('清除本地数据并重设', 'Erase & Reset')}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setLockPanelMode(null)}
                                  className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] cursor-pointer"
                                >
                                  {tr('取消', 'Cancel')}
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      )}

                      <SettingRow icon={<Shield className="h-4 w-4" />} title={tr('自动锁定', 'Auto-Lock')}>
                        <Select
                          value={String(appLock?.auto_lock_minutes ?? 15)}
                          onChange={(v) => void invokeAction('configure_app_lock', { auto_lock_minutes: Number(v) })}
                          options={[
                            { value: '0', label: tr('永不', 'Never') },
                            { value: '5', label: tr('5 分钟', '5 minutes') },
                            { value: '15', label: tr('15 分钟', '15 minutes') },
                            { value: '30', label: tr('30 分钟', '30 minutes') },
                            { value: '60', label: tr('60 分钟', '60 minutes') },
                          ]}
                          className="w-36"
                        />
                      </SettingRow>
                    </>
                  )}

                  <SettingRow icon={<ShieldCheck className="h-4 w-4 text-emerald-500" />} title={tr('数据保护', 'Data Protection')}>
                    <div className="flex flex-wrap items-center gap-2">
                      {appLock?.enabled && (
                        <button
                          type="button"
                          onClick={() => void invokeAction('lock_app')}
                          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] cursor-pointer hover:border-[var(--accent)]"
                        >
                          <Lock className="h-3.5 w-3.5" />
                          {tr('立即锁定', 'Lock Now')}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={async () => {
                          const confirmed = await showConfirm({
                            tone: 'danger',
                            title: tr('清除本地数据', 'Erase Local Data'),
                            message: tr('确定退出当前账号并清理本地所有保存的密钥与网页登录缓存吗？', 'Sign out and wipe saved keys and embedded browser sessions?'),
                            confirmLabel: tr('清除并退出', 'Erase & Sign Out'),
                          })
                          if (confirmed) {
                            void invokeAction('logout_account', { clear_local_data: true })
                          }
                        }}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 text-xs font-medium text-rose-500 cursor-pointer hover:bg-rose-500/20"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        {tr('清除本地数据', 'Erase Data')}
                      </button>
                    </div>
                  </SettingRow>
                </SectionGroup>

                <SectionGroup title={tr('通知', 'Notifications')}>
                  <SettingRow icon={<Bell className="h-4 w-4" />} title={tr('桌面通知', 'Desktop Notification')}>
                    <ToggleSwitch
                      checked={state.desktop_notify_enabled}
                      onChange={(next) => invokeAction('set_desktop_notify', { enabled: next })}
                    />
                  </SettingRow>

                  <SettingRow
                    icon={<Mail className="h-4 w-4" />}
                    title={tr('邮件通知', 'Email Alert')}
                    description={
                      state.cli_logged_in
                        ? tr(`收件人：${state.display_account_label}`, `To: ${state.display_account_label}`)
                        : tr('需先登录 Google 账号', 'Sign in first')
                    }
                  >
                    <ToggleSwitch
                      checked={state.gmail_config.enabled}
                      disabled={!state.cli_logged_in}
                      onChange={(next) => invokeAction('update_gmail_config', { enabled: next })}
                    />
                  </SettingRow>

                  {state.gmail_config.enabled && (
                    <div className="flex flex-col gap-2.5 bg-[var(--bg-subtle)]/40 px-4 py-3.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-[var(--text-secondary)]">
                          {tr('应用专用密码', 'App Password')}
                        </span>
                        <button
                          type="button"
                          onClick={() => invokeAction('open_url', { url: 'https://myaccount.google.com/apppasswords' })}
                          className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                        >
                          {tr('获取密码', 'Get Password')}
                          <ExternalLink className="h-3 w-3" />
                        </button>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="password"
                          value={gmailPass}
                          onChange={(e) => setGmailPass(e.target.value)}
                          onBlur={() => {
                            if (gmailPass !== state.gmail_config.app_password) {
                              void saveGmailPassword(gmailPass)
                            }
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              void saveGmailPassword(gmailPass)
                            }
                          }}
                          placeholder="xxxx xxxx xxxx xxxx"
                          className="h-8 min-w-[200px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                        />
                        <button
                          type="button"
                          disabled={sendingTest || !state.cli_logged_in}
                          onClick={async () => {
                            setSendingTest(true)
                            try {
                              await saveGmailPassword(gmailPass)
                              const res = await invokeAction<{ ok: boolean; message: string }>('test_gmail')
                              void showAlert({
                                tone: res.ok ? 'success' : 'error',
                                title: tr('邮件通知', 'Email Alert'),
                                message: res.message || (res.ok ? tr('测试邮件已发送。', 'Test email sent.') : tr('发送失败。', 'Send failed.')),
                              })
                            } finally {
                              setSendingTest(false)
                            }
                          }}
                          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                        >
                          <Send className="h-3.5 w-3.5" />
                          {sendingTest ? tr('发送中...', 'Sending...') : tr('发送测试', 'Send Test')}
                        </button>
                      </div>
                    </div>
                  )}
                </SectionGroup>
              </>
            )}

            {/* 3. STORAGE */}
            {activeGroup === 'storage' && (
              <>
                <SectionGroup title={tr('本地目录', 'Local Folders')}>
                  {/* Media Studio Output Folder */}
                  <div className="flex flex-col gap-2 border-b border-[var(--border)] p-4">
                    <div className="text-[13px] font-medium text-[var(--text-primary)]">
                      {tr('媒体输出目录', 'Media Output Folder')}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={mediaDirDraft !== null ? mediaDirDraft : state.local_media_dir}
                        onChange={(e) => setMediaDirDraft(e.target.value)}
                        onBlur={() => {
                          if (mediaDirDraft !== null) void commitMediaDir(mediaDirDraft)
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && mediaDirDraft !== null) void commitMediaDir(mediaDirDraft)
                        }}
                        placeholder={state.default_local_media_dir || tr('输入目录路径...', 'Enter path...')}
                        className="h-8 min-w-[200px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                      />
                      <button
                        type="button"
                        onClick={async () => {
                          const picked = await pickLocalDirectory()
                          if (picked) await commitMediaDir(picked)
                        }}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        {tr('选取…', 'Choose…')}
                      </button>
                      <button
                        type="button"
                        onClick={() => invokeAction('open_output_dir')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        {tr('打开', 'Open')}
                      </button>
                      {state.default_local_media_dir && state.local_media_dir !== state.default_local_media_dir && (
                        <button
                          type="button"
                          onClick={() => void commitMediaDir('')}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          {tr('恢复默认', 'Reset')}
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Research & Notebook Storage Folder */}
                  <div className="flex flex-col gap-2 p-4">
                    <div className="flex items-center gap-2 text-[13px] font-medium text-[var(--text-primary)]">
                      <BookOpen className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                      <span>{tr('笔记目录', 'Notebook Folder')}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={researchDirDraft !== null ? researchDirDraft : state.local_research_dir || ''}
                        onChange={(e) => setResearchDirDraft(e.target.value)}
                        onBlur={() => {
                          if (researchDirDraft !== null) void commitResearchDir(researchDirDraft)
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && researchDirDraft !== null) void commitResearchDir(researchDirDraft)
                        }}
                        placeholder={state.default_local_research_dir || tr('输入目录路径...', 'Enter path...')}
                        className="h-8 min-w-[200px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                      />
                      <button
                        type="button"
                        onClick={async () => {
                          const picked = await pickLocalDirectory()
                          if (picked) await commitResearchDir(picked)
                        }}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        {tr('选取…', 'Choose…')}
                      </button>
                      <button
                        type="button"
                        onClick={() => invokeAction('open_research_dir')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        {tr('打开', 'Open')}
                      </button>
                      {state.default_local_research_dir &&
                        state.local_research_dir &&
                        state.local_research_dir !== state.default_local_research_dir && (
                          <button
                            type="button"
                            onClick={() => void commitResearchDir('')}
                            className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] cursor-pointer"
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                            {tr('恢复默认', 'Reset')}
                          </button>
                        )}
                    </div>
                  </div>
                </SectionGroup>

                <SectionGroup title="Google Flow">
                  <SettingRow
                    title={tr('新视频自动下载', 'Auto-Download New Videos')}
                  >
                    <ToggleSwitch
                      checked={state.flow_auto_capture_video !== false}
                      onChange={(next) => void invokeAction('set_flow_settings', { auto_capture_video: next })}
                    />
                  </SettingRow>
                  <SettingRow
                    title={tr('手动下载自动归档', 'Auto-Archive Manual Downloads')}
                  >
                    <ToggleSwitch
                      checked={state.flow_intercept_downloads !== false}
                      onChange={(next) => void invokeAction('set_flow_settings', { intercept_downloads: next })}
                    />
                  </SettingRow>
                  <SettingRow title={tr('下载并发线程', 'Download Threads')}>
                    <Select
                      value={state.flow_download_threads || 4}
                      onChange={(val) => void invokeAction('set_flow_settings', { download_threads: Number(val) })}
                      options={[
                        { value: 2, label: tr('2 线程', '2 threads') },
                        { value: 4, label: tr('4 线程', '4 threads') },
                        { value: 6, label: tr('6 线程', '6 threads') },
                      ]}
                      className="w-32"
                    />
                  </SettingRow>
                  <div className="flex flex-col gap-2 border-t border-[var(--border)] p-4">
                    <div className="text-[13px] font-medium text-[var(--text-primary)]">
                      {tr('默认归档目录', 'Default Archive Folder')}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={flowDirDraft !== null ? flowDirDraft : state.flow_archive_dir || ''}
                        onChange={(e) => setFlowDirDraft(e.target.value)}
                        onBlur={() => {
                          if (flowDirDraft !== null) void commitFlowDir(flowDirDraft)
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && flowDirDraft !== null) void commitFlowDir(flowDirDraft)
                        }}
                        placeholder={state.local_media_dir || tr('留空则跟随媒体输出目录', 'Leave empty to follow Media Output Folder')}
                        className="h-8 min-w-[200px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                      />
                      <button
                        type="button"
                        onClick={async () => {
                          const picked = await pickLocalDirectory()
                          if (picked) await commitFlowDir(picked)
                        }}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        {tr('选取…', 'Choose…')}
                      </button>
                      <button
                        type="button"
                        onClick={() => invokeAction('open_flow_archive_dir')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        {tr('打开', 'Open')}
                      </button>
                      {Boolean(state.flow_archive_dir) && (
                        <button
                          type="button"
                          onClick={() => void commitFlowDir('')}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          {tr('恢复默认', 'Reset')}
                        </button>
                      )}
                    </div>
                  </div>
                </SectionGroup>

                <SectionGroup
                  title="Google Drive"
                  right={
                    caps.isOnline ? (
                      <Badge tone={state.drive_persisted ? 'success' : 'warning'}>
                        {state.drive_persisted
                          ? state.drive_total_gb > 0
                            ? tr(`已连接 · 剩余 ${formatStorageGb(state.drive_free_gb)}`, `Connected · ${formatStorageGb(state.drive_free_gb)} free`)
                            : tr('已连接', 'Connected')
                          : tr('未连接', 'Disconnected')}
                      </Badge>
                    ) : undefined
                  }
                >
                  <SettingRow
                    icon={<HardDrive className="h-4 w-4" />}
                    title={tr('云盘授权', 'Drive Authorization')}
                    description="MyDrive/OmniHub"
                  >
                    <div className="flex items-center gap-1.5">
                      {(caps.isOnline || state.active_vm_count > 0 || state.active_sessions.length > 0) &&
                        state.drive_config_ready &&
                        !state.drive_persisted && (
                          <button
                            type="button"
                            disabled={state.is_waking_colab}
                            onClick={() => invokeAction('hot_redeploy_colab')}
                            className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            {tr('连接', 'Connect')}
                          </button>
                        )}
                      <button
                        type="button"
                        disabled={state.drive_auth_busy}
                        onClick={() => invokeAction('start_drive_quick_auth')}
                        className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3.5 text-xs font-semibold disabled:opacity-45 cursor-pointer ${
                          state.drive_config_ready
                            ? 'border border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)]'
                            : 'bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)]'
                        }`}
                      >
                        <UserCheck className="h-3.5 w-3.5" />
                        {state.drive_auth_busy
                          ? tr('授权中...', 'Authorizing...')
                          : state.drive_config_ready
                            ? tr('重新授权', 'Re-auth')
                            : tr('授权', 'Authorize')}
                      </button>
                      {state.drive_config_ready && (
                        <button
                          type="button"
                          disabled={state.drive_auth_busy}
                          onClick={() => invokeAction('clear_drive_config')}
                          className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--danger-soft)] px-2.5 text-xs font-semibold text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white disabled:opacity-45 cursor-pointer"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          {tr('移除', 'Remove')}
                        </button>
                      )}
                    </div>
                  </SettingRow>

                  <SettingRow title={tr('自动备份模型', 'Auto-Backup Models')}>
                    <ToggleSwitch
                      checked={Boolean(state.drive_backup_models)}
                      onChange={(next) => invokeAction('set_drive_backup_models', { enabled: next })}
                    />
                  </SettingRow>

                  <div className="border-t border-[var(--border)]">
                    <button
                      type="button"
                      onClick={() => setDriveAdvancedOpen((v) => !v)}
                      className="flex w-full items-center justify-between px-4 py-2.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <span>{tr('高级授权', 'Advanced Auth')}</span>
                      {driveAdvancedOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    </button>

                    {driveAdvancedOpen && (
                      <div className="flex flex-col gap-3 border-t border-[var(--border)] bg-[var(--bg-subtle)]/40 p-4">
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setDriveAuthTab('oauth')}
                            className={`rounded-lg px-3 py-1 text-xs font-medium cursor-pointer ${
                              driveAuthTab === 'oauth'
                                ? 'bg-[var(--accent)] text-white'
                                : 'bg-[var(--bg-card)] text-[var(--text-secondary)]'
                            }`}
                          >
                            {tr('自有 OAuth', 'Custom OAuth')}
                          </button>
                          <button
                            type="button"
                            onClick={() => setDriveAuthTab('rclone')}
                            className={`rounded-lg px-3 py-1 text-xs font-medium cursor-pointer ${
                              driveAuthTab === 'rclone'
                                ? 'bg-[var(--accent)] text-white'
                                : 'bg-[var(--bg-card)] text-[var(--text-secondary)]'
                            }`}
                          >
                            {tr('rclone 令牌', 'rclone Token')}
                          </button>
                        </div>

                        {driveAuthTab === 'oauth' ? (
                          <div className="flex flex-col gap-2.5">
                            <textarea
                              rows={2}
                              value={driveOAuthJson}
                              onChange={(e) => handleOAuthJsonInput(e.target.value)}
                              placeholder={tr('粘贴 client_secret_*.json 自动填充...', 'Paste client_secret_*.json...')}
                              className="w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] p-2 font-mono text-[11px] outline-none focus:border-[var(--accent)]"
                            />
                            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                              <input
                                type="text"
                                value={driveClientId}
                                onChange={(e) => setDriveClientId(e.target.value)}
                                placeholder="Client ID"
                                className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                              />
                              <input
                                type="password"
                                value={driveClientSecret}
                                onChange={(e) => setDriveClientSecret(e.target.value)}
                                placeholder="Client Secret"
                                className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                              />
                            </div>
                            <div className="flex justify-end">
                              <button
                                type="button"
                                disabled={state.drive_auth_busy || (!driveOAuthJson.trim() && (!driveClientId.trim() || !driveClientSecret.trim()))}
                                onClick={() =>
                                  invokeAction('start_drive_oauth', {
                                    client_id: driveClientId,
                                    client_secret: driveClientSecret,
                                    oauth_json: driveOAuthJson,
                                  })
                                }
                                className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                              >
                                {tr('授权', 'Authorize')}
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div className="flex flex-col gap-2.5">
                            <textarea
                              rows={3}
                              value={driveRcloneRaw}
                              onChange={(e) => setDriveRcloneRaw(e.target.value)}
                              placeholder={tr('粘贴 rclone 令牌 JSON 或配置...', 'Paste rclone token JSON...')}
                              className="w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] p-2.5 font-mono text-[11px] outline-none focus:border-[var(--accent)]"
                            />
                            <div className="flex justify-end">
                              <button
                                type="button"
                                disabled={state.drive_auth_busy || !driveRcloneRaw.trim()}
                                onClick={() => invokeAction('save_drive_token', { raw: driveRcloneRaw })}
                                className="h-8 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                              >
                                {tr('保存', 'Save')}
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </SectionGroup>
              </>
            )}

            {/* 4. API KEYS & EXTERNAL TOOLS */}
            {activeGroup === 'keys_tools' && (
              <>
                <SectionGroup
                  title="Google AI Studio"
                  right={
                    <button
                      type="button"
                      onClick={() => invokeAction('open_url', { url: 'https://aistudio.google.com/apikey' })}
                      className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      {tr('获取密钥', 'Get Key')}
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  }
                >
                  <div className="flex flex-col gap-3 p-4">
                    {state.ai_studio_key_configured && (
                      <div className="flex items-center justify-between rounded-xl bg-[var(--success-soft)] px-3 py-2 text-xs">
                        <div className="flex items-center gap-2 font-medium text-[var(--success)]">
                          <CheckCircle2 className="h-4 w-4 shrink-0" />
                          <code className="font-mono">{state.ai_studio_api_key_masked}</code>
                        </div>
                        <button
                          type="button"
                          onClick={async () => {
                            await invokeAction('set_ai_studio_api_key', { api_key: '' })
                            setAiStudioDraft('')
                          }}
                          className="text-[11.5px] font-medium text-[var(--text-secondary)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          {tr('清除', 'Clear')}
                        </button>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2">
                      <div className="relative min-w-[220px] flex-1">
                        <KeyRound className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                        <input
                          type="password"
                          autoComplete="off"
                          value={aiStudioDraft}
                          onChange={(e) => setAiStudioDraft(e.target.value)}
                          onBlur={() => {
                            if (aiStudioDraft.trim()) void handleSaveAiStudioKey()
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' && aiStudioDraft.trim()) void handleSaveAiStudioKey()
                          }}
                          placeholder={
                            state.ai_studio_key_configured
                              ? tr('输入新 API Key (AIza...)', 'Enter new API key (AIza...)')
                              : tr('输入 API Key (AIza...)', 'Enter API Key (AIza...)')
                          }
                          className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] pl-8 pr-3 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                        />
                      </div>
                      <button
                        type="button"
                        disabled={state.ai_studio_test_busy || (!state.ai_studio_key_configured && !aiStudioDraft.trim())}
                        onClick={() => invokeAction('test_ai_studio_key', { api_key: aiStudioDraft.trim() })}
                        className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                      >
                        <Activity className="h-3.5 w-3.5 text-[var(--accent)]" />
                        {state.ai_studio_test_busy ? tr('测试中...', 'Testing...') : tr('测试连接', 'Test')}
                      </button>
                    </div>
                  </div>
                </SectionGroup>

                <SectionGroup
                  title="HuggingFace Token"
                  right={
                    <button
                      type="button"
                      onClick={() => invokeAction('open_url', { url: 'https://huggingface.co/settings/tokens' })}
                      className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      {tr('获取 Token', 'Get Token')}
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  }
                >
                  <div className="p-4">
                    <input
                      type="password"
                      value={hfDraft !== null ? hfDraft : state.hf_token}
                      onChange={(e) => setHfDraft(e.target.value)}
                      onBlur={() => {
                        if (hfDraft !== null) {
                          invokeAction('set_hf_token', { token: hfDraft })
                          setHfDraft(null)
                        }
                      }}
                      placeholder="hf_..."
                      className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                </SectionGroup>

                <SectionGroup title={tr('本地网关', 'Local Gateway')}>
                  <SettingRow title={tr('启用服务', 'Enable Service')}>
                    <ToggleSwitch
                      checked={state.local_gateway_running}
                      onChange={(next) =>
                        next
                          ? invokeAction('start_local_gateway', { port: portValue })
                          : invokeAction('stop_local_gateway')
                      }
                    />
                  </SettingRow>

                  <SettingRow title={tr('端口', 'Port')}>
                    <div className="flex items-center gap-2">
                      <Stepper
                        value={portValue}
                        min={1024}
                        max={65535}
                        onChange={(n) => {
                          setPortDraft(n)
                          invokeAction('set_local_gateway_port', { port: n })
                        }}
                      />
                      <button
                        type="button"
                        disabled={!caps.canProbeGateway}
                        onClick={() => invokeAction('probe_local_gateway')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                      >
                        <Activity className="h-3.5 w-3.5 text-[var(--accent)]" />
                        {state.gateway_probe_busy ? tr('测速中...', 'Probing...') : tr('测速', 'Probe')}
                      </button>
                    </div>
                  </SettingRow>

                  <div className="flex flex-col gap-2.5 bg-[var(--bg-subtle)]/35 p-4 text-xs">
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-[var(--text-muted)]">{tr('接口地址', 'Endpoint')}</span>
                      <code className="min-w-0 flex-1 truncate rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 py-1.5 font-mono text-[var(--text-primary)]">
                        {gwBase}
                      </code>
                      <button
                        type="button"
                        onClick={() => copyToClipboard(gwBase, tr('已复制', 'Copied'))}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 hover:border-[var(--accent)] cursor-pointer"
                      >
                        <Copy className="h-3 w-3" />
                        {tr('复制', 'Copy')}
                      </button>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-[var(--text-muted)]">{tr('访问密钥', 'API Key')}</span>
                      <input
                        type={effectiveShowApiKey ? 'text' : 'password'}
                        autoComplete="off"
                        value={effectiveShowApiKey ? keyValue : maskedApiKey}
                        readOnly={!effectiveShowApiKey}
                        onChange={(e) => {
                          if (effectiveShowApiKey) setKeyDraft(e.target.value)
                        }}
                        className="h-8 min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-xs outline-none focus:border-[var(--accent)]"
                      />
                      <button
                        type="button"
                        disabled={state.mask_server_url}
                        onClick={() => setShowApiKey((v) => !v)}
                        className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-secondary)] hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                      >
                        {effectiveShowApiKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                      </button>
                      <button
                        type="button"
                        onClick={() => copyToClipboard(keyValue, tr('已复制', 'Copied'))}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 hover:border-[var(--accent)] cursor-pointer"
                      >
                        <Copy className="h-3 w-3" />
                        {tr('复制', 'Copy')}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setKeyDraft(null)
                          invokeAction('regen_api_key')
                        }}
                        className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 hover:border-[var(--accent)] cursor-pointer"
                      >
                        {tr('重置', 'Reset')}
                      </button>
                      <button
                        type="button"
                        disabled={!caps.canSyncApiKey}
                        onClick={() => {
                          invokeAction('sync_api_key', { key: keyValue })
                          setKeyDraft(null)
                        }}
                        className="h-8 rounded-lg bg-[var(--accent-soft)] px-2.5 font-semibold text-[var(--accent)] hover:bg-[var(--accent)] hover:text-white disabled:opacity-45 cursor-pointer"
                      >
                        {tr('同步', 'Sync')}
                      </button>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-[var(--text-muted)]">{tr('当前模型', 'Model')}</span>
                      <code className="min-w-0 flex-1 truncate rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 py-1.5 font-mono text-[var(--text-secondary)]">
                        {caps.loadedLlmModel ? caps.loadedLlmModel.repo_id : tr('未加载', 'None')}
                      </code>
                      <button
                        type="button"
                        disabled={!caps.loadedLlmModel}
                        onClick={() =>
                          caps.loadedLlmModel && copyToClipboard(caps.loadedLlmModel.repo_id, tr('已复制', 'Copied'))
                        }
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                      >
                        <Copy className="h-3 w-3" />
                        {tr('复制', 'Copy')}
                      </button>
                    </div>
                  </div>
                </SectionGroup>

                <SectionGroup
                  title="Claude Code CLI"
                  right={
                    <Badge tone={state.claude_cli_installed ? 'success' : 'warning'}>
                      {state.claude_cli_installed
                        ? state.claude_cli_version || tr('已安装', 'Installed')
                        : tr('未安装', 'Missing')}
                    </Badge>
                  }
                >
                  <SettingRow icon={<Terminal className="h-4 w-4" />} title={tr('命令行终端', 'CLI Terminal')}>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={!state.claude_cli_installed}
                        onClick={() => invokeAction('launch_claude_terminal')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                      >
                        <Terminal className="h-3.5 w-3.5" />
                        {tr('打开终端', 'Open')}
                      </button>
                      <button
                        type="button"
                        onClick={() => invokeAction('refresh_claude_env')}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs hover:border-[var(--accent)] cursor-pointer"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        {tr('刷新', 'Refresh')}
                      </button>
                    </div>
                  </SettingRow>

                  {!state.claude_cli_installed && (
                    <div className="flex items-center justify-between gap-2 bg-[var(--warning-soft)] px-4 py-2 text-xs">
                      <code className="font-mono text-[11.5px]">npm install -g @anthropic-ai/claude-code</code>
                      <button
                        type="button"
                        onClick={() => copyToClipboard('npm install -g @anthropic-ai/claude-code', tr('已复制安装命令', 'Copied'))}
                        className="font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                      >
                        {tr('复制命令', 'Copy')}
                      </button>
                    </div>
                  )}

                  <div className="flex flex-col gap-2 border-t border-[var(--border)] p-4">
                    <div className="text-[13px] font-medium text-[var(--text-primary)]">
                      {tr('工作目录', 'Working Folder')}
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={claudeDirDraft !== null ? claudeDirDraft : state.claude_project_dir}
                        onChange={(e) => setClaudeDirDraft(e.target.value)}
                        onBlur={() => {
                          if (claudeDirDraft !== null) {
                            const next = claudeDirDraft.trim()
                            setClaudeDirDraft(null)
                            if (next && next !== state.claude_project_dir) {
                              invokeAction('set_claude_project_dir', { path: next })
                            }
                          }
                        }}
                        placeholder={tr('选择文件夹...', 'Select folder...')}
                        className="h-8 min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                      />
                      <button
                        type="button"
                        onClick={async () => {
                          const picked = await pickLocalDirectory()
                          if (picked) {
                            setClaudeDirDraft(null)
                            await invokeAction('set_claude_project_dir', { path: picked })
                          }
                        }}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        {tr('选取…', 'Choose…')}
                      </button>
                    </div>
                  </div>

                  <SettingRow
                    title={tr('全局配置', 'Global Config')}
                    description="~/.claude/settings.json"
                  >
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={!state.claude_cli_installed}
                        onClick={() => invokeAction('apply_claude_settings')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--accent)]/40 bg-[var(--accent-soft)] px-3 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--accent)] hover:text-white disabled:opacity-45 cursor-pointer"
                      >
                        <Wrench className="h-3.5 w-3.5" />
                        {state.claude_settings_has_backup ? tr('更新', 'Update') : tr('启用', 'Enable')}
                      </button>
                      {state.claude_settings_has_backup && (
                        <button
                          type="button"
                          onClick={() => invokeAction('restore_claude_settings')}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-xs text-[var(--text-secondary)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          {tr('恢复默认', 'Restore')}
                        </button>
                      )}
                    </div>
                  </SettingRow>

                  <div className="border-t border-[var(--border)]">
                    <button
                      type="button"
                      onClick={() => setGatewayAdvOpen((v) => !v)}
                      className="flex w-full items-center justify-between px-4 py-2.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <span>{tr('高级设置', 'Advanced')}</span>
                      {gatewayAdvOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    </button>

                    {gatewayAdvOpen && (
                      <div className="flex flex-col gap-3 border-t border-[var(--border)] bg-[var(--bg-subtle)]/35 p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <ToggleSwitch
                            checked={state.sse_keepalive_enabled}
                            label={tr('心跳保活', 'Keepalive')}
                            onChange={(next) => invokeAction('set_sse_keepalive_enabled', { enabled: next })}
                          />
                          <div className={`flex items-center gap-2 ${!state.sse_keepalive_enabled ? 'pointer-events-none opacity-50' : ''}`}>
                            <span className="text-xs text-[var(--text-secondary)]">{tr('间隔(秒)', 'Interval (s)')}</span>
                            <Stepper
                              value={state.sse_keepalive_interval_sec}
                              min={5}
                              max={60}
                              onChange={(n) => invokeAction('set_sse_keepalive_interval', { interval_sec: n })}
                            />
                          </div>
                        </div>

                        <div className="overflow-hidden rounded-xl bg-[var(--code-bg)] text-[var(--code-fg)]">
                          <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5">
                            <div className="flex items-center gap-1">
                              {(['ps', 'bash', 'py'] as const).map((id) => (
                                <button
                                  key={id}
                                  type="button"
                                  onClick={() => setSnippetTab(id)}
                                  className={`rounded px-2 py-0.5 text-[11px] font-medium cursor-pointer ${
                                    snippetTab === id ? 'bg-[var(--accent)] text-white' : 'text-slate-400 hover:text-white'
                                  }`}
                                >
                                  {id === 'ps' ? 'PowerShell' : id === 'bash' ? 'Bash' : 'Python'}
                                </button>
                              ))}
                            </div>
                            <button
                              type="button"
                              onClick={() => copyToClipboard(snippets[snippetTab], tr('已复制', 'Copied'))}
                              className="inline-flex items-center gap-1 rounded bg-white/10 px-2 py-0.5 text-[11px] text-white cursor-pointer"
                            >
                              <CheckCircle2 className="h-3 w-3" />
                              {tr('复制', 'Copy')}
                            </button>
                          </div>
                          <pre className="overflow-x-auto p-3 font-mono text-[11px] leading-relaxed selectable">
                            {displaySnippets[snippetTab]}
                          </pre>
                        </div>
                      </div>
                    )}
                  </div>
                </SectionGroup>
              </>
            )}

            {/* 5. COMPUTE & COMFYUI ENGINE */}
            {activeGroup === 'compute' && (
              <>
                <SectionGroup title={tr('实例与调度', 'Runtime & Scheduling')}>
                  <SettingRow title={tr('闲置释放', 'Idle Release')}>
                    <Select
                      value={state.idle_timeout_minutes}
                      onChange={(val) => invokeAction('set_idle_timeout', { minutes: Number(val) })}
                      options={state.idle_choices.map((c) => ({ value: c.minutes, label: c.label }))}
                      className="w-32"
                    />
                  </SettingRow>

                  <div className="border-t border-[var(--border)] px-4 py-2.5">
                    <button
                      type="button"
                      onClick={() => setShowPollingAdv((v) => !v)}
                      className="flex w-fit items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <span>{showPollingAdv ? '▾' : '▸'}</span>
                      <span>{tr('高级排队参数', 'Advanced Queue Settings')}</span>
                    </button>
                  </div>

                  {showPollingAdv && (
                    <>
                      <SettingRow title={tr('重试间隔（秒）', 'Retry Interval (s)')}>
                        <Stepper
                          value={pc.interval_sec}
                          min={10}
                          max={300}
                          step={5}
                          onChange={(v) => invokeAction('update_polling_config', { interval_sec: v })}
                        />
                      </SettingRow>
                      <SettingRow title={tr('单轮次数上限', 'Max Attempts / Wave')}>
                        <Stepper
                          value={pc.max_attempts_per_wave}
                          min={5}
                          max={200}
                          step={5}
                          onChange={(v) => invokeAction('update_polling_config', { max_attempts_per_wave: v })}
                        />
                      </SettingRow>
                      <SettingRow title={tr('单轮时长（分钟）', 'Max Wave Duration (m)')}>
                        <Stepper
                          value={pc.max_wave_minutes}
                          min={15}
                          max={360}
                          step={15}
                          onChange={(v) => invokeAction('update_polling_config', { max_wave_minutes: v })}
                        />
                      </SettingRow>
                      <SettingRow title={tr('冷却时间（分钟）', 'Cooldown (m)')}>
                        <Stepper
                          value={pc.cooldown_minutes}
                          min={1}
                          max={120}
                          step={5}
                          onChange={(v) => invokeAction('update_polling_config', { cooldown_minutes: v })}
                        />
                      </SettingRow>
                      <SettingRow title={tr('最大轮次', 'Max Waves')}>
                        <Stepper
                          value={pc.max_waves}
                          min={1}
                          max={12}
                          step={1}
                          onChange={(v) => invokeAction('update_polling_config', { max_waves: v })}
                        />
                      </SettingRow>
                    </>
                  )}

                  {pc.risk_warnings.length > 0 && (
                    <div className="flex flex-col gap-1 bg-[var(--warning-soft)] px-4 py-3 text-xs text-[var(--warning)]">
                      {pc.risk_warnings.map((w, i) => (
                        <div key={i} className="flex items-start gap-1.5 font-medium">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <span>{w}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </SectionGroup>

                <SectionGroup title={tr('显存策略', 'VRAM Policy')}>
                  {(
                    [
                      ['exclusive', tr('独占模式', 'Exclusive')],
                      ['coexist', tr('智能共存', 'Smart Coexist')],
                      ['idle_reclaim', tr('空闲回收', 'Idle Reclaim')],
                    ] as Array<[VramPolicy, string]>
                  ).map(([pid, title]) => {
                    const active = state.vram_policy === pid
                    return (
                      <button
                        key={pid}
                        type="button"
                        onClick={() => invokeAction('set_vram_policy', { policy: pid })}
                        className="inset-row flex w-full items-center justify-between gap-4 border-b border-[var(--border)] px-4 py-3 text-left last:border-b-0 cursor-pointer"
                      >
                        <div className={`text-[13px] font-medium ${active ? 'text-[var(--accent)] font-semibold' : 'text-[var(--text-primary)]'}`}>
                          {title}
                        </div>
                        <span
                          className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                            active ? 'border-[var(--accent)] bg-[var(--accent)]' : 'border-[var(--border-strong)]'
                          }`}
                        >
                          {active && <span className="h-1.5 w-1.5 rounded-full bg-white" />}
                        </span>
                      </button>
                    )
                  })}

                  {state.vram_policy === 'idle_reclaim' && (
                    <SettingRow title={tr('空闲阈值（分钟）', 'Idle Threshold (m)')}>
                      <Stepper
                        value={state.idle_reclaim_minutes}
                        min={3}
                        max={180}
                        step={3}
                        onChange={(v) => invokeAction('set_idle_reclaim_minutes', { minutes: v })}
                      />
                    </SettingRow>
                  )}
                </SectionGroup>

                <SectionGroup title="ComfyUI">
                  <SettingRow title={tr('启动前释放显存', 'Free VRAM Before Launch')}>
                    <ToggleSwitch
                      checked={state.comfy_unload_others_on_start}
                      onChange={(v) => invokeAction('set_comfy_unload_others', { value: v })}
                    />
                  </SettingRow>

                  <SettingRow title={tr('维护', 'Maintenance')}>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={!caps.canControlComfy}
                        onClick={() => invokeAction('sync_comfy_drive')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                      >
                        <FolderSync className="h-3.5 w-3.5" />
                        {tr('同步云盘', 'Sync Drive')}
                      </button>
                      <button
                        type="button"
                        disabled={!caps.canControlComfy}
                        onClick={() => invokeAction('free_comfy_vram')}
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs text-[var(--text-secondary)] hover:border-[var(--danger)] hover:text-[var(--danger)] disabled:opacity-45 cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        {tr('释放显存', 'Free VRAM')}
                      </button>
                    </div>
                  </SettingRow>

                  <div className="border-t border-[var(--border)] px-4 py-2.5">
                    <button
                      type="button"
                      onClick={() => setShowComfyDlAdv((v) => !v)}
                      className="flex w-fit items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <span>{showComfyDlAdv ? '▾' : '▸'}</span>
                      <span>{tr('手动下载权重', 'Manual Weight Download')}</span>
                    </button>
                  </div>

                  {showComfyDlAdv && (
                    <div className="flex flex-col gap-2.5 border-t border-[var(--border)] p-4">
                      <div className="flex flex-wrap items-center gap-2">
                        <Select
                          value={comfySubfolder}
                          onChange={setComfySubfolder}
                          options={state.comfy_weight_subfolders.map((sf) => ({
                            value: sf,
                            label: `models/${sf}`,
                          }))}
                          className="w-40"
                        />
                        <input
                          type="text"
                          value={comfySrcUrl}
                          onChange={(e) => setComfySrcUrl(e.target.value)}
                          placeholder={tr('直链 URL 或 HuggingFace ID', 'Direct URL or HF Repo ID')}
                          className="h-8 min-w-[200px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs outline-none focus:border-[var(--accent)]"
                        />
                      </div>
                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          value={comfyFname}
                          onChange={(e) => setComfyFname(e.target.value)}
                          placeholder={tr('可选目标文件名', 'Optional filename')}
                          className="h-8 min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs outline-none focus:border-[var(--accent)]"
                        />
                        <button
                          type="button"
                          disabled={!caps.canControlComfy || !comfySrcUrl.trim()}
                          onClick={() =>
                            invokeAction('download_comfy_weight', {
                              source: comfySrcUrl,
                              filename: comfyFname,
                              subfolder: comfySubfolder,
                            })
                          }
                          className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                        >
                          <Download className="h-3.5 w-3.5" />
                          {tr('下载', 'Download')}
                        </button>
                      </div>
                    </div>
                  )}
                </SectionGroup>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
