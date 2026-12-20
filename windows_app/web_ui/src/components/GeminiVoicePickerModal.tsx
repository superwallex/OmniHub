import { createTr } from '../i18n'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AudioLines,
  BookmarkPlus,
  Check,
  ExternalLink,
  Loader2,
  Play,
  Search,
  Settings,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import { invokeAction } from '../api'
import type { GeminiCustomVoice, GeminiTtsModel, GeminiTtsVoice, SettingsTabId } from '../types'

const DEFAULT_SAMPLE_ZH = '您好！我们推出了一项新功能，它支持我用自然、真人般的声音大声朗读这些内容。'
const DEFAULT_SAMPLE_EN =
  'Hello! We just launched a new feature that lets me read your script aloud in a natural, lifelike voice.'

// Soft low-saturation pastel gradients keyed by voice id (matches Flow visual warmth without harsh neon)
const BADGE_PALETTES = [
  'from-rose-200 to-amber-100 text-rose-900',
  'from-amber-200 to-yellow-100 text-amber-900',
  'from-sky-200 to-indigo-100 text-sky-900',
  'from-emerald-200 to-teal-100 text-emerald-900',
  'from-violet-200 to-fuchsia-100 text-violet-900',
  'from-orange-200 to-rose-100 text-orange-900',
  'from-cyan-200 to-sky-100 text-cyan-900',
  'from-indigo-200 to-purple-100 text-indigo-900',
  'from-teal-200 to-lime-100 text-teal-900',
  'from-pink-200 to-violet-100 text-pink-900',
]

function hashVoiceIndex(seed: string): number {
  let h = 0
  for (let i = 0; i < seed.length; i += 1) {
    h = (h * 31 + seed.charCodeAt(i)) >>> 0
  }
  return h % BADGE_PALETTES.length
}

function voiceBadgeClasses(seed: string): string {
  return BADGE_PALETTES[hashVoiceIndex(seed)]
}

function genderLabel(gender: GeminiTtsVoice['gender'], tr: ReturnType<typeof createTr>): string {
  if (gender === 'female') return tr('女声', 'Female')
  if (gender === 'male') return tr('男声', 'Male')
  if (gender === 'ungendered') return tr('中性', 'Ungendered')
  return ''
}

function formatVoiceSubtitle(voice: GeminiTtsVoice | undefined, tr: ReturnType<typeof createTr>, lang: string): string {
  if (!voice) return ''
  const g = genderLabel(voice.gender, tr)
  const trait = (voice.trait_zh || voice.trait_en) ? tr(voice.trait_zh || '', voice.trait_en || '') : ''
  const pitch = (voice.pitch_zh || voice.pitch_en) ? tr(voice.pitch_zh || '', voice.pitch_en || '') : ''
  const parts = [g, trait, pitch].filter(Boolean)
  if (parts.length > 0) return parts.join(lang === 'zh' ? ' · ' : ', ')
  return (voice.label_zh || voice.label_en) ? tr(voice.label_zh || '', voice.label_en || '') : ''
}

export function GeminiVoicePickerModal({
  open,
  onClose,
  voices,
  customVoices,
  models = [],
  selectedModelId = 'gemini-3.8-flash-tts',
  onChangeModel,
  selectedBaseVoice,
  selectedCustomVoiceId,
  initialStyleInstruct,
  apiKeyConfigured,
  language,
  onApply,
  onOpenSettings,
}: {
  open: boolean
  onClose: () => void
  voices: GeminiTtsVoice[]
  customVoices: GeminiCustomVoice[]
  models?: GeminiTtsModel[]
  selectedModelId?: string
  onChangeModel?: (modelId: string) => void
  selectedBaseVoice: string
  selectedCustomVoiceId: string
  initialStyleInstruct: string
  apiKeyConfigured: boolean
  language: string
  onApply: (payload: { baseVoice: string; styleInstruct: string; customVoiceId: string }) => void
  onOpenSettings?: (tab: SettingsTabId) => void
}) {
  const tr = createTr(language)

  const [searchQuery, setSearchQuery] = useState('')
  const [filterTab, setFilterTab] = useState<'all' | 'custom' | 'female' | 'male'>('all')
  const [draftBaseVoice, setDraftBaseVoice] = useState(selectedBaseVoice || 'Kore')
  const [draftCustomId, setDraftCustomId] = useState(selectedCustomVoiceId || '')
  const [draftStyle, setDraftStyle] = useState(initialStyleInstruct || '')
  const [sampleText, setSampleText] = useState(tr(DEFAULT_SAMPLE_ZH, DEFAULT_SAMPLE_EN))

  const [saveFormOpen, setSaveFormOpen] = useState(false)
  const [saveFormForCloud, setSaveFormForCloud] = useState(false)
  const [saveNameDraft, setSaveNameDraft] = useState('')
  const [saveBusy, setSaveBusy] = useState(false)
  const [cloudBusy, setCloudBusy] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saveHint, setSaveHint] = useState('')

  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewPlaying, setPreviewPlaying] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [lastPreviewMode, setLastPreviewMode] = useState('')
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const previewCacheRef = useRef<Map<string, string>>(new Map())

  const stopAudio = () => {
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.currentTime = 0
      audioRef.current = null
    }
    setPreviewPlaying(false)
  }

  useEffect(() => {
    if (!open) {
      stopAudio()
      return
    }
    setDraftBaseVoice(selectedBaseVoice || 'Kore')
    setDraftCustomId(selectedCustomVoiceId || '')
    setDraftStyle(initialStyleInstruct || '')
    setSearchQuery('')
    setFilterTab('all')
    setSaveFormOpen(false)
    setSaveFormForCloud(false)
    setSaveNameDraft('')
    setSaveError('')
    setSaveHint('')
    setPreviewError('')
    setLastPreviewMode('')
  }, [open, selectedBaseVoice, selectedCustomVoiceId, initialStyleInstruct])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  useEffect(() => {
    return () => stopAudio()
  }, [])

  const q = searchQuery.trim().toLowerCase()

  const filteredCustomVoices = useMemo(() => {
    if (filterTab === 'female' || filterTab === 'male') return []
    if (!q) return customVoices
    return customVoices.filter((cv) =>
      `${cv.name} ${cv.base_voice} ${cv.style_instruct}`.toLowerCase().includes(q),
    )
  }, [customVoices, filterTab, q])

  const filteredOfficialVoices = useMemo(() => {
    if (filterTab === 'custom') return []
    return voices.filter((v) => {
      if (filterTab === 'female' && v.gender !== 'female') return false
      if (filterTab === 'male' && v.gender !== 'male') return false
      if (!q) return true
      return `${v.id} ${v.label_zh} ${v.label_en} ${v.trait_zh || ''} ${v.trait_en || ''} ${v.pitch_zh || ''} ${v.pitch_en || ''}`
        .toLowerCase()
        .includes(q)
    })
  }, [voices, filterTab, q])

  const activeCustomPreset = useMemo(
    () => (draftCustomId ? customVoices.find((c) => c.id === draftCustomId) || null : null),
    [customVoices, draftCustomId],
  )
  const activeVoiceSpec = useMemo(
    () => voices.find((v) => v.id === draftBaseVoice) || voices[0],
    [voices, draftBaseVoice],
  )

  const isCustomDirty = Boolean(
    activeCustomPreset &&
      (activeCustomPreset.base_voice !== draftBaseVoice ||
        activeCustomPreset.style_instruct.trim() !== draftStyle.trim()),
  )

  if (!open) return null

  const playDataUrl = (url: string) => {
    stopAudio()
    const audio = new Audio(url)
    audioRef.current = audio
    audio.onended = () => setPreviewPlaying(false)
    audio.onerror = () => {
      setPreviewPlaying(false)
      setPreviewError(tr('音频播放失败', 'Failed to play preview audio'))
    }
    setPreviewPlaying(true)
    audio.play().catch(() => {
      setPreviewPlaying(false)
      setPreviewError(tr('音频播放被拦截，请重试', 'Playback was blocked, please retry'))
    })
  }

  const handleTogglePreview = async () => {
    if (previewPlaying) {
      stopAudio()
      return
    }
    if (!apiKeyConfigured) {
      setPreviewError(tr('请先填写 Gemini API Key 后再试听', 'Configure your Gemini API Key to preview'))
      return
    }
    const textToRead = (sampleText || '').trim() || tr(DEFAULT_SAMPLE_ZH, DEFAULT_SAMPLE_EN)
    const styleToUse = draftStyle.trim()
    const activeModelId = (selectedModelId || 'gemini-3.8-flash-tts').trim()
    const activeCloudVid = activeCustomPreset?.cloud_voice_id || ''
    const effectiveVoiceKey =
      activeModelId.startsWith('gemini-3.8-') && activeCloudVid ? activeCloudVid : draftBaseVoice
    const cacheKey = `v3||${activeModelId}||${effectiveVoiceKey}||${styleToUse}||${textToRead}`
    const cached = previewCacheRef.current.get(cacheKey)
    setPreviewError('')
    setLastPreviewMode('')
    if (cached) {
      playDataUrl(cached)
      if (activeModelId.startsWith('gemini-3.8-') && activeCloudVid) {
        setLastPreviewMode('cloud_voice')
      }
      return
    }
    setPreviewBusy(true)
    try {
      const resp = await invokeAction<{
        ok?: boolean
        audio_data_url?: string
        error?: string
        style_mode_used?: string
      }>('preview_gemini_tts', {
        model_id: activeModelId,
        voice_name: draftBaseVoice,
        cloud_voice_id: activeCloudVid,
        text: textToRead,
        style_instruct: styleToUse,
      })
      if (resp?.ok && resp.audio_data_url) {
        previewCacheRef.current.set(cacheKey, resp.audio_data_url)
        setLastPreviewMode(resp.style_mode_used || '')
        playDataUrl(resp.audio_data_url)
      } else {
        setLastPreviewMode(resp?.style_mode_used || '')
        setPreviewError(resp?.error || tr('试听生成失败', 'Preview failed'))
      }
    } catch {
      setPreviewError(tr('试听请求失败，请检查网络', 'Preview request failed'))
    } finally {
      setPreviewBusy(false)
    }
  }

  const runCloudVoiceDesign = async (name: string, targetPresetId: string) => {
    if (!apiKeyConfigured) {
      setSaveError(tr('请先在设置中填写 Gemini API Key', 'Configure your Gemini API Key first'))
      return
    }
    const cleanStyle = draftStyle.trim()
    if (cleanStyle.length < 4) {
      setSaveError(
        tr('请先填写不少于 4 个字的自定义演绎风格描述', 'Enter a style description (at least 4 characters)'),
      )
      return
    }
    setCloudBusy(true)
    setSaveError('')
    setSaveHint('')
    try {
      const resp = await invokeAction<{
        ok?: boolean
        message?: string
        preset?: GeminiCustomVoice | null
        sample_audio_data_url?: string
      }>('design_gemini_cloud_voice', {
        name,
        base_voice: draftBaseVoice,
        style_instruct: cleanStyle,
        preset_id: targetPresetId,
        model_id: selectedModelId || 'gemini-3.8-flash-tts',
      })
      if (resp?.ok && resp.preset) {
        setDraftCustomId(resp.preset.id)
        setSaveFormOpen(false)
        setSaveFormForCloud(false)
        setSaveNameDraft('')
        setSaveHint(resp.message || tr('已生成并绑定云端专属音色', 'Cloud voice created and bound'))
        setLastPreviewMode('cloud_voice')
        if (resp.sample_audio_data_url) {
          playDataUrl(resp.sample_audio_data_url)
        }
      } else {
        setSaveError(resp?.message || tr('云端重塑音色失败', 'Cloud voice design failed'))
      }
    } catch {
      setSaveError(tr('云端重塑请求失败，请检查网络', 'Cloud voice request failed'))
    } finally {
      setCloudBusy(false)
    }
  }

  const handleSaveNewPreset = async () => {
    const name = saveNameDraft.trim()
    if (!name) {
      setSaveError(tr('请输入预设名称', 'Please enter a preset name'))
      return
    }
    if (saveFormForCloud) {
      await runCloudVoiceDesign(name, '')
      return
    }
    setSaveBusy(true)
    setSaveError('')
    setSaveHint('')
    try {
      const resp = await invokeAction<{
        ok?: boolean
        message?: string
        preset?: GeminiCustomVoice | null
      }>('save_gemini_custom_voice', {
        name,
        base_voice: draftBaseVoice,
        style_instruct: draftStyle.trim(),
      })
      if (resp?.ok && resp.preset) {
        setDraftCustomId(resp.preset.id)
        setSaveFormOpen(false)
        setSaveNameDraft('')
        setSaveHint(tr('已保存为自定义音色', 'Saved as custom voice'))
      } else {
        setSaveError(resp?.message || tr('保存失败', 'Failed to save'))
      }
    } finally {
      setSaveBusy(false)
    }
  }

  const handleUpdateCurrentPreset = async () => {
    if (!activeCustomPreset) return
    setSaveBusy(true)
    setSaveError('')
    setSaveHint('')
    try {
      const resp = await invokeAction<{ ok?: boolean; message?: string }>(
        'save_gemini_custom_voice',
        {
          preset_id: activeCustomPreset.id,
          name: activeCustomPreset.name,
          base_voice: draftBaseVoice,
          style_instruct: draftStyle.trim(),
        },
      )
      if (resp?.ok) {
        setSaveHint(tr('已更新当前预设', 'Preset updated'))
      } else {
        setSaveError(resp?.message || tr('更新失败', 'Failed to update'))
      }
    } finally {
      setSaveBusy(false)
    }
  }

  const handleDeletePreset = async (presetId: string) => {
    const resp = await invokeAction<{ ok?: boolean }>('delete_gemini_custom_voice', {
      preset_id: presetId,
    })
    if (resp?.ok && draftCustomId === presetId) {
      setDraftCustomId('')
    }
  }

  const displayName = activeCustomPreset ? activeCustomPreset.name : draftBaseVoice
  const displayPaletteSeed = activeCustomPreset ? activeCustomPreset.name : draftBaseVoice

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex h-[min(640px,88vh)] w-full max-w-[780px] flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] shadow-2xl"
      >
        {/* Top Search & Filter Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-3">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={tr('搜索音色名称、性别或风格特点…', 'Search voices by name, gender, or trait…')}
              className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] pl-8 pr-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
          </div>

          <div className="flex items-center gap-0.5 rounded-lg bg-[var(--seg-bg)] p-0.5 text-[11px]">
            {(
              [
                ['all', tr(`全部 (${voices.length})`, `All (${voices.length})`)],
                ['custom', tr(`自定义 (${customVoices.length})`, `Custom (${customVoices.length})`)],
                ['female', tr('女声', 'Female')],
                ['male', tr('男声', 'Male')],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setFilterTab(id)}
                className={`rounded-md px-2.5 py-1 transition-colors cursor-pointer ${
                  filterTab === id
                    ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={onClose}
            title={tr('关闭', 'Close')}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Main 2-Column Flow Layout */}
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left Voice List */}
          <div className="flex w-[276px] shrink-0 flex-col overflow-y-auto border-r border-[var(--border)] p-2">
            {filteredCustomVoices.length > 0 && (
              <div className="mb-2 flex flex-col gap-0.5 border-b border-[var(--border)] pb-2">
                <div className="px-2 py-1 text-[10.5px] font-semibold text-[var(--text-muted)]">
                  {tr('自定义音色预设', 'Custom Presets')}
                </div>
                {filteredCustomVoices.map((cv) => {
                  const selected = draftCustomId === cv.id
                  const summary = cv.style_instruct.trim()
                    ? `${cv.base_voice} · ${cv.style_instruct.trim()}`
                    : tr(`基于 ${cv.base_voice}`, `Based on ${cv.base_voice}`)
                  return (
                    <div
                      key={cv.id}
                      onClick={() => {
                        stopAudio()
                        setDraftCustomId(cv.id)
                        setDraftBaseVoice(cv.base_voice)
                        setDraftStyle(cv.style_instruct)
                        setSaveHint('')
                        setSaveError('')
                        setPreviewError('')
                        setLastPreviewMode('')
                      }}
                      className={`group flex items-center gap-2.5 rounded-xl px-2 py-2 transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[var(--bg-hover)] ring-1 ring-[var(--border-strong)]'
                          : 'hover:bg-[var(--bg-hover)]/70'
                      }`}
                    >
                      <div
                        className={`relative flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${voiceBadgeClasses(cv.name)}`}
                      >
                        <AudioLines className="h-4 w-4" />
                        <span className="absolute -bottom-0.5 -right-0.5 flex h-4 w-4 items-center justify-center rounded-full border border-[var(--bg-card)] bg-[var(--bg-card)] text-[var(--text-secondary)] shadow-xs">
                          <Settings className="h-2.5 w-2.5" />
                        </span>
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-[12.5px] font-semibold text-[var(--text-primary)]">
                            {cv.name}
                          </span>
                          {cv.cloud_voice_id && (
                            <span className="shrink-0 rounded-full bg-[var(--accent-soft)] px-1.5 py-0.2 text-[9.5px] font-semibold text-[var(--accent)]">
                              {tr('云端', 'Cloud')}
                            </span>
                          )}
                        </div>
                        <div className="truncate text-[11px] text-[var(--text-muted)]">
                          {summary}
                        </div>
                      </div>
                      <button
                        type="button"
                        title={tr('删除此预设', 'Delete preset')}
                        onClick={(e) => {
                          e.stopPropagation()
                          void handleDeletePreset(cv.id)
                        }}
                        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] opacity-0 hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] group-hover:opacity-100 cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )
                })}
              </div>
            )}

            {filterTab !== 'custom' && (
              <div className="flex flex-col gap-0.5">
                {filteredCustomVoices.length > 0 && (
                  <div className="px-2 py-1 text-[10.5px] font-semibold text-[var(--text-muted)]">
                    {tr('官方预置音色', 'Official Voices')}
                  </div>
                )}
                {filteredOfficialVoices.map((v) => {
                  const selected = !draftCustomId && draftBaseVoice === v.id
                  return (
                    <button
                      key={v.id}
                      type="button"
                      onClick={() => {
                        stopAudio()
                        setDraftCustomId('')
                        setDraftBaseVoice(v.id)
                        setSaveHint('')
                        setSaveError('')
                        setPreviewError('')
                        setLastPreviewMode('')
                      }}
                      className={`flex w-full items-center gap-2.5 rounded-xl px-2 py-1.5 text-left transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[var(--bg-hover)] ring-1 ring-[var(--border-strong)]'
                          : 'hover:bg-[var(--bg-hover)]/70'
                      }`}
                    >
                      <div
                        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${voiceBadgeClasses(v.id)}`}
                      >
                        <AudioLines className="h-4 w-4" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12.5px] font-semibold text-[var(--text-primary)]">
                          {v.id}
                        </div>
                        <div className="truncate text-[11px] text-[var(--text-muted)]">
                          {formatVoiceSubtitle(v, tr, language)}
                        </div>
                      </div>
                    </button>
                  )
                })}
              </div>
            )}

            {filteredCustomVoices.length === 0 && filteredOfficialVoices.length === 0 && (
              <div className="flex flex-1 flex-col items-center justify-center px-4 py-10 text-center text-xs text-[var(--text-muted)]">
                {filterTab === 'custom' && !q
                  ? tr(
                      '暂无自定义音色预设，可在右侧编辑演绎风格后点击「保存为自定义音色」。',
                      'No custom presets yet. Edit a style on the right and click Save Preset.',
                    )
                  : tr('没有找到匹配的音色', 'No matching voices')}
              </div>
            )}
          </div>

          {/* Right Preview & Style Panel */}
          <div className="flex min-w-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
            {/* Soft Gradient Preview Card */}
            <div
              className={`relative flex h-32 shrink-0 flex-col items-center justify-center overflow-hidden rounded-2xl bg-gradient-to-br px-4 ${voiceBadgeClasses(displayPaletteSeed)}`}
            >
              <div className="absolute left-3.5 top-3 flex max-w-[56%] items-center gap-1.5">
                <span className="truncate text-xs font-bold">{displayName}</span>
                {activeCustomPreset && (
                  <span className="shrink-0 rounded-full bg-white/60 px-2 py-0.5 text-[10px] font-semibold backdrop-blur-xs">
                    {activeCustomPreset.base_voice}
                  </span>
                )}
              </div>
              {models.length > 0 && onChangeModel && (
                <select
                  aria-label={tr('语音模型', 'Speech Model')}
                  value={selectedModelId || 'gemini-3.8-flash-tts'}
                  onChange={(e) => {
                    stopAudio()
                    setPreviewError('')
                    onChangeModel(e.target.value)
                  }}
                  className="absolute right-3 top-2.5 max-w-[42%] truncate rounded-full border border-black/10 bg-white/75 px-2.5 py-0.5 text-[10.5px] font-medium text-neutral-800 outline-none backdrop-blur-xs hover:bg-white cursor-pointer"
                >
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {tr(m.label_zh || '', m.label_en || '')}
                    </option>
                  ))}
                </select>
              )}
              {activeVoiceSpec && (
                <div className="absolute bottom-2.5 left-3.5 text-[10.5px] font-medium opacity-80">
                  {formatVoiceSubtitle(activeVoiceSpec, tr, language)}
                </div>
              )}

              <button
                type="button"
                disabled={previewBusy}
                onClick={handleTogglePreview}
                className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white/80 px-4 text-xs font-semibold text-neutral-900 shadow-xs backdrop-blur-xs transition hover:bg-white disabled:opacity-70 cursor-pointer"
              >
                {previewBusy ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : previewPlaying ? (
                  <Square className="h-3 w-3 fill-current" />
                ) : (
                  <Play className="h-3.5 w-3.5 fill-current" />
                )}
                <span>
                  {previewBusy
                    ? tr('正在合成试听…', 'Loading…')
                    : previewPlaying
                      ? tr('停止试听', 'Stop')
                      : tr('预览', 'Preview')}
                </span>
              </button>
            </div>

            {previewError && (
              <div className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] px-3 py-2 text-[11px] text-[var(--danger)]">
                <span className="min-w-0 flex-1 break-words">{previewError}</span>
                {!apiKeyConfigured && onOpenSettings ? (
                  <button
                    type="button"
                    onClick={() => {
                      onClose()
                      onOpenSettings('keys_tools')
                    }}
                    className="shrink-0 font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                  >
                    {tr('去填写 →', 'Set Key →')}
                  </button>
                ) : (
                  /额度|余额|配额|quota|credit|depleted|limit/i.test(previewError) && (
                    <button
                      type="button"
                      onClick={() =>
                        invokeAction('open_url', { url: 'https://aistudio.google.com/billing' })
                      }
                      className="inline-flex shrink-0 items-center gap-0.5 font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      <span>{tr('配额与账单', 'Quota & Billing')}</span>
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  )
                )}
              </div>
            )}

            {lastPreviewMode === 'plain_fallback' && !previewError && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] px-3 py-1.5 text-[11px] text-[var(--text-secondary)]">
                {tr(
                  '当前 3.8 接口未支持该纯文本风格参数，已按原声试听；建议点击下方「云端重塑音色」或切换 Gemini 3.1 / 2.5 Pro。',
                  'This 3.8 endpoint fell back to plain voice; try Cloud Remix below or switch to Gemini 3.1 / 2.5 Pro.',
                )}
              </div>
            )}
            {lastPreviewMode === 'cloud_voice' && !previewError && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--accent-soft)]/50 px-3 py-1 text-[11px] font-medium text-[var(--accent)]">
                {tr('云端专属音色已生效', 'Cloud custom voice active')}
              </div>
            )}

            {/* Sample Script Input (up to 240 chars, aligned with backend) */}
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/70 p-3">
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-[11.5px] font-semibold text-[var(--text-primary)]">
                  {tr('对话示例', 'Sample Dialogue')}
                </span>
                <span className="font-mono text-[10.5px] text-[var(--text-muted)]">
                  {sampleText.length} / 240
                </span>
              </div>
              <textarea
                rows={3}
                maxLength={240}
                value={sampleText}
                onChange={(e) => setSampleText(e.target.value)}
                placeholder={tr(DEFAULT_SAMPLE_ZH, DEFAULT_SAMPLE_EN)}
                className="w-full resize-none bg-transparent text-xs leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
              />
              {((models.find((m) => m.id === selectedModelId)?.supports_speech_metadata) ||
                (selectedModelId || '').startsWith('gemini-3.8-')) && (
                <div className="mt-1.5 text-[10.5px] text-[var(--text-muted)]">
                  {tr(
                    '支持在台词中插入 <short pause>、<laugh>、<sigh> 控制停顿与情绪',
                    'Supports inline cues like <short pause>, <laugh>, <sigh> in your script',
                  )}
                </div>
              )}
            </div>

            {/* Spacious Custom Delivery Style Box */}
            <div className="flex min-h-[136px] flex-1 flex-col rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/70 p-3 focus-within:border-[var(--accent)]">
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <span className="text-[11.5px] font-semibold text-[var(--text-primary)]">
                  {tr('自定义演绎风格', 'Delivery Style')}
                </span>
                <span className="font-mono text-[10.5px] text-[var(--text-muted)]">
                  {draftStyle.length} / 2000
                </span>
              </div>
              <textarea
                maxLength={2000}
                value={draftStyle}
                onChange={(e) => {
                  setDraftStyle(e.target.value)
                  if (saveHint) setSaveHint('')
                }}
                placeholder={tr(
                  '请描述语音演绎风格，例如：低沉克制的纪录片男声，语速偏慢，关键信息处略作停顿，结尾柔和收尾…',
                  'Describe tone, pacing, warmth, pauses, or narrative delivery…',
                )}
                className="min-h-[88px] w-full flex-1 resize-none bg-transparent text-xs leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
              />
            </div>

            {/* Inline Save Preset Input */}
            {saveFormOpen && (
              <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-input)] p-2">
                <input
                  type="text"
                  autoFocus
                  maxLength={48}
                  value={saveNameDraft}
                  onChange={(e) => {
                    setSaveNameDraft(e.target.value)
                    if (saveError) setSaveError('')
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      void handleSaveNewPreset()
                    }
                  }}
                  placeholder={
                    saveFormForCloud
                      ? tr(`云端音色名称，如 A-Rocky-${draftBaseVoice}`, `Cloud voice name, e.g. My-${draftBaseVoice}`)
                      : tr(`预设名称，如 A-Rocky-"${draftBaseVoice}"`, `Preset name, e.g. My-${draftBaseVoice}`)
                  }
                  className="h-7 min-w-0 flex-1 bg-transparent px-1.5 text-xs text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
                />
                <button
                  type="button"
                  onClick={() => {
                    setSaveFormOpen(false)
                    setSaveFormForCloud(false)
                    setSaveError('')
                  }}
                  className="h-7 rounded-lg px-2 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  {tr('取消', 'Cancel')}
                </button>
                <button
                  type="button"
                  disabled={saveBusy || cloudBusy}
                  onClick={() => void handleSaveNewPreset()}
                  className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--bg-card)] px-2.5 text-xs font-semibold text-[var(--text-primary)] shadow-xs ring-1 ring-[var(--border-strong)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                >
                  {cloudBusy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
                  ) : (
                    <Check className="h-3.5 w-3.5 text-[var(--accent)]" />
                  )}
                  <span>
                    {saveFormForCloud
                      ? tr('生成并保存', 'Create & Save')
                      : tr('保存', 'Save')}
                  </span>
                </button>
              </div>
            )}

            {saveError ? (
              <div className="flex flex-col gap-1.5">
                <div className="rounded-lg border border-[var(--danger)]/30 bg-[var(--danger-soft)] px-2.5 py-2 text-[11px] leading-relaxed whitespace-pre-wrap break-words text-[var(--danger)]">
                  {saveError}
                </div>
                {/403|permission|verify|验证|拒绝|白名单/i.test(saveError) && (
                  <div className="flex flex-wrap items-center gap-3 px-0.5 text-[11px]">
                    <button
                      type="button"
                      onClick={() =>
                        invokeAction('open_url', { url: 'https://aistudio.google.com/verify-account' })
                      }
                      className="inline-flex shrink-0 items-center gap-0.5 font-medium text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      <span>{tr('前往 AI Studio 账号验证', 'Verify AI Studio Account')}</span>
                      <ExternalLink className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        invokeAction('open_url', { url: 'https://aistudio.google.com/apikey' })
                      }
                      className="inline-flex shrink-0 items-center gap-0.5 font-medium text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      <span>{tr('查看 API 密钥与项目', 'Check API Keys & Project')}</span>
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  </div>
                )}
              </div>
            ) : saveHint ? (
              <div className="text-[11px] text-[var(--accent)]">{saveHint}</div>
            ) : null}

            {/* Footer Actions (single high-saturation primary CTA) */}
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="flex flex-wrap items-center gap-1.5">
                {!saveFormOpen && (
                  <button
                    type="button"
                    disabled={cloudBusy}
                    onClick={() => {
                      setSaveFormForCloud(false)
                      setSaveNameDraft(
                        activeCustomPreset ? `${activeCustomPreset.name} 副本` : `${draftBaseVoice} 预设`,
                      )
                      setSaveFormOpen(true)
                      setSaveError('')
                      setSaveHint('')
                    }}
                    className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                  >
                    <BookmarkPlus className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                    <span>{tr('保存为自定义音色', 'Save Preset')}</span>
                  </button>
                )}
                {!saveFormOpen && (
                  <button
                    type="button"
                    disabled={cloudBusy || saveBusy}
                    onClick={() => {
                      if (activeCustomPreset) {
                        void runCloudVoiceDesign(activeCustomPreset.name, activeCustomPreset.id)
                      } else {
                        setSaveFormForCloud(true)
                        setSaveNameDraft(`${draftBaseVoice}-Cloud`)
                        setSaveFormOpen(true)
                        setSaveError('')
                        setSaveHint('')
                      }
                    }}
                    className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                  >
                    {cloudBusy ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
                    )}
                    <span>
                      {activeCustomPreset?.cloud_voice_id
                        ? tr('重新生成云端音色', 'Regenerate Cloud Voice')
                        : tr('云端重塑音色', 'Cloud Remix')}
                    </span>
                  </button>
                )}
                {isCustomDirty && activeCustomPreset && (
                  <button
                    type="button"
                    disabled={saveBusy || cloudBusy}
                    onClick={() => void handleUpdateCurrentPreset()}
                    className="inline-flex h-9 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                  >
                    <span>{tr('更新当前预设', 'Update Preset')}</span>
                  </button>
                )}
              </div>

              <button
                type="button"
                onClick={() => {
                  stopAudio()
                  onApply({
                    baseVoice: draftBaseVoice,
                    styleInstruct: draftStyle,
                    customVoiceId: activeCustomPreset ? activeCustomPreset.id : '',
                  })
                  onClose()
                }}
                className="inline-flex h-9 items-center justify-center rounded-xl bg-[var(--accent)] px-5 text-xs font-semibold text-white shadow-xs transition hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                {tr('应用此音色', 'Apply Voice')}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
