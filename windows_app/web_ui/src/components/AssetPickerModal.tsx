import { createTr } from '../i18n'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Check,
  Clapperboard,
  Film,
  FolderOpen,
  Image as ImageIcon,
  Layers,
  Music,
  Play,
  Plus,
  Search,
  Upload,
  UserRound,
  X,
} from 'lucide-react'
import { invokeAction, uploadMediaFile } from '../api'
import type { LocalMediaItem, MediaCategory, MediaCollection } from '../types'

export type PickerContext =
  | 'ingredients'
  | 'start_frame'
  | 'end_frame'
  | 'image_ref'
  | 'audio_ref'
  | 'sfx_video_ref'
type PickerCategoryFilter = 'all' | 'image' | 'video' | 'audio' | 'character' | 'scene' | 'uploaded'
type SortOrder = 'recent' | 'name'

export function AssetPickerModal({
  open,
  onClose,
  items,
  collections,
  activeProjectId,
  language,
  pickerContext,
  selectedPaths,
  onAddToPrompt,
  onRemoveFromPrompt,
  onPickFrame,
  onUploaded,
}: {
  open: boolean
  onClose: () => void
  items: LocalMediaItem[]
  collections: MediaCollection[]
  activeProjectId?: string
  language: string
  pickerContext: PickerContext
  selectedPaths: string[]
  onAddToPrompt: (item: LocalMediaItem) => void
  onRemoveFromPrompt: (path: string) => void
  onPickFrame: (slot: 'start' | 'end', item: LocalMediaItem, capturedDataUrl?: string) => void
  onUploaded?: (item: LocalMediaItem) => void
}) {
  const isEn = language === 'en'
  const tr = createTr(language)

  const [scopeCollectionId, setScopeCollectionId] = useState<string>(
    activeProjectId ? 'project_shared' : 'all',
  )
  const [catFilter, setCatFilter] = useState<PickerCategoryFilter>('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [sortOrder, setSortOrder] = useState<SortOrder>('recent')
  const [activePath, setActivePath] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [modalDragOver, setModalDragOver] = useState(false)

  const uploadInputRef = useRef<HTMLInputElement>(null)
  const previewVideoRef = useRef<HTMLVideoElement>(null)
  const modalDragDepthRef = useRef(0)

  useEffect(() => {
    if (!open) return
    if (pickerContext === 'audio_ref') {
      setCatFilter('audio')
    } else if (pickerContext === 'sfx_video_ref') {
      setCatFilter('video')
    } else if (pickerContext === 'image_ref') {
      setCatFilter('image')
    } else {
      setCatFilter('all')
    }
  }, [open, pickerContext])

  useEffect(() => {
    if (!open) return
    setUploadError('')
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const onFullscreenChange = () => {
      const fsEl = document.fullscreenElement
      if (fsEl && previewVideoRef.current && (fsEl === previewVideoRef.current || previewVideoRef.current.contains(fsEl))) {
        document.exitFullscreen().catch(() => undefined)
      }
    }
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('fullscreenchange', onFullscreenChange)
    }
  }, [open, onClose])

  const scopedItems = useMemo(() => {
    if (scopeCollectionId === 'project_shared' && activeProjectId) {
      return items.filter((it) => {
        const pid = it.project_id || 'proj_default'
        return pid === activeProjectId || pid === 'shared'
      })
    }
    if (scopeCollectionId === 'all') return items
    return items.filter((it) => it.collections?.includes(scopeCollectionId))
  }, [items, scopeCollectionId, activeProjectId])

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    const list = scopedItems.filter((it) => {
      const isAud = Boolean(it.is_audio)
      const isVid = !it.is_image && !isAud
      if (catFilter === 'image' && !it.is_image) return false
      if (catFilter === 'video' && !isVid) return false
      if (catFilter === 'audio' && !isAud) return false
      if (catFilter === 'character' && it.category !== 'character') return false
      if (catFilter === 'scene' && it.category !== 'scene') return false
      if (catFilter === 'uploaded' && !it.is_uploaded) return false
      if (q && !it.filename.toLowerCase().includes(q)) return false
      return true
    })
    if (sortOrder === 'name') {
      return [...list].sort((a, b) => a.filename.localeCompare(b.filename))
    }
    return [...list].sort((a, b) => b.created_ts - a.created_ts)
  }, [scopedItems, catFilter, searchQuery, sortOrder])

  useEffect(() => {
    if (!open) return
    if (pickerContext === 'audio_ref') {
      setCatFilter('audio')
    } else if (pickerContext === 'sfx_video_ref') {
      setCatFilter('video')
    } else if (pickerContext === 'image_ref') {
      setCatFilter('image')
    } else {
      setCatFilter('all')
    }
  }, [open, pickerContext])

  useEffect(() => {
    if (!open) return
    if (filteredItems.length === 0) {
      setActivePath(null)
      return
    }
    if (!activePath || !filteredItems.some((it) => it.path === activePath)) {
      setActivePath(filteredItems[0].path)
    }
  }, [open, filteredItems, activePath])

  if (!open) return null

  const activeItem = filteredItems.find((it) => it.path === activePath) || null
  const isSelectedInPrompt = activeItem ? selectedPaths.includes(activeItem.path) : false

  const counts = {
    all: scopedItems.length,
    image: scopedItems.filter((it) => it.is_image).length,
    video: scopedItems.filter((it) => !it.is_image && !it.is_audio).length,
    audio: scopedItems.filter((it) => Boolean(it.is_audio)).length,
    character: scopedItems.filter((it) => it.category === 'character').length,
    scene: scopedItems.filter((it) => it.category === 'scene').length,
    uploaded: scopedItems.filter((it) => it.is_uploaded).length,
  }

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setUploading(true)
    setUploadError('')
    let lastUploaded: LocalMediaItem | undefined
    const targetCategory: MediaCategory =
      catFilter === 'character' || catFilter === 'scene' ? catFilter : 'none'
    const targetCol =
      scopeCollectionId !== 'all' && scopeCollectionId !== 'project_shared' ? scopeCollectionId : ''
    try {
      for (const file of Array.from(files)) {
        const resp = await uploadMediaFile(file, {
          category: targetCategory,
          collection_id: targetCol,
          project_id: activeProjectId || 'proj_default',
        })
        if (resp.ok && resp.item) {
          lastUploaded = resp.item
          onUploaded?.(resp.item)
        } else if (resp.error) {
          setUploadError(resp.error)
        }
      }
      if (lastUploaded) {
        setActivePath(lastUploaded.path)
      }
    } finally {
      setUploading(false)
    }
  }

  const captureVideoFrame = (): string | undefined => {
    const vid = previewVideoRef.current
    if (!vid || vid.videoWidth <= 0 || vid.videoHeight <= 0) return undefined
    try {
      const canvas = document.createElement('canvas')
      canvas.width = vid.videoWidth
      canvas.height = vid.videoHeight
      const ctx = canvas.getContext('2d')
      if (!ctx) return undefined
      ctx.drawImage(vid, 0, 0, canvas.width, canvas.height)
      return canvas.toDataURL('image/png')
    } catch {
      return undefined
    }
  }

  const handleSetCategory = (cat: MediaCategory) => {
    if (!activeItem) return
    invokeAction('update_media_meta', { paths: [activeItem.path], category: cat })
  }

  const isFrameMode = pickerContext === 'start_frame' || pickerContext === 'end_frame'
  const isImageOnlyContext = pickerContext === 'image_ref'
  const isAudioOnlyContext = pickerContext === 'audio_ref'
  const isVideoOnlyContext = pickerContext === 'sfx_video_ref'

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        onDragEnter={(e) => {
          if (!Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          modalDragDepthRef.current += 1
          setModalDragOver(true)
        }}
        onDragOver={(e) => {
          if (!Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          e.dataTransfer.dropEffect = 'copy'
        }}
        onDragLeave={(e) => {
          if (!Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          modalDragDepthRef.current = Math.max(0, modalDragDepthRef.current - 1)
          if (modalDragDepthRef.current === 0) setModalDragOver(false)
        }}
        onDrop={(e) => {
          if (!Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          modalDragDepthRef.current = 0
          setModalDragOver(false)
          handleUploadFiles(e.dataTransfer.files)
        }}
        className="anim-dialog relative flex h-[min(580px,78vh)] w-[min(840px,92vw)] flex-col overflow-hidden rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] shadow-2xl"
      >
        {modalDragOver && (
          <div className="pointer-events-none absolute inset-0 z-40 flex flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-[var(--accent)] bg-[var(--accent-soft)]/90 backdrop-blur-xs">
            <Upload className="h-8 w-8 text-[var(--accent)]" />
            <span className="text-sm font-bold text-[var(--accent)]">
              {tr('松开鼠标即可上传并加入素材库', 'Drop files to upload to Asset Library')}
            </span>
          </div>
        )}
        {/* Top Search & Scope Header */}
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-[var(--border)] bg-[var(--bg-subtle)]/70 px-3">
          <select
            value={scopeCollectionId}
            onChange={(e) => setScopeCollectionId(e.target.value)}
            className="h-8 max-w-[168px] rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] outline-none focus:border-[var(--accent)] cursor-pointer"
          >
            {activeProjectId && (
              <option value="project_shared">{tr('当前项目 + 公共库', 'Project + Shared')}</option>
            )}
            <option value="all">{tr('全部素材库', 'All Assets')}</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={tr('搜索资源文件名...', 'Search assets...')}
              className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] pl-8 pr-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
          </div>

          <select
            value={sortOrder}
            onChange={(e) => setSortOrder(e.target.value as SortOrder)}
            className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] outline-none focus:border-[var(--accent)] cursor-pointer"
          >
            <option value="recent">{tr('最近', 'Recent')}</option>
            <option value="name">{tr('名称', 'Name')}</option>
          </select>

          <button
            type="button"
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 3-Column Body */}
        <div className="flex min-h-0 flex-1">
          {/* Left Category Rail */}
          <div className="flex w-36 shrink-0 flex-col justify-between border-r border-[var(--border)] bg-[var(--bg-rail)] p-2">
            <div className="flex flex-col gap-0.5">
              {(
                [
                  { id: 'all', label: tr('全部', 'All'), count: counts.all, icon: <Layers className="h-3.5 w-3.5" /> },
                  { id: 'image', label: tr('图片', 'Images'), count: counts.image, icon: <ImageIcon className="h-3.5 w-3.5" /> },
                  { id: 'video', label: tr('视频', 'Videos'), count: counts.video, icon: <Film className="h-3.5 w-3.5" /> },
                  { id: 'audio', label: tr('音频', 'Audio'), count: counts.audio, icon: <Music className="h-3.5 w-3.5" /> },
                  { id: 'character', label: tr('角色', 'Characters'), count: counts.character, icon: <UserRound className="h-3.5 w-3.5" /> },
                  { id: 'scene', label: tr('场景', 'Scenes'), count: counts.scene, icon: <Clapperboard className="h-3.5 w-3.5" /> },
                  { id: 'uploaded', label: tr('上传的内容', 'Uploads'), count: counts.uploaded, icon: <Upload className="h-3.5 w-3.5" /> },
                ] as const
              ).map((cat) => {
                const active = catFilter === cat.id
                return (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => setCatFilter(cat.id)}
                    className={`flex h-8 items-center justify-between rounded-lg px-2 text-xs transition-colors cursor-pointer ${
                      active
                        ? 'bg-[var(--bg-nav-active)] font-semibold text-[var(--accent)]'
                        : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      {cat.icon}
                      <span className="truncate">{cat.label}</span>
                    </span>
                    <span className="font-mono text-[10px] text-[var(--text-muted)]">{cat.count}</span>
                  </button>
                )
              })}
            </div>

            <div className="border-t border-[var(--border)] pt-2">
              <input
                ref={uploadInputRef}
                type="file"
                accept="image/*,video/mp4,video/webm,video/quicktime,.wav,.mp3,.flac,.m4a,.ogg,audio/*"
                multiple
                className="hidden"
                onChange={(e) => {
                  handleUploadFiles(e.target.files)
                  e.target.value = ''
                }}
              />
              <button
                type="button"
                disabled={uploading}
                onClick={() => uploadInputRef.current?.click()}
                className="flex h-8 w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-card)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:opacity-50 cursor-pointer"
              >
                <Upload className="h-3.5 w-3.5" />
                <span>{uploading ? tr('上传中...', 'Uploading...') : tr('上传媒体', 'Upload Media')}</span>
              </button>
              {uploadError && (
                <div className="mt-1 truncate text-[10px] text-[var(--danger)]" title={uploadError}>
                  {uploadError}
                </div>
              )}
            </div>
          </div>

          {/* Middle Asset List */}
          <div className="w-64 shrink-0 overflow-y-auto border-r border-[var(--border)] p-2">
            {filteredItems.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-1.5 px-3 text-center text-xs text-[var(--text-muted)]">
                <Layers className="h-6 w-6 opacity-50" />
                <span>{tr('当前分类暂无可用素材', 'No matching assets')}</span>
                <span className="text-[11px] opacity-80">
                  {tr('点击左下角「上传媒体」导入图片或视频', 'Use Upload Media below to import assets')}
                </span>
              </div>
            ) : (
              <div className="flex flex-col gap-1">
                {filteredItems.map((it) => {
                  const isActive = it.path === activeItem?.path
                  const added = selectedPaths.includes(it.path)
                  return (
                    <button
                      key={it.path}
                      type="button"
                      onClick={() => setActivePath(it.path)}
                      className={`flex items-center gap-2.5 rounded-xl p-1.5 text-left transition-colors cursor-pointer ${
                        isActive
                          ? 'bg-[var(--bg-nav-active)] ring-1 ring-[var(--accent)]/40'
                          : 'hover:bg-[var(--bg-hover)]'
                      }`}
                    >
                      <div className="relative h-11 w-11 shrink-0 overflow-hidden rounded-lg bg-slate-900">
                        {it.is_image ? (
                          <img src={it.url} alt={it.filename} className="h-full w-full object-cover" />
                        ) : it.is_audio ? (
                          <div className="flex h-full w-full items-center justify-center bg-[var(--bg-subtle)] text-[var(--accent)]">
                            <Music className="h-5 w-5" />
                          </div>
                        ) : (
                          <>
                            <video
                              src={it.url}
                              muted
                              preload="metadata"
                              className="h-full w-full object-cover"
                            />
                            <span className="absolute bottom-0.5 right-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-black/65 text-white">
                              <Play className="h-2.5 w-2.5 fill-current" />
                            </span>
                          </>
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-medium text-[var(--text-primary)]">
                          {it.filename}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1 text-[10.5px] text-[var(--text-muted)]">
                          <span>{it.is_image ? tr('图片', 'Image') : it.is_audio ? tr('音频', 'Audio') : tr('视频', 'Video')}</span>
                          {it.category === 'character' && (
                            <span className="rounded bg-[var(--accent-soft)] px-1 text-[var(--accent)]">
                              {tr('角色', 'Char')}
                            </span>
                          )}
                          {it.category === 'scene' && (
                            <span className="rounded bg-[var(--bg-subtle)] px-1 text-[var(--text-secondary)]">
                              {tr('场景', 'Scene')}
                            </span>
                          )}
                        </div>
                      </div>
                      {added && (
                        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-white">
                          <Check className="h-3 w-3" />
                        </span>
                      )}
                    </button>
                  )
                })}
              </div>
            )}
          </div>

          {/* Right Preview + Metadata + Action Footer */}
          <div className="flex min-w-0 flex-1 flex-col justify-between bg-[var(--bg-app)]/35 p-3">
            {activeItem ? (
              <>
                <div className="flex min-h-0 flex-1 items-center justify-center overflow-hidden rounded-xl border border-[var(--border)] bg-slate-950">
                  {activeItem.is_image ? (
                    <img
                      src={activeItem.url}
                      alt={activeItem.filename}
                      className="max-h-full max-w-full object-contain"
                    />
                  ) : activeItem.is_audio ? (
                    <div className="flex w-full max-w-sm flex-col items-center gap-4 px-6 py-8 text-center">
                      <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-[var(--bg-card)] text-[var(--accent)] shadow-lg">
                        <Music className="h-8 w-8" />
                      </div>
                      <div className="w-full truncate text-xs font-semibold text-white">
                        {activeItem.filename}
                      </div>
                      <audio key={activeItem.path} src={activeItem.url} controls className="w-full" />
                    </div>
                  ) : (
                    <video
                      ref={previewVideoRef}
                      key={activeItem.path}
                      src={activeItem.url}
                      controls
                      controlsList="nofullscreen"
                      className="max-h-full max-w-full object-contain"
                    />
                  )}
                </div>

                <div className="mt-2.5 flex flex-col gap-2">
                  {/* Quick Tag Classification */}
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate font-medium text-[var(--text-secondary)]">
                        {activeItem.filename} · {activeItem.size_mb.toFixed(1)} MB
                      </span>
                      <button
                        type="button"
                        title={tr('打开目录', 'Open Folder')}
                        onClick={() => invokeAction('reveal_file', { path: activeItem.path })}
                        className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-1.5 text-[10.5px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                      >
                        <FolderOpen className="h-3 w-3" />
                        <span>{tr('打开目录', 'Open Folder')}</span>
                      </button>
                    </div>
                    <div className="flex items-center gap-1">
                      <span className="text-[var(--text-muted)]">{tr('分类：', 'Tag:')}</span>
                      {(
                        [
                          { id: 'none', label: tr('未分类', 'None') },
                          { id: 'character', label: tr('角色', 'Character') },
                          { id: 'scene', label: tr('场景', 'Scene') },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => handleSetCategory(opt.id)}
                          className={`rounded-md px-2 py-0.5 text-[11px] font-medium cursor-pointer ${
                            activeItem.category === opt.id
                              ? 'bg-[var(--accent)] text-white'
                              : 'border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:border-[var(--accent)]'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Primary Action Buttons */}
                  {isFrameMode ? (
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          const cap = activeItem.is_image ? undefined : captureVideoFrame()
                          onPickFrame('start', activeItem, cap)
                          onClose()
                        }}
                        className={`flex h-9 items-center justify-center gap-1.5 rounded-xl text-xs font-semibold cursor-pointer ${
                          pickerContext === 'start_frame'
                            ? 'bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)]'
                            : 'border border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                        }`}
                      >
                        {activeItem.is_image
                          ? tr('设为首帧', 'Set Start Frame')
                          : tr('截取当前帧为首帧', 'Capture Frame as Start')}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const cap = activeItem.is_image ? undefined : captureVideoFrame()
                          onPickFrame('end', activeItem, cap)
                          onClose()
                        }}
                        className={`flex h-9 items-center justify-center gap-1.5 rounded-xl text-xs font-semibold cursor-pointer ${
                          pickerContext === 'end_frame'
                            ? 'bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)]'
                            : 'border border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                        }`}
                      >
                        {activeItem.is_image
                          ? tr('设为尾帧', 'Set End Frame')
                          : tr('截取当前帧为尾帧', 'Capture Frame as End')}
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={
                        (isImageOnlyContext && !activeItem.is_image) ||
                        (isAudioOnlyContext && !activeItem.is_audio) ||
                        (isVideoOnlyContext && (activeItem.is_image || Boolean(activeItem.is_audio)))
                      }
                      onClick={() => {
                        if (isSelectedInPrompt) {
                          onRemoveFromPrompt(activeItem.path)
                        } else {
                          onAddToPrompt(activeItem)
                        }
                      }}
                      className={`flex h-9 w-full items-center justify-center gap-1.5 rounded-xl text-xs font-semibold transition-colors disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed ${
                        isSelectedInPrompt
                          ? 'border border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                          : 'bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)]'
                      }`}
                    >
                      {isImageOnlyContext && !activeItem.is_image ? (
                        <span>{tr('修图模式仅支持图片素材', 'Image edit supports images only')}</span>
                      ) : isAudioOnlyContext && !activeItem.is_audio ? (
                        <span>{tr('音色克隆仅支持音频素材', 'Voice clone requires an audio clip')}</span>
                      ) : isVideoOnlyContext && (activeItem.is_image || activeItem.is_audio) ? (
                        <span>{tr('视频配音仅支持视频素材', 'Video-to-SFX requires a video file')}</span>
                      ) : isSelectedInPrompt ? (
                        <>
                          <Check className="h-3.5 w-3.5" />
                          <span>{tr('已添加到提示（点击移除）', 'Added to Prompt (Click to Remove)')}</span>
                        </>
                      ) : (
                        <>
                          <Plus className="h-3.5 w-3.5" />
                          <span>
                            {isAudioOnlyContext
                              ? tr('选为参考音色', 'Use as Voice Reference')
                              : isVideoOnlyContext
                                ? tr('选为配音视频', 'Use Video for SFX')
                                : tr('添加到提示', 'Add to Prompt')}
                          </span>
                        </>
                      )}
                    </button>
                  )}
                </div>
              </>
            ) : (
              <div className="flex h-full items-center justify-center text-xs text-[var(--text-muted)]">
                {tr('从左侧或中间选择素材进行预览', 'Select an asset to preview')}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
