import { createTr } from '../i18n'
import React, { useEffect, useId, useRef, useState } from 'react'
import { AlertTriangle, Check, Cpu, Minus, Power, Sparkles, X } from 'lucide-react'
import { invokeAction } from '../api'
import type { AppState, QuantOption } from '../types'
import { Badge, Select } from './UiPrimitives'

export function ExpandedPromptModal({
  open,
  state,
  onClose,
}: {
  open: boolean
  state: AppState
  onClose: () => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)

  const [visual, setVisual] = useState(state.visual_prompt)
  const [soundscape, setSoundscape] = useState(state.soundscape_prompt)
  const [music, setMusic] = useState(state.music_prompt)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (open) {
      setVisual(state.visual_prompt)
      setSoundscape(state.soundscape_prompt)
      setMusic(state.music_prompt)
    }
  }, [open, state.visual_prompt, state.soundscape_prompt, state.music_prompt])

  if (!open) return null

  const spec = state.all_models.find((m) => m.id === state.selected_model_id)
  const isVideo = spec?.modality === 'video_audio' || spec?.modality === 'video'
  const isAudio = spec?.modality === 'audio'

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]">
      <div className="anim-dialog flex w-full max-w-4xl flex-col gap-4 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-2xl">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-bold text-[var(--text-primary)]">
            <Sparkles className="h-4 w-4 text-[var(--accent)]" />
            {tr('提示词扩展编辑器', 'Expanded Prompt Editor')}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <textarea
          value={visual}
          onChange={(e) => setVisual(e.target.value)}
          rows={11}
          placeholder={
            isAudio
              ? tr('输入配音台词、曲风描述或音效描述', 'Enter speech script, music style or SFX prompt')
              : tr('画面描述提示词', 'Visual Prompt')
          }
          className="w-full resize-y rounded-xl border border-[var(--border)] bg-[var(--bg-input)] p-3.5 text-sm leading-relaxed text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
        />

        {isVideo && (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div>
              <div className="mb-1 text-xs font-medium text-[var(--text-secondary)]">
                {tr('环境音效与对白', 'Soundscape')}
              </div>
              <textarea
                value={soundscape}
                onChange={(e) => setSoundscape(e.target.value)}
                rows={3}
                placeholder={tr('环境音效提示词', 'Sound Effects Prompt')}
                className="w-full rounded-xl border border-[var(--border)] bg-[var(--bg-input)] p-2.5 text-xs outline-none focus:border-[var(--accent)]"
              />
            </div>
            <div>
              <div className="mb-1 text-xs font-medium text-[var(--text-secondary)]">
                {tr('背景音乐风格', 'Music')}
              </div>
              <textarea
                value={music}
                onChange={(e) => setMusic(e.target.value)}
                rows={3}
                placeholder={tr('背景配乐风格提示词', 'Music Prompt')}
                className="w-full rounded-xl border border-[var(--border)] bg-[var(--bg-input)] p-2.5 text-xs outline-none focus:border-[var(--accent)]"
              />
            </div>
          </div>
        )}

        <div className="flex items-center justify-between">
          <span className="font-mono text-xs text-[var(--text-muted)]">
            {visual.length} {tr('字', 'chars')}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="h-9 rounded-lg border border-[var(--border)] px-4 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              {tr('取消', 'Cancel')}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={async () => {
                setSaving(true)
                try {
                  await invokeAction('set_prompts', {
                    visual,
                    soundscape,
                    music,
                  })
                  onClose()
                } finally {
                  setSaving(false)
                }
              }}
              className="h-9 rounded-lg bg-[var(--accent)] px-5 text-xs font-semibold text-[var(--accent-fg)] hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
            >
              {saving ? tr('保存中...', 'Saving...') : tr('保存并应用', 'Apply')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export function CustomModelModal({
  open,
  state,
  onClose,
  initialRepoId = '',
}: {
  open: boolean
  state: AppState
  onClose: () => void
  initialRepoId?: string
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const pressedOutsideRef = useRef(false)

  const [repoId, setRepoId] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [modality, setModality] = useState('llm_vlm')
  const [filePattern, setFilePattern] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open) {
      if (initialRepoId) {
        setRepoId(initialRepoId)
      }
      if (!dlg.open) {
        dlg.showModal()
      }
    } else if (dlg.open) {
      dlg.close()
    }
  }, [open, initialRepoId])

  const isPointerOutside = (e: React.PointerEvent<HTMLDialogElement>) => {
    const dlg = dialogRef.current
    if (!dlg) return false
    const r = dlg.getBoundingClientRect()
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
  }

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: 'any' } as Record<string, string>)}
      aria-labelledby={titleId}
      onClose={onClose}
      onPointerDown={(e) => {
        pressedOutsideRef.current = isPointerOutside(e)
      }}
      onPointerUp={(e) => {
        if (pressedOutsideRef.current && isPointerOutside(e)) {
          pressedOutsideRef.current = false
          onClose()
        }
        pressedOutsideRef.current = false
      }}
      className="m-auto w-[min(92vw,460px)] max-w-none overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-2xl open:flex open:flex-col"
    >
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
        <h1 id={titleId} className="truncate text-sm font-bold text-[var(--text-primary)]">
          {tr('手动添加模型仓库', 'Add HuggingFace Repository')}
        </h1>
        <button
          type="button"
          aria-label={tr('关闭弹窗', 'Close dialog')}
          onClick={onClose}
          className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex flex-col gap-3.5 p-5">
        <div className="flex flex-col gap-1">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-[var(--text-secondary)]">
              {tr('仓库地址 (作者/仓库名 或链接)', 'Repo ID (owner/repo or URL)')}
            </span>
            {repoId && (
              <button
                type="button"
                onClick={() => {
                  setRepoId('')
                  setDisplayName('')
                  setFilePattern('')
                }}
                className="text-[11px] text-[var(--text-muted)] hover:text-[var(--accent)] cursor-pointer"
              >
                {tr('清空', 'Clear')}
              </button>
            )}
          </div>
          <input
            type="text"
            autoFocus
            value={repoId}
            onChange={(e) => setRepoId(e.target.value)}
            placeholder="unsloth/Qwen3-Coder-30B-A3B-GGUF"
            className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
          />
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-[11px] font-medium text-[var(--text-secondary)]">
            {tr('显示名称（选填）', 'Display Name (Optional)')}
          </span>
          <input
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder={tr('默认使用仓库名称', 'Defaults to repository name')}
            className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs outline-none focus:border-[var(--accent)]"
          />
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-[11px] font-medium text-[var(--text-secondary)]">
            {tr('模型类型', 'Model Type')}
          </span>
          <Select
            value={modality}
            onChange={setModality}
            options={[
              { value: 'llm_vlm', label: tr('对话 / 编程模型', 'LLM / Coding') },
              { value: 'image', label: tr('图像生成', 'Image Generation') },
              { value: 'video', label: tr('视频生成', 'Video Generation') },
              { value: 'audio', label: tr('音频生成（配音 / 音乐 / 音效）', 'Audio Generation') },
            ]}
          />
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-[11px] font-medium text-[var(--text-secondary)]">
            {tr('指定文件规则（选填，留空自动挑选）', 'File Pattern (Optional)')}
          </span>
          <input
            type="text"
            value={filePattern}
            onChange={(e) => setFilePattern(e.target.value)}
            placeholder="*Q4_K_M*.gguf"
            className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
          />
        </div>
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-5 py-3.5">
        <button
          type="button"
          onClick={onClose}
          className="h-9 rounded-lg border border-[var(--border)] px-4 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
        >
          {tr('取消', 'Cancel')}
        </button>
        <button
          type="button"
          disabled={!repoId.trim() || submitting}
          onClick={async () => {
            setSubmitting(true)
            try {
              await invokeAction('register_custom_model', {
                repo_id: repoId.trim(),
                display_name: displayName.trim(),
                modality,
                file_pattern: filePattern.trim(),
              })
              onClose()
            } finally {
              setSubmitting(false)
            }
          }}
          className="h-9 rounded-lg bg-[var(--accent)] px-5 text-xs font-semibold text-[var(--accent-fg)] hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
        >
          {submitting ? tr('添加中...', 'Adding...') : tr('确认添加', 'Add Model')}
        </button>
      </div>
    </dialog>
  )
}

export function QuantPickerModal({
  open,
  state,
  target,
  targetGpuLabel,
  onClose,
  onConfirm,
}: {
  open: boolean
  state: AppState
  target: {
    repo_id: string
    name: string
    modality: string
    suggested_pattern?: string
  } | null
  targetGpuLabel: string
  onClose: () => void
  onConfirm: (filePattern: string) => Promise<void>
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const pressedOutsideRef = useRef(false)

  const [loading, setLoading] = useState(false)
  const [options, setOptions] = useState<QuantOption[]>([])
  const [selectedPattern, setSelectedPattern] = useState('')
  const [customPattern, setCustomPattern] = useState('')
  const [showCustomInput, setShowCustomInput] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open) {
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [open])

  useEffect(() => {
    if (!open || !target?.repo_id) return
    let cancelled = false
    setLoading(true)
    setOptions([])
    setSelectedPattern(target.suggested_pattern || '')
    setCustomPattern('')
    setShowCustomInput(false)

    invokeAction<{ ok?: boolean; quant_options?: QuantOption[] }>('fetch_hf_model_detail', {
      repo_id: target.repo_id,
    })
      .then((res) => {
        if (cancelled) return
        const qopts = Array.isArray(res?.quant_options) ? res.quant_options : []
        setOptions(qopts)
        if (qopts.length > 0) {
          const sugClean = (target.suggested_pattern || '')
            .replace(/\*/g, '')
            .replace(/\.gguf$/i, '')
            .trim()
            .toUpperCase()
          const matched = sugClean
            ? qopts.find(
                (q) =>
                  q.file_pattern === target.suggested_pattern ||
                  q.quant.toUpperCase() === sugClean ||
                  q.quant.toUpperCase().includes(sugClean),
              )
            : null
          if (matched) {
            setSelectedPattern(matched.file_pattern)
          } else if (!target.suggested_pattern) {
            const rec = qopts.find((q) => q.recommended) || qopts[0]
            setSelectedPattern(rec.file_pattern)
          }
        }
      })
      .catch(() => {
        if (!cancelled) setOptions([])
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [open, target?.repo_id])

  const isPointerOutside = (e: React.PointerEvent<HTMLDialogElement>) => {
    const dlg = dialogRef.current
    if (!dlg) return false
    const r = dlg.getBoundingClientRect()
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
  }

  const pickBestGpuText = (opt: QuantOption): { text: string; tone: 'success' | 'accent' | 'warning' | 'neutral' } | null => {
    const matrix = opt.gpu_fit?.gpu_matrix
    if (!matrix || matrix.length === 0) return null
    const entry = matrix.find((g) => g.gpu === targetGpuLabel) || matrix.find((g) => g.status === 'recommended') || matrix[0]
    const shortGpu = entry.gpu.split(' ')[0]
    if (entry.status === 'recommended') return { text: `${shortGpu} ${tr('推荐', 'Best')}`, tone: 'success' }
    if (entry.status === 'compatible') return { text: `${shortGpu} ${tr('可跑', 'Fits')}`, tone: 'accent' }
    if (entry.status === 'tight') return { text: `${shortGpu} ${tr('紧凑', 'Tight')}`, tone: 'warning' }
    return { text: `${shortGpu} ${tr('显存不足', 'Low VRAM')}`, tone: 'neutral' }
  }

  const finalPattern = showCustomInput ? customPattern.trim() : selectedPattern

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: 'any' } as Record<string, string>)}
      aria-labelledby={titleId}
      onClose={onClose}
      onPointerDown={(e) => {
        pressedOutsideRef.current = isPointerOutside(e)
      }}
      onPointerUp={(e) => {
        if (pressedOutsideRef.current && isPointerOutside(e)) {
          pressedOutsideRef.current = false
          onClose()
        }
        pressedOutsideRef.current = false
      }}
      className="m-auto w-[min(94vw,540px)] max-w-none overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-2xl open:flex open:max-h-[82vh] open:flex-col"
    >
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
        <div className="min-w-0">
          <h1 id={titleId} className="truncate text-sm font-bold text-[var(--text-primary)]">
            {tr('选择量化版本', 'Select Quantization')}
          </h1>
          {target && (
            <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--text-muted)]">
              {target.repo_id}
            </div>
          )}
        </div>
        <button
          type="button"
          aria-label={tr('关闭弹窗', 'Close dialog')}
          onClick={onClose}
          className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        {loading ? (
          <div className="py-10 text-center text-xs text-[var(--text-muted)]">
            {tr('正在读取可用量化档位...', 'Loading available quantizations...')}
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {options.length === 0 && (
              <div className="rounded-xl bg-[var(--bg-subtle)] px-3.5 py-2.5 text-xs text-[var(--text-secondary)]">
                {tr(
                  '未读取到细分量化清单，可直接使用「自动匹配」添加（系统将根据当前显卡自动挑选合适版本）。',
                  'No preset quant list detected. You can use Auto-Select or enter a pattern manually.',
                )}
              </div>
            )}

            {options.map((opt) => {
              const active = !showCustomInput && selectedPattern === opt.file_pattern
              const fitTag = pickBestGpuText(opt)
              return (
                <button
                  key={opt.file_pattern}
                  type="button"
                  onClick={() => {
                    setShowCustomInput(false)
                    setSelectedPattern(opt.file_pattern)
                  }}
                  className={`flex w-full items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-colors cursor-pointer ${
                    active
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                      : 'border-[var(--border)] bg-[var(--bg-card)] hover:bg-[var(--bg-hover)]'
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[var(--text-primary)]">
                        {opt.quant}
                      </span>
                      <span className="text-[11px] text-[var(--text-secondary)]">
                        {tr(opt.tier_zh || '', opt.tier_en || '')}
                      </span>
                      {opt.recommended && (
                        <Badge tone="accent">{tr('推荐', 'Recommended')}</Badge>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-[var(--text-muted)]">
                      {opt.size_gb > 0 && (
                        <span className="font-mono">
                          {tr(`文件约 ${opt.size_gb.toFixed(1)} GB`, `${opt.size_gb.toFixed(1)} GB`)}
                        </span>
                      )}
                      {opt.shard_count > 1 && (
                        <span>{tr(`(${opt.shard_count} 个分片)`, `(${opt.shard_count} shards)`)}</span>
                      )}
                      {opt.est_vram_gb > 0 && (
                        <span>· {tr(`预计显存 ~${Math.round(opt.est_vram_gb)}G`, `~${Math.round(opt.est_vram_gb)}G VRAM`)}</span>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {fitTag && <Badge tone={fitTag.tone}>{fitTag.text}</Badge>}
                    {active && <Check className="h-4 w-4 text-[var(--accent)]" />}
                  </div>
                </button>
              )
            })}

            <button
              type="button"
              onClick={() => {
                setShowCustomInput(false)
                setSelectedPattern('')
              }}
              className={`flex w-full items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-colors cursor-pointer ${
                !showCustomInput && selectedPattern === ''
                  ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                  : 'border-[var(--border)] bg-[var(--bg-card)] hover:bg-[var(--bg-hover)]'
              }`}
            >
              <div>
                <div className="text-xs font-semibold text-[var(--text-primary)]">
                  {tr('自动优选版本（不固定文件）', 'Auto-select best fit')}
                </div>
                <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                  {tr('添加时由系统按当前显卡自动选择最平衡的量化文件', 'Automatically picks an optimal quantization when downloading')}
                </div>
              </div>
              {!showCustomInput && selectedPattern === '' && <Check className="h-4 w-4 shrink-0 text-[var(--accent)]" />}
            </button>

            <div className="pt-1">
              <button
                type="button"
                onClick={() => setShowCustomInput((v) => !v)}
                className="text-[11px] font-medium text-[var(--text-muted)] hover:text-[var(--accent)] cursor-pointer"
              >
                {showCustomInput
                  ? tr('收起手动规则', 'Hide custom pattern')
                  : tr('或手动指定文件匹配规则...', 'Or enter custom file pattern...')}
              </button>
              {showCustomInput && (
                <input
                  type="text"
                  value={customPattern}
                  onChange={(e) => setCustomPattern(e.target.value)}
                  placeholder="*Q4_K_M*.gguf"
                  className="mt-2 h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
                />
              )}
            </div>
          </div>
        )}
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-5 py-3.5">
        <button
          type="button"
          onClick={onClose}
          className="h-9 rounded-lg border border-[var(--border)] px-4 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
        >
          {tr('取消', 'Cancel')}
        </button>
        <button
          type="button"
          disabled={loading || submitting}
          onClick={async () => {
            setSubmitting(true)
            try {
              await onConfirm(finalPattern)
              onClose()
            } finally {
              setSubmitting(false)
            }
          }}
          className="h-9 rounded-lg bg-[var(--accent)] px-5 text-xs font-semibold text-[var(--accent-fg)] hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
        >
          {submitting ? tr('添加中...', 'Adding...') : tr('确认添加', 'Add Model')}
        </button>
      </div>
    </dialog>
  )
}

export function OnboardingModal({
  open,
  state,
  onClose,
}: {
  open: boolean
  state: AppState
  onClose: () => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const [closing, setClosing] = useState(false)

  const steps = [
    {
      num: '01',
      title: tr('算力与模型', 'Compute & Models'),
      desc: tr(
        '在左下角登录 Google 账号后，可在「算力与模型」连接 A100/G4/L4 云端实例并管理模型显存。',
        'Sign in via bottom-left account menu, connect A100/G4/L4 GPUs in Compute & Models, and manage VRAM.',
      ),
    },
    {
      num: '02',
      title: tr('研究与笔记', 'Research & Notes'),
      desc: tr(
        '在「设置 → 密钥与接口」配置 Google AI Studio API Key，可在「研究与笔记」运行深度调研与字幕提取。',
        'Configure Google AI Studio API Key in Settings -> Keys & API to run Deep Research and batch captions.',
      ),
    },
    {
      num: '03',
      title: tr('媒体创作与开源工具', 'Media Studio & Open Tools'),
      desc: tr(
        '在「媒体创作」按项目隔离管理图片与视频；在「开源工具」启动 ComfyUI、SD WebUI Forge、GPT-SoVITS 或 HuggingFace Spaces。',
        'Organize media by project in Media Studio, and launch ComfyUI, SD WebUI Forge, GPT-SoVITS, or HF Spaces in Open Tools.',
      ),
    },
    {
      num: '04',
      title: tr('AI 编程与本机网关', 'AI Coding & Local Gateway'),
      desc: tr(
        '在「AI 编程」连接本机模型网关进行多项目开发，底栏可随时启停网关并调整系统设置。',
        'Code with multi-project agents in AI Coding via Local API Gateway, and toggle gateway or settings from the bars.',
      ),
    },
  ]

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]">
      <div className="anim-dialog flex w-full max-w-xl flex-col gap-4 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-6 shadow-2xl">
        <div className="flex items-center justify-between">
          <div className="text-base font-bold text-[var(--text-primary)]">
            {tr('OmniHub 快速上手', 'OmniHub Quick Start')}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-col gap-2.5">
          {steps.map((s) => (
            <div
              key={s.num}
              className="flex items-start gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/50 p-3"
            >
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] font-mono text-[11px] font-bold text-white">
                {s.num}
              </span>
              <div>
                <div className="text-xs font-bold text-[var(--text-primary)]">{s.title}</div>
                <div className="mt-0.5 text-xs text-[var(--text-secondary)]">{s.desc}</div>
              </div>
            </div>
          ))}
        </div>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            disabled={closing}
            onClick={async () => {
              setClosing(true)
              try {
                await invokeAction('mark_onboarding_seen')
                onClose()
              } finally {
                setClosing(false)
              }
            }}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-5 text-xs font-semibold text-[var(--accent-fg)] disabled:opacity-50 cursor-pointer"
          >
            <Check className="h-3.5 w-3.5" />
            {closing ? tr('处理中...', 'Starting...') : tr('开始使用', 'Get Started')}
          </button>
        </div>
      </div>
    </div>
  )
}

export function CloseConfirmModal({ state }: { state: AppState }) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const cp = state.close_prompt
  const open = Boolean(cp?.open)
  const blocked = Boolean(cp?.blocked)
  const gpuItems = cp?.gpu_items || []
  const taskItems = cp?.task_items || []

  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const pressedOutsideRef = useRef(false)
  const titleId = useId()
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open && !dlg.open) {
      setBusy(false)
      dlg.showModal()
    } else if (!open && dlg.open) {
      dlg.close()
    }
  }, [open])

  const dismiss = () => {
    invokeAction('dismiss_close_prompt').catch(() => undefined)
  }

  const isPointerOutside = (e: React.PointerEvent<HTMLDialogElement>) => {
    const dlg = dialogRef.current
    if (!dlg) return false
    const r = dlg.getBoundingClientRect()
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
  }

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: 'any' } as Record<string, string>)}
      aria-labelledby={titleId}
      onClose={dismiss}
      onPointerDown={(e) => {
        pressedOutsideRef.current = isPointerOutside(e)
      }}
      onPointerUp={(e) => {
        if (pressedOutsideRef.current && isPointerOutside(e)) {
          pressedOutsideRef.current = false
          dismiss()
        }
        pressedOutsideRef.current = false
      }}
      className="m-auto w-[min(92vw,480px)] max-w-none overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-2xl"
    >
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
        <div className="flex items-center gap-2">
          {blocked ? (
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--warning-soft)] text-[var(--warning)]">
              <AlertTriangle className="h-4 w-4" />
            </span>
          ) : (
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent)]">
              <Power className="h-4 w-4" />
            </span>
          )}
          <h1 id={titleId} className="text-sm font-bold text-[var(--text-primary)]">
            {blocked
              ? tr('检测到任务或 GPU 仍在运行', 'Active Tasks or GPU Detected')
              : tr('退出 OmniHub', 'Close OmniHub')}
          </h1>
        </div>
        <button
          type="button"
          aria-label={tr('取消', 'Cancel')}
          onClick={dismiss}
          className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex flex-col gap-3 p-5">
        <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
          {blocked
            ? tr(
                '当前仍有以下任务在执行或 GPU 实例处于连接状态，请先终止任务并断开/释放 GPU 连接后再关闭程序：',
                'The following tasks or GPU connections are still active. Please stop all tasks and disconnect/release your GPU before closing:',
              )
            : tr(
                '可最小化到系统托盘后台运行，或直接退出程序。',
                'Minimize to system tray or quit OmniHub.',
              )}
        </p>

        {blocked && (
          <div className="flex max-h-56 flex-col gap-2 overflow-y-auto rounded-xl border border-[var(--warning)]/35 bg-[var(--warning-soft)]/50 p-3">
            {gpuItems.map((item, idx) => (
              <div key={`g-${idx}`} className="flex items-start gap-2 text-xs text-[var(--text-primary)]">
                <Cpu className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--warning)]" />
                <span>{item}</span>
              </div>
            ))}
            {taskItems.map((item, idx) => (
              <div key={`t-${idx}`} className="flex items-start gap-2 text-xs text-[var(--text-primary)]">
                <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] bg-[var(--bg-subtle)]/35 px-5 py-3">
        {blocked ? (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                setBusy(true)
                try {
                  await invokeAction('minimize_app_window')
                } finally {
                  setBusy(false)
                }
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer disabled:opacity-50"
            >
              <Minus className="h-3.5 w-3.5" />
              {tr('最小化到托盘', 'Minimize to Tray')}
            </button>
            <button
              type="button"
              onClick={dismiss}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              {tr('返回处理', 'Back to App')}
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={dismiss}
              className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              {tr('取消', 'Cancel')}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                setBusy(true)
                try {
                  await invokeAction('minimize_app_window')
                } finally {
                  setBusy(false)
                }
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3.5 text-xs font-semibold text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer disabled:opacity-50"
            >
              <Minus className="h-3.5 w-3.5" />
              {tr('最小化到托盘', 'Minimize to Tray')}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                setBusy(true)
                try {
                  await invokeAction('confirm_app_close')
                } finally {
                  setBusy(false)
                }
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--danger)] px-4 text-xs font-semibold text-white hover:opacity-90 cursor-pointer disabled:opacity-50"
            >
              <Power className="h-3.5 w-3.5" />
              {tr('退出', 'Exit')}
            </button>
          </>
        )}
      </div>
    </dialog>
  )
}
