import { createTr } from '../i18n'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AudioLines,
  BookmarkPlus,
  ChevronDown,
  ChevronRight,
  Loader2,
  Music,
  Play,
  Search,
  Square,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { invokeAction } from '../api'
import type { CloneVoicePreset, LocalMediaItem } from '../types'

type FilterTab = 'all' | 'saved' | 'library'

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
  return BADGE_PALETTES[hashVoiceIndex(seed || 'voice')]
}

function stripExt(name: string): string {
  return name.replace(/\.[^.]+$/, '')
}

function formatShortDate(ts: number): string {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  const hh = String(d.getHours()).padStart(2, '0')
  const min = String(d.getMinutes()).padStart(2, '0')
  return `${mm}-${dd} ${hh}:${min}`
}

interface DraftAudio {
  path: string
  filename: string
  url: string
}

interface CloneVoicePickerModalProps {
  open: boolean
  onClose: () => void
  presets: CloneVoicePreset[]
  activePresetId: string
  mediaItems: LocalMediaItem[]
  initialDraftAudio?: DraftAudio | null
  language?: string
  onApplied?: (preset: CloneVoicePreset) => void
}

export const CloneVoicePickerModal: React.FC<CloneVoicePickerModalProps> = ({
  open,
  onClose,
  presets,
  activePresetId,
  mediaItems,
  initialDraftAudio,
  language,
  onApplied,
}) => {
  const isEn = (language || 'zh').toLowerCase() === 'en'
  const tr = createTr(language)

  const [searchQuery, setSearchQuery] = useState('')
  const [filterTab, setFilterTab] = useState<FilterTab>('all')
  // Either editing a saved preset (selectedPresetId !== '') or previewing/saving a library/uploaded sample
  const [selectedPresetId, setSelectedPresetId] = useState('')
  const [selectedSourceKey, setSelectedSourceKey] = useState('')
  const [draftName, setDraftName] = useState('')
  const [draftNotes, setDraftNotes] = useState('')
  const [draftRefText, setDraftRefText] = useState('')
  const [refTextOpen, setRefTextOpen] = useState(false)
  const [draftExag, setDraftExag] = useState(0.55)
  const [draftPace, setDraftPace] = useState(0.35)
  const [draftAudio, setDraftAudio] = useState<DraftAudio | null>(null)
  const [uploadBusy, setUploadBusy] = useState(false)
  const [saveBusy, setSaveBusy] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [hintMsg, setHintMsg] = useState('')
  const [playing, setPlaying] = useState(false)

  const audioElRef = useRef<HTMLAudioElement | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const stopAudio = () => {
    if (audioElRef.current) {
      audioElRef.current.pause()
      audioElRef.current.currentTime = 0
      audioElRef.current = null
    }
    setPlaying(false)
  }

  const audioLibraryItems = useMemo(() => {
    const sorted = mediaItems
      .filter((it) => it.is_audio)
      .slice()
      .sort((a, b) => (b.created_ts || 0) - (a.created_ts || 0))
    const seen = new Set<string>()
    const deduped: LocalMediaItem[] = []
    for (const it of sorted) {
      const key = `${it.filename.toLowerCase()}|${Math.round((it.size_mb || 0) * 100)}`
      if (seen.has(key)) continue
      seen.add(key)
      deduped.push(it)
    }
    return deduped
  }, [mediaItems])

  const filteredPresets = useMemo(() => {
    if (filterTab === 'library') return []
    const q = searchQuery.trim().toLowerCase()
    if (!q) return presets
    return presets.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.ref_filename.toLowerCase().includes(q) ||
        (p.notes || '').toLowerCase().includes(q),
    )
  }, [presets, searchQuery, filterTab])

  const filteredLibrary = useMemo(() => {
    if (filterTab === 'saved') return []
    const q = searchQuery.trim().toLowerCase()
    if (!q) return audioLibraryItems
    return audioLibraryItems.filter((it) => it.filename.toLowerCase().includes(q))
  }, [audioLibraryItems, searchQuery, filterTab])

  const loadPresetIntoEditor = (p: CloneVoicePreset) => {
    stopAudio()
    setSelectedPresetId(p.id)
    setSelectedSourceKey(`preset:${p.id}`)
    setDraftName(p.name)
    setDraftNotes(p.notes || '')
    setDraftRefText(p.ref_text || '')
    setRefTextOpen(Boolean((p.ref_text || '').trim()))
    setDraftExag(Number.isFinite(p.exaggeration) ? p.exaggeration : 0.55)
    setDraftPace(Number.isFinite(p.pace_cfg) ? p.pace_cfg : 0.35)
    setDraftAudio({
      path: p.ref_audio_path,
      filename: p.ref_filename,
      url: p.audio_url || `/api/clone_voices/audio?id=${encodeURIComponent(p.id)}`,
    })
    setErrorMsg('')
    setHintMsg('')
  }

  const loadAudioSampleIntoEditor = (audio: DraftAudio, sourceKey: string) => {
    stopAudio()
    setSelectedPresetId('')
    setSelectedSourceKey(sourceKey)
    setDraftName(stripExt(audio.filename).slice(0, 40))
    setDraftNotes('')
    setDraftRefText('')
    setRefTextOpen(false)
    setDraftExag(0.55)
    setDraftPace(0.35)
    setDraftAudio(audio)
    setErrorMsg('')
    setHintMsg('')
  }

  useEffect(() => {
    if (!open) {
      stopAudio()
      return
    }
    setSearchQuery('')
    setFilterTab('all')
    if (initialDraftAudio) {
      loadAudioSampleIntoEditor(initialDraftAudio, `lib:${initialDraftAudio.path}`)
      return
    }
    const existing = activePresetId ? presets.find((p) => p.id === activePresetId) : presets[0]
    if (existing) {
      loadPresetIntoEditor(existing)
      return
    }
    if (audioLibraryItems[0]) {
      const first = audioLibraryItems[0]
      loadAudioSampleIntoEditor(
        { path: first.path, filename: first.filename, url: first.url },
        `lib:${first.path}`,
      )
      return
    }
    stopAudio()
    setSelectedPresetId('')
    setSelectedSourceKey('')
    setDraftName('')
    setDraftNotes('')
    setDraftRefText('')
    setRefTextOpen(false)
    setDraftExag(0.55)
    setDraftPace(0.35)
    setDraftAudio(null)
    setErrorMsg('')
    setHintMsg('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialDraftAudio])

  if (!open) return null

  const activeEditingPreset = selectedPresetId
    ? presets.find((p) => p.id === selectedPresetId) || null
    : null

  const isPresetDirty = Boolean(
    activeEditingPreset &&
      (activeEditingPreset.name !== draftName.trim() ||
        (activeEditingPreset.notes || '') !== draftNotes.trim() ||
        (activeEditingPreset.ref_text || '') !== draftRefText.trim() ||
        Math.abs((activeEditingPreset.exaggeration ?? 0.55) - draftExag) > 0.001 ||
        Math.abs((activeEditingPreset.pace_cfg ?? 0.35) - draftPace) > 0.001 ||
        (draftAudio?.path && draftAudio.path !== activeEditingPreset.ref_audio_path)),
  )

  const handleTogglePreview = () => {
    if (playing) {
      stopAudio()
      return
    }
    if (!draftAudio?.url) {
      setErrorMsg(tr('请先在左侧选择或上传音频', 'Select or upload an audio clip first'))
      return
    }
    setErrorMsg('')
    const el = new Audio(draftAudio.url)
    audioElRef.current = el
    setPlaying(true)
    el.onended = () => setPlaying(false)
    el.onerror = () => {
      setPlaying(false)
      setErrorMsg(tr('试听失败，请检查样音文件', 'Failed to play sample audio'))
    }
    void el.play().catch(() => {
      setPlaying(false)
    })
  }

  const handleUploadFile = async (file: File) => {
    stopAudio()
    setUploadBusy(true)
    setErrorMsg('')
    setHintMsg('')
    try {
      const resp = await fetch(`/api/clone_voices/upload?filename=${encodeURIComponent(file.name)}`, {
        method: 'POST',
        body: file,
      })
      const data = (await resp.json()) as {
        ok?: boolean
        path?: string
        filename?: string
        audio_url?: string
        message?: string
        error?: string
      }
      if (!resp.ok || !data.ok || !data.path || !data.audio_url) {
        setErrorMsg(data.message || data.error || tr('上传样音失败', 'Upload failed'))
        return
      }
      const uploadedName = data.filename || file.name
      loadAudioSampleIntoEditor(
        { path: data.path, filename: uploadedName, url: data.audio_url },
        `upload:${data.path}`,
      )
      setHintMsg(tr('样音已导入，可试听后保存或应用', 'Sample imported. Preview, save, or apply.'))
    } catch {
      setErrorMsg(tr('上传失败，请重试', 'Upload failed, please retry'))
    } finally {
      setUploadBusy(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const savePresetInternal = async (forceNew: boolean): Promise<CloneVoicePreset | null> => {
    const cleanName = draftName.trim()
    if (!cleanName) {
      setErrorMsg(tr('请先填写音色名称', 'Please enter a voice name'))
      return null
    }
    if (!draftAudio?.path) {
      setErrorMsg(tr('请先在左侧选择或上传音频', 'Select or upload an audio clip first'))
      return null
    }
    setSaveBusy(true)
    setErrorMsg('')
    setHintMsg('')
    try {
      const resp = await invokeAction<{ ok?: boolean; message?: string; preset?: CloneVoicePreset }>(
        'save_clone_voice_preset',
        {
          preset_id: forceNew ? '' : selectedPresetId,
          name: cleanName,
          source_audio_path: draftAudio.path,
          source_filename: draftAudio.filename,
          ref_text: draftRefText.trim(),
          exaggeration: draftExag,
          pace_cfg: draftPace,
          notes: draftNotes.trim(),
        },
      )
      if (!resp?.ok || !resp.preset) {
        setErrorMsg(resp?.message || tr('保存失败', 'Failed to save'))
        return null
      }
      setSelectedPresetId(resp.preset.id)
      setSelectedSourceKey(`preset:${resp.preset.id}`)
      setDraftAudio({
        path: resp.preset.ref_audio_path,
        filename: resp.preset.ref_filename,
        url: resp.preset.audio_url || `/api/clone_voices/audio?id=${encodeURIComponent(resp.preset.id)}`,
      })
      setHintMsg(forceNew ? tr('已保存到我的音色', 'Saved to My Voices') : tr('已更新当前音色', 'Voice updated'))
      return resp.preset
    } finally {
      setSaveBusy(false)
    }
  }

  const handleApplyVoice = async () => {
    stopAudio()
    let targetPreset = activeEditingPreset
    if (!targetPreset || isPresetDirty) {
      targetPreset = await savePresetInternal(!activeEditingPreset)
      if (!targetPreset) return
    }
    if (!targetPreset) return
    const selResp = await invokeAction<{ ok?: boolean; message?: string; preset?: CloneVoicePreset }>(
      'select_clone_voice_preset',
      { preset_id: targetPreset.id },
    )
    if (!selResp?.ok) {
      setErrorMsg(selResp?.message || tr('应用失败', 'Failed to apply voice'))
      return
    }
    if (onApplied) onApplied(selResp.preset || targetPreset)
    onClose()
  }

  const handleDeletePreset = async (pid: string) => {
    stopAudio()
    const resp = await invokeAction<{ ok?: boolean }>('delete_clone_voice_preset', {
      preset_id: pid,
    })
    if (resp?.ok && selectedPresetId === pid) {
      const rest = presets.filter((p) => p.id !== pid)
      if (rest[0]) {
        loadPresetIntoEditor(rest[0])
      } else if (audioLibraryItems[0]) {
        const first = audioLibraryItems[0]
        loadAudioSampleIntoEditor(
          { path: first.path, filename: first.filename, url: first.url },
          `lib:${first.path}`,
        )
      } else {
        setSelectedPresetId('')
        setSelectedSourceKey('')
        setDraftName('')
        setDraftAudio(null)
      }
    }
  }

  const displayTitle = draftName.trim() || tr('未选择音色', 'No Voice Selected')
  const badgeSeed = activeEditingPreset?.name || draftName.trim() || draftAudio?.filename || 'clone'
  const isFromLibraryOrUpload = Boolean(draftAudio && !activeEditingPreset)

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex h-[min(640px,88vh)] w-full max-w-[780px] flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] shadow-2xl"
      >
        {/* Top Bar (1:1 aligned with GeminiVoicePickerModal) */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-3">
          <div className="relative min-w-[180px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={tr('搜索音色或音频文件名…', 'Search voices or audio files…')}
              className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] pl-8 pr-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
          </div>

          <div className="flex items-center gap-0.5 rounded-lg bg-[var(--seg-bg)] p-0.5 text-[11px]">
            {(
              [
                ['all', tr('全部', 'All')],
                ['saved', tr(`我的音色 (${presets.length})`, `Saved (${presets.length})`)],
                ['library', tr(`素材音频 (${audioLibraryItems.length})`, `Library (${audioLibraryItems.length})`)],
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
            disabled={uploadBusy}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
          >
            {uploadBusy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
            ) : (
              <Upload className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
            )}
            <span>{tr('上传样音', 'Upload')}</span>
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="audio/*,video/mp4,video/quicktime,video/webm"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void handleUploadFile(f)
            }}
          />

          <button
            type="button"
            onClick={onClose}
            title={tr('关闭', 'Close')}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Main 2-Column Layout */}
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left Unified List: Saved Clone Voices + Library Audio */}
          <div className="flex w-[276px] shrink-0 flex-col overflow-y-auto border-r border-[var(--border)] p-2">
            {filteredPresets.length > 0 && (
              <div
                className={`flex flex-col gap-0.5 ${
                  filteredLibrary.length > 0 ? 'mb-2 border-b border-[var(--border)] pb-2' : ''
                }`}
              >
                <div className="px-2 py-1 text-[10.5px] font-semibold text-[var(--text-muted)]">
                  {tr('我的克隆音色', 'My Clone Voices')}
                </div>
                {filteredPresets.map((cv) => {
                  const selected = selectedSourceKey === `preset:${cv.id}`
                  const isActive = activePresetId === cv.id
                  const subtitle = cv.notes.trim() || cv.ref_filename
                  return (
                    <div
                      key={cv.id}
                      onClick={() => loadPresetIntoEditor(cv)}
                      className={`group flex items-center gap-2.5 rounded-xl px-2 py-2 transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[var(--bg-hover)] ring-1 ring-[var(--border-strong)]'
                          : 'hover:bg-[var(--bg-hover)]/70'
                      }`}
                    >
                      <div
                        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${voiceBadgeClasses(cv.name)}`}
                      >
                        <AudioLines className="h-4 w-4" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-[12.5px] font-semibold text-[var(--text-primary)]">
                            {cv.name}
                          </span>
                          {isActive && (
                            <span className="shrink-0 rounded-full bg-[var(--accent-soft)] px-1.5 py-0.2 text-[9.5px] font-semibold text-[var(--accent)]">
                              {tr('当前', 'Active')}
                            </span>
                          )}
                        </div>
                        <div className="truncate text-[11px] text-[var(--text-muted)]">
                          {subtitle}
                        </div>
                      </div>
                      <button
                        type="button"
                        title={tr('删除此音色', 'Delete voice')}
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

            {filteredLibrary.length > 0 && (
              <div className="flex flex-col gap-0.5">
                <div className="px-2 py-1 text-[10.5px] font-semibold text-[var(--text-muted)]">
                  {tr('素材库音频', 'Library Audio')}
                </div>
                {filteredLibrary.map((it) => {
                  const selected = selectedSourceKey === `lib:${it.path}`
                  const sourceLabel = it.is_uploaded ? tr('已上传', 'Uploaded') : tr('作品', 'Output')
                  const sizeLabel = `${(it.size_mb || 0).toFixed(1)} MB`
                  const timeLabel = formatShortDate(it.created_ts)
                  const subtitle = [sourceLabel, sizeLabel, timeLabel].filter(Boolean).join(' · ')
                  return (
                    <div
                      key={it.path}
                      onClick={() =>
                        loadAudioSampleIntoEditor(
                          { path: it.path, filename: it.filename, url: it.url },
                          `lib:${it.path}`,
                        )
                      }
                      className={`flex items-center gap-2.5 rounded-xl px-2 py-2 transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[var(--bg-hover)] ring-1 ring-[var(--border-strong)]'
                          : 'hover:bg-[var(--bg-hover)]/70'
                      }`}
                    >
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--bg-subtle)] text-[var(--text-secondary)]">
                        <Music className="h-4 w-4" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12px] font-medium text-[var(--text-primary)]">
                          {stripExt(it.filename)}
                        </div>
                        <div className="truncate text-[10.5px] text-[var(--text-muted)]">
                          {subtitle}
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}

            {filteredPresets.length === 0 && filteredLibrary.length === 0 && (
              <div className="px-3 py-10 text-center text-[11px] leading-relaxed text-[var(--text-muted)]">
                {searchQuery.trim()
                  ? tr('未找到匹配的音色或音频', 'No matching voices or audio')
                  : filterTab === 'saved'
                    ? tr('暂无已保存的克隆音色，可在「素材音频」中选择并保存。', 'No saved clone voices yet. Pick one from Library Audio to save.')
                    : tr('暂无音频文件，点击右上角「上传样音」添加。', 'No audio files yet. Click Upload above to add one.')}
              </div>
            )}
          </div>

          {/* Right Audition & Edit Panel (fixed footer never scrolls out) */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            <div className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto p-4">
              {/* Soft Gradient Preview Card */}
              <div
                className={`relative flex h-[124px] shrink-0 flex-col justify-between overflow-hidden rounded-2xl bg-gradient-to-br p-4 ${voiceBadgeClasses(badgeSeed)}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span className="truncate text-sm font-bold">{displayTitle}</span>
                    {isFromLibraryOrUpload && (
                      <span className="shrink-0 rounded-full bg-white/55 px-1.5 py-0.2 text-[10px] font-medium text-neutral-800">
                        {tr('未保存', 'Unsaved')}
                      </span>
                    )}
                  </div>
                  {draftAudio?.filename && (
                    <span className="max-w-[200px] shrink-0 truncate rounded-full bg-white/60 px-2 py-0.5 text-[10.5px] font-medium text-neutral-800">
                      {draftAudio.filename}
                    </span>
                  )}
                </div>

                <div className="flex items-center justify-center">
                  <button
                    type="button"
                    onClick={handleTogglePreview}
                    disabled={!draftAudio?.url}
                    className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white/85 px-4 text-xs font-semibold text-neutral-900 shadow-sm transition hover:bg-white disabled:opacity-50 cursor-pointer"
                  >
                    {playing ? (
                      <>
                        <Square className="h-3.5 w-3.5 fill-current" />
                        <span>{tr('停止', 'Stop')}</span>
                      </>
                    ) : (
                      <>
                        <Play className="h-3.5 w-3.5 fill-current" />
                        <span>{tr('试听样音', 'Play Sample')}</span>
                      </>
                    )}
                  </button>
                </div>

                <div className="text-[11px] font-medium opacity-80">
                  {tr(
                    `情绪 ${draftExag.toFixed(2)} · 节奏 ${draftPace.toFixed(2)}`,
                    `Expressiveness ${draftExag.toFixed(2)} · Pace ${draftPace.toFixed(2)}`,
                  )}
                </div>
              </div>

              {/* Name & Notes (flat, no nested card box) */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                    {tr('音色名称', 'Voice Name')}
                  </div>
                  <input
                    type="text"
                    maxLength={48}
                    value={draftName}
                    onChange={(e) => {
                      setDraftName(e.target.value)
                      if (errorMsg) setErrorMsg('')
                    }}
                    placeholder={tr('例如：A-Rocky-Puck', 'e.g. A-Rocky-Puck')}
                    className="h-8.5 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                  />
                </div>
                <div>
                  <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                    {tr('备注（选填）', 'Notes (Optional)')}
                  </div>
                  <input
                    type="text"
                    maxLength={200}
                    value={draftNotes}
                    onChange={(e) => setDraftNotes(e.target.value)}
                    placeholder={tr('例如：英文科技解说', 'e.g. Tech podcast host')}
                    className="h-8.5 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                  />
                </div>
              </div>

              {/* Default Sliders (flat, no nested card box) */}
              <div className="grid grid-cols-2 gap-4 pt-1">
                <div>
                  <div className="mb-1.5 flex items-center justify-between text-[11px] font-medium text-[var(--text-muted)]">
                    <span>{tr('情绪张力', 'Expressiveness')}</span>
                    <span className="font-mono text-[var(--text-primary)]">{draftExag.toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={1.5}
                    step={0.05}
                    value={draftExag}
                    onChange={(e) => setDraftExag(Number(e.target.value))}
                    className="h-1.5 w-full cursor-pointer accent-[var(--accent)]"
                  />
                </div>
                <div>
                  <div className="mb-1.5 flex items-center justify-between text-[11px] font-medium text-[var(--text-muted)]">
                    <span>{tr('节奏控制', 'Pace (CFG)')}</span>
                    <span className="font-mono text-[var(--text-primary)]">{draftPace.toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    min={0.1}
                    max={1.0}
                    step={0.05}
                    value={draftPace}
                    onChange={(e) => setDraftPace(Number(e.target.value))}
                    className="h-1.5 w-full cursor-pointer accent-[var(--accent)]"
                  />
                </div>
              </div>

              {/* Collapsible Reference Transcript */}
              <div className="pt-0.5">
                <button
                  type="button"
                  onClick={() => setRefTextOpen((v) => !v)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {refTextOpen ? (
                    <ChevronDown className="h-3.5 w-3.5" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5" />
                  )}
                  <span>{tr('参考原台词（选填）', 'Reference Transcript (Optional)')}</span>
                </button>
                {refTextOpen && (
                  <input
                    type="text"
                    maxLength={1000}
                    value={draftRefText}
                    onChange={(e) => setDraftRefText(e.target.value)}
                    placeholder={tr('仅 Qwen3-TTS 需要，Chatterbox 可留空', 'Qwen3-TTS only; leave blank for Chatterbox')}
                    className="mt-1.5 h-8.5 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                  />
                )}
              </div>

              {(errorMsg || hintMsg) && (
                <div
                  className={`text-[11px] ${errorMsg ? 'text-[var(--danger)]' : 'text-[var(--accent)]'}`}
                >
                  {errorMsg || hintMsg}
                </div>
              )}
            </div>

            {/* Fixed Footer Actions */}
            <div className="flex shrink-0 items-center justify-between gap-2 border-t border-[var(--border)] bg-[var(--bg-card)] px-4 py-3">
              <div className="flex items-center gap-1.5">
                {activeEditingPreset ? (
                  <>
                    {isPresetDirty && (
                      <button
                        type="button"
                        disabled={saveBusy || uploadBusy}
                        onClick={() => void savePresetInternal(false)}
                        className="inline-flex h-9 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                      >
                        <span>{tr('更新当前音色', 'Update Voice')}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={saveBusy || uploadBusy}
                      onClick={() => void savePresetInternal(true)}
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                    >
                      <BookmarkPlus className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                      <span>{tr('另存为新音色', 'Save Copy')}</span>
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    disabled={saveBusy || uploadBusy || !draftAudio?.path}
                    onClick={() => void savePresetInternal(true)}
                    className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50 cursor-pointer"
                  >
                    <BookmarkPlus className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                    <span>{tr('保存为我的音色', 'Save to My Voices')}</span>
                  </button>
                )}
              </div>

              <button
                type="button"
                disabled={saveBusy || uploadBusy || !draftAudio?.path}
                onClick={() => void handleApplyVoice()}
                className="inline-flex h-9 items-center justify-center rounded-xl bg-[var(--accent)] px-5 text-xs font-semibold text-white shadow-xs transition hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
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
