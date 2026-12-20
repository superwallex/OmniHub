import { createTr } from '../i18n'
import React, { useRef, useState } from 'react'
import {
  ArrowRight,
  Check,
  FileText,
  Film,
  Globe,
  HardDrive,
  Search,
  Sparkles,
  Upload,
  X,
} from 'lucide-react'
import type { AppState } from '../types'
import { invokeAction, uploadResearchAttachment } from '../api'

interface Props {
  open: boolean
  notebookId: string
  state: AppState
  onClose: () => void
  onNeedKey: () => void
}

type SourceTab = 'upload' | 'url' | 'media' | 'drive' | 'text'

export const AddSourceModal: React.FC<Props> = ({ open, notebookId, state, onClose, onNeedKey }) => {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)

  const [sourceTab, setSourceTab] = useState<SourceTab>('upload')
  const [webQuery, setWebQuery] = useState('')
  const [webMode, setWebMode] = useState<'fast' | 'deep'>('fast')
  const [urlDraft, setUrlDraft] = useState('')
  const [textTitle, setTextTitle] = useState('')
  const [textBody, setTextBody] = useState('')
  const [uploading, setUploading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errMsg, setErrMsg] = useState('')
  const [selectedMedia, setSelectedMedia] = useState<string[]>([])
  const fileInputRef = useRef<HTMLInputElement>(null)

  if (!open) return null

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setErrMsg('')
    setUploading(true)
    try {
      for (const f of Array.from(files)) {
        const up = await uploadResearchAttachment(f)
        if (!up.ok || !up.path) {
          setErrMsg(up.error || tr('文件上传失败', 'Upload failed'))
          continue
        }
        const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_add_file_source', {
          notebook_id: notebookId,
          path: up.path,
        })
        if (res?.ok === false) {
          setErrMsg(res.message || tr('添加文件失败', 'Failed to add file'))
          return
        }
      }
      onClose()
    } finally {
      setUploading(false)
    }
  }

  const handleWebSearch = async () => {
    const q = webQuery.trim()
    if (!q || submitting) return
    if (!state.ai_studio_key_configured) {
      onNeedKey()
      return
    }
    setErrMsg('')
    setSubmitting(true)
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_add_web_source', {
        notebook_id: notebookId,
        query: q,
        mode: webMode,
      })
      if (res?.ok === false) {
        setErrMsg(res.message || tr('检索失败', 'Search failed'))
      } else {
        setWebQuery('')
        onClose()
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleAddUrl = async () => {
    const u = urlDraft.trim()
    if (!u || submitting) return
    setErrMsg('')
    setSubmitting(true)
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_add_url_source', {
        notebook_id: notebookId,
        url: u,
      })
      if (res?.ok === false) {
        setErrMsg(res.message || tr('添加链接失败', 'Failed to add URL'))
      } else {
        setUrlDraft('')
        onClose()
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleAddText = async () => {
    const body = textBody.trim()
    if (!body || submitting) return
    setErrMsg('')
    setSubmitting(true)
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_add_text_source', {
        notebook_id: notebookId,
        title: textTitle.trim(),
        content: body,
        kind: 'text',
      })
      if (res?.ok === false) {
        setErrMsg(res.message || tr('添加文字失败', 'Failed to add text'))
      } else {
        setTextTitle('')
        setTextBody('')
        onClose()
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleAddSelectedMedia = async () => {
    if (selectedMedia.length === 0 || submitting) return
    setErrMsg('')
    setSubmitting(true)
    try {
      for (const p of selectedMedia) {
        const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_add_media_source', {
          notebook_id: notebookId,
          path: p,
        })
        if (res?.ok === false) {
          setErrMsg(res.message || tr('导入素材失败', 'Failed to import media'))
          return
        }
      }
      setSelectedMedia([])
      onClose()
    } finally {
      setSubmitting(false)
    }
  }

  const chips: Array<{ id: SourceTab; label: string; icon: React.ReactNode }> = [
    { id: 'upload', label: tr('上传文件', 'Upload File'), icon: <Upload className="h-3.5 w-3.5" /> },
    { id: 'url', label: tr('网站 / YouTube', 'Website / YouTube'), icon: <Globe className="h-3.5 w-3.5" /> },
    { id: 'media', label: tr('本地素材库', 'Media Library'), icon: <Film className="h-3.5 w-3.5" /> },
    { id: 'drive', label: tr('Google 云盘', 'Google Drive'), icon: <HardDrive className="h-3.5 w-3.5" /> },
    { id: 'text', label: tr('复制的文字', 'Copied Text'), icon: <FileText className="h-3.5 w-3.5" /> },
  ]

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="anim-dialog flex w-full max-w-[660px] flex-col gap-4 rounded-2xl bg-[var(--bg-card)] p-6 shadow-[var(--shadow-float)]"
      >
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-[17px] font-semibold tracking-tight text-[var(--text-primary)]">
            {tr('添加参考来源', 'Add Sources')}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Web Search Source Strip */}
        <div className="flex flex-col gap-2 rounded-xl border border-[var(--border)] p-3">
          <div className="flex items-center gap-2">
            <Search className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
            <input
              type="text"
              value={webQuery}
              onChange={(e) => setWebQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void handleWebSearch()
              }}
              placeholder={tr('在网络中搜索新来源...', 'Discover sources from the web...')}
              className="h-8 min-w-0 flex-1 bg-transparent text-[13px] text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
            />
          </div>
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setWebMode('fast')}
                className={`inline-flex h-7 items-center gap-1 rounded-lg px-2.5 text-xs font-medium cursor-pointer ${
                  webMode === 'fast'
                    ? 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-nav-active)]'
                    : 'text-[var(--text-secondary)]'
                }`}
              >
                <Globe className="h-3 w-3" />
                {tr('快速搜索', 'Fast Search')}
              </button>
              <button
                type="button"
                onClick={() => setWebMode('deep')}
                className={`inline-flex h-7 items-center gap-1 rounded-lg px-2.5 text-xs font-medium cursor-pointer ${
                  webMode === 'deep'
                    ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-[var(--shadow-nav-active)]'
                    : 'text-[var(--text-secondary)]'
                }`}
              >
                <Sparkles className="h-3 w-3" />
                {tr('深度调研', 'Deep Research')}
              </button>
            </div>
            <button
              type="button"
              disabled={!webQuery.trim() || submitting}
              onClick={handleWebSearch}
              className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[var(--accent)] text-white disabled:opacity-40 cursor-pointer"
            >
              {submitting ? (
                <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent" />
              ) : (
                <ArrowRight className="h-3.5 w-3.5" />
              )}
            </button>
          </div>
        </div>

        {/* 5 Source Type Pills */}
        <div className="flex flex-wrap items-center justify-center gap-2">
          {chips.map((c) => {
            const active = sourceTab === c.id
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  setSourceTab(c.id)
                  setErrMsg('')
                }}
                className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-3 text-xs font-medium transition-all cursor-pointer ${
                  active
                    ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                    : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
                }`}
              >
                {c.icon}
                <span>{c.label}</span>
              </button>
            )
          })}
        </div>

        {errMsg && (
          <div className="rounded-xl bg-[var(--danger-soft)] px-3.5 py-2 text-xs text-[var(--danger)]">{errMsg}</div>
        )}

        {/* Active Tab Body */}
        {sourceTab === 'upload' && (
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              void handleFiles(e.dataTransfer.files)
            }}
            onClick={() => !uploading && fileInputRef.current?.click()}
            className="flex min-h-[168px] flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/45 p-6 text-center hover:border-[var(--accent)] cursor-pointer"
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".pdf,.md,.txt,.csv,.json,.srt,.png,.jpg,.jpeg,.webp,.mp4,.mov,.mp3,.wav"
              className="hidden"
              onChange={(e) => {
                void handleFiles(e.target.files)
                e.target.value = ''
              }}
            />
            <Upload className="h-6 w-6 text-[var(--accent)]" />
            <div className="text-[13px] font-medium text-[var(--text-primary)]">
              {uploading ? tr('正在导入文件...', 'Uploading...') : tr('拖放文件到此处，或点击选择文件', 'Drop files here or click to browse')}
            </div>
            <div className="text-[11.5px] text-[var(--text-muted)]">
              PDF, Markdown, TXT, SRT, 图片, 音频, 视频
            </div>
          </div>
        )}

        {sourceTab === 'url' && (
          <div className="flex flex-col gap-3 pt-1">
            <input
              type="text"
              value={urlDraft}
              onChange={(e) => setUrlDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void handleAddUrl()
              }}
              placeholder="https://..."
              className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 font-mono text-xs outline-none focus:border-[var(--accent)]"
            />
            <div className="flex justify-end">
              <button
                type="button"
                disabled={!urlDraft.trim() || submitting}
                onClick={handleAddUrl}
                className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
              >
                {submitting ? tr('添加中...', 'Adding...') : tr('添加网址', 'Insert URL')}
              </button>
            </div>
          </div>
        )}

        {sourceTab === 'text' && (
          <div className="flex flex-col gap-2.5 pt-1">
            <input
              type="text"
              value={textTitle}
              onChange={(e) => setTextTitle(e.target.value)}
              placeholder={tr('来源名称（可选）', 'Title (optional)')}
              className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs outline-none focus:border-[var(--accent)]"
            />
            <textarea
              rows={5}
              value={textBody}
              onChange={(e) => setTextBody(e.target.value)}
              placeholder={tr('粘贴要分析的资料正文或剧本段落...', 'Paste text content here...')}
              className="w-full resize-none rounded-lg border border-[var(--border)] bg-[var(--bg-input)] p-3 text-xs leading-relaxed outline-none focus:border-[var(--accent)]"
            />
            <div className="flex justify-end">
              <button
                type="button"
                disabled={!textBody.trim() || submitting}
                onClick={handleAddText}
                className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
              >
                {submitting ? tr('添加中...', 'Adding...') : tr('添加到来源', 'Add Source')}
              </button>
            </div>
          </div>
        )}

        {sourceTab === 'media' && (
          <div className="flex flex-col gap-3 pt-1">
            {state.local_media_items.length === 0 ? (
              <div className="py-8 text-center text-xs text-[var(--text-muted)]">
                {tr('本地素材库暂无视频或图片', 'No local media assets yet')}
              </div>
            ) : (
              <>
                <div className="grid max-h-[210px] grid-cols-3 gap-2 overflow-y-auto sm:grid-cols-4">
                  {state.local_media_items.map((it) => {
                    const checked = selectedMedia.includes(it.path)
                    return (
                      <button
                        key={it.path}
                        type="button"
                        onClick={() =>
                          setSelectedMedia((prev) =>
                            prev.includes(it.path) ? prev.filter((x) => x !== it.path) : [...prev, it.path].slice(0, 6),
                          )
                        }
                        className={`relative overflow-hidden rounded-xl border bg-[var(--bg-input)] text-left cursor-pointer ${
                          checked ? 'border-[var(--accent)] ring-1 ring-[var(--accent)]' : 'border-[var(--border)]'
                        }`}
                      >
                        <div className="h-16 w-full bg-black/15">
                          {it.is_image ? (
                            <img src={it.url} alt={it.filename} className="h-full w-full object-cover" />
                          ) : (
                            <video src={it.url} muted preload="metadata" className="h-full w-full object-cover" />
                          )}
                        </div>
                        <div className="truncate px-2 py-1 text-[10.5px] font-medium">{it.filename}</div>
                        {checked && (
                          <span className="absolute right-1.5 top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-[var(--accent)] text-white">
                            <Check className="h-2.5 w-2.5" />
                          </span>
                        )}
                      </button>
                    )
                  })}
                </div>
                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={selectedMedia.length === 0 || submitting}
                    onClick={handleAddSelectedMedia}
                    className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white disabled:opacity-45 cursor-pointer"
                  >
                    {submitting
                      ? tr('导入中...', 'Importing...')
                      : tr(`导入已选 (${selectedMedia.length})`, `Import (${selectedMedia.length})`)}
                  </button>
                </div>
              </>
            )}
          </div>
        )}

        {sourceTab === 'drive' && (
          <div className="flex flex-col items-center gap-3 py-5 text-center text-xs">
            <HardDrive className="h-6 w-6 text-[var(--accent)]" />
            <div className="text-[var(--text-primary)]">
              {state.drive_config_ready
                ? tr('Google 云盘已连接（MyDrive/OmniHub/Research）', 'Google Drive connected (MyDrive/OmniHub/Research)')
                : tr('未授权 Google 云盘，请在「设置 → 存储」完成授权', 'Authorize Google Drive in Settings -> Storage')}
            </div>
            <button
              type="button"
              onClick={() => {
                onClose()
                void invokeAction('open_notebooklm_window', { url: 'https://notebooklm.google.com' })
              }}
              className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white cursor-pointer"
            >
              {tr('前往官方 NotebookLM 导入云盘', 'Open Official NotebookLM for Drive')}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
