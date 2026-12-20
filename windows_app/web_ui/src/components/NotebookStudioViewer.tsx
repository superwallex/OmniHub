import { createTr } from '../i18n'
import React, { useState } from 'react'
import {
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CloudUpload,
  Copy,
  ExternalLink,
  Film,
  FolderOpen,
  RotateCw,
  Volume2,
  X,
  XCircle,
} from 'lucide-react'
import type { NotebookStudioOutput } from '../types'
import { copyToClipboard, invokeAction } from '../api'

interface Props {
  notebookId: string
  output: NotebookStudioOutput | null
  isEn: boolean
  language?: string
  onClose: () => void
}

interface MindNode {
  label: string
  children?: MindNode[]
}

const MindTreeBranch: React.FC<{ node: MindNode; depth?: number }> = ({ node, depth = 0 }) => {
  const [expanded, setExpanded] = useState(true)
  const hasChildren = Array.isArray(node.children) && node.children.length > 0
  return (
    <div className={depth > 0 ? 'ml-4 border-l border-[var(--border)] pl-3' : ''}>
      <div className="my-1 flex items-center gap-1.5">
        {hasChildren ? (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex h-5 w-5 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </button>
        ) : (
          <span className="inline-block h-1.5 w-1.5 rounded-full bg-[var(--accent)] ml-1.5 mr-1.5" />
        )}
        <span
          className={`rounded-lg px-2.5 py-1 text-xs ${
            depth === 0
              ? 'bg-[var(--accent)] font-semibold text-white'
              : depth === 1
                ? 'bg-[var(--bg-card)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-card)]'
                : 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
          }`}
        >
          {node.label}
        </span>
      </div>
      {hasChildren && expanded && (
        <div>
          {node.children!.map((ch, idx) => (
            <MindTreeBranch key={`${ch.label}-${idx}`} node={ch} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  )
}

export const NotebookStudioViewer: React.FC<Props> = ({ notebookId, output, isEn, language, onClose }) => {
  const tr = createTr(language ?? (isEn ? 'en' : 'zh'))
  const [slideIdx, setSlideIdx] = useState(0)
  const [cardIdx, setCardIdx] = useState(0)
  const [cardFlipped, setCardFlipped] = useState(false)
  const [quizChoices, setQuizChoices] = useState<Record<number, number>>({})
  const [syncing, setSyncing] = useState(false)
  const [copied, setCopied] = useState(false)

  if (!output) return null

  const structured = output.structured

  const handleSync = async () => {
    setSyncing(true)
    try {
      await invokeAction('notebook_sync_studio_drive', {
        notebook_id: notebookId,
        output_id: output.id,
      })
    } finally {
      setSyncing(false)
    }
  }

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="anim-dialog flex h-[min(84vh,740px)] w-[min(92vw,880px)] flex-col overflow-hidden rounded-2xl bg-[var(--bg-card)] shadow-[var(--shadow-float)]"
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
          <div className="min-w-0">
            <h2 className="truncate text-[15px] font-semibold text-[var(--text-primary)]">{output.title}</h2>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {output.type === 'video_overview' && output.status === 'completed' && (
              <button
                type="button"
                disabled={syncing}
                onClick={async () => {
                  setSyncing(true)
                  try {
                    await invokeAction('notebook_send_video_to_media_studio', {
                      notebook_id: notebookId,
                      output_id: output.id,
                    })
                    onClose()
                  } finally {
                    setSyncing(false)
                  }
                }}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
              >
                <Film className="h-3.5 w-3.5" />
                {syncing ? tr('发送中...', 'Sending...') : tr('送入媒体创作', 'Send to Media Studio')}
              </button>
            )}

            {output.markdown && (
              <button
                type="button"
                onClick={() => {
                  copyToClipboard(output.markdown, tr('已复制', 'Copied'))
                  setCopied(true)
                  setTimeout(() => setCopied(false), 1500)
                }}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
              >
                <Copy className="h-3.5 w-3.5" />
                {copied ? tr('已复制', 'Copied') : tr('复制', 'Copy')}
              </button>
            )}

            {output.drive_synced && output.drive_web_link ? (
              <button
                type="button"
                onClick={() => invokeAction('open_url', { url: output.drive_web_link })}
                className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--success-soft)] px-2.5 text-xs font-medium text-[var(--success)] cursor-pointer"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                {tr('云盘查看', 'Open Drive')}
              </button>
            ) : output.status === 'completed' ? (
              <button
                type="button"
                disabled={syncing}
                onClick={handleSync}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
              >
                <CloudUpload className="h-3.5 w-3.5 text-[var(--accent)]" />
                {syncing ? tr('同步中...', 'Syncing...') : tr('同步云盘', 'Sync Drive')}
              </button>
            ) : null}

            {output.output_path && (
              <button
                type="button"
                onClick={() => invokeAction('reveal_research_file', { path: output.output_path })}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] cursor-pointer"
              >
                <FolderOpen className="h-3.5 w-3.5" />
                {tr('定位文件', 'Reveal')}
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 overflow-y-auto bg-[var(--bg-app)] p-6">
          {output.error && (
            <div className="mb-4 rounded-xl bg-[var(--danger-soft)] px-4 py-3 text-xs text-[var(--danger)]">
              {output.error}
            </div>
          )}

          {/* 1. Audio Overview */}
          {output.type === 'audio_overview' && (
            <div className="flex flex-col gap-4">
              {output.audio_url ? (
                <div className="flex flex-col gap-2 rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
                    <Volume2 className="h-4 w-4 text-[var(--accent)]" />
                    <span>{tr('音频概览播放器', 'Audio Overview Player')}</span>
                  </div>
                  <audio controls src={output.audio_url} className="w-full" />
                </div>
              ) : output.audio_note ? (
                <div className="rounded-xl bg-[var(--warning-soft)] px-4 py-2.5 text-xs text-[var(--warning)]">
                  {output.audio_note}
                </div>
              ) : null}
              <pre className="whitespace-pre-wrap break-words rounded-2xl bg-[var(--bg-card)] p-5 font-sans text-[13px] leading-relaxed text-[var(--text-primary)] shadow-[var(--shadow-card)] selectable">
                {output.markdown}
              </pre>
            </div>
          )}

          {/* 2. Video Overview */}
          {output.type === 'video_overview' && structured && Array.isArray(structured.scenes) ? (
            <div className="flex flex-col gap-3">
              {structured.scenes.map((sc: any, idx: number) => (
                <div
                  key={idx}
                  className="rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]"
                >
                  <div className="mb-2 flex items-center justify-between text-xs font-semibold text-[var(--accent)]">
                    <span>
                      {tr(`镜头 ${sc.index || idx + 1}`, `Scene ${sc.index || idx + 1}`)}
                    </span>
                    <span className="font-mono text-[var(--text-muted)]">{sc.duration || '5s'}</span>
                  </div>
                  <div className="text-[13px] font-medium text-[var(--text-primary)]">{sc.visual_prompt}</div>
                  {sc.narration && (
                    <div className="mt-2 rounded-lg bg-[var(--bg-subtle)] px-3 py-2 text-xs text-[var(--text-secondary)]">
                      {tr('旁白：', 'Narration: ')}
                      {sc.narration}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : output.type === 'slides' && Array.isArray(structured) && structured.length > 0 ? (
            /* 3. Slides */
            (() => {
              const idx = Math.min(slideIdx, structured.length - 1)
              const sl = structured[idx]
              return (
                <div className="flex flex-col gap-4">
                  <div className="flex min-h-[300px] flex-col justify-between rounded-2xl bg-[var(--bg-card)] p-7 shadow-[var(--shadow-card)]">
                    <div>
                      <div className="text-[11px] font-mono text-[var(--text-muted)]">
                        {idx + 1} / {structured.length}
                      </div>
                      <h3 className="mt-2 text-xl font-bold text-[var(--text-primary)]">{sl.title}</h3>
                      <ul className="mt-4 flex flex-col gap-2.5 text-sm leading-relaxed text-[var(--text-primary)]">
                        {(sl.bullets || []).map((b: string, i: number) => (
                          <li key={i} className="flex items-start gap-2">
                            <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--accent)]" />
                            <span>{b}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    {sl.note && (
                      <div className="mt-6 border-t border-[var(--border)] pt-3 text-xs text-[var(--text-secondary)]">
                        {sl.note}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center justify-center gap-3">
                    <button
                      type="button"
                      disabled={idx <= 0}
                      onClick={() => setSlideIdx((v) => Math.max(0, v - 1))}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                      {tr('上一页', 'Prev')}
                    </button>
                    <button
                      type="button"
                      disabled={idx >= structured.length - 1}
                      onClick={() => setSlideIdx((v) => Math.min(structured.length - 1, v + 1))}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                    >
                      {tr('下一页', 'Next')}
                      <ChevronRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              )
            })()
          ) : output.type === 'mind_map' && structured && typeof structured === 'object' && structured.label ? (
            /* 4. Mind Map */
            <div className="rounded-2xl bg-[var(--bg-card)] p-5 shadow-[var(--shadow-card)]">
              <MindTreeBranch node={structured} />
            </div>
          ) : output.type === 'flashcards' && Array.isArray(structured) && structured.length > 0 ? (
            /* 5. Flashcards */
            (() => {
              const idx = Math.min(cardIdx, structured.length - 1)
              const fc = structured[idx]
              return (
                <div className="mx-auto flex max-w-[540px] flex-col items-center gap-4 pt-4">
                  <button
                    type="button"
                    onClick={() => setCardFlipped((v) => !v)}
                    className="flex min-h-[250px] w-full flex-col items-center justify-center gap-3 rounded-2xl bg-[var(--bg-card)] p-8 text-center shadow-[var(--shadow-card)] transition-all hover:ring-2 hover:ring-[var(--accent)]/40 cursor-pointer"
                  >
                    <span className="text-[11px] font-medium text-[var(--accent)]">
                      {cardFlipped ? tr('答案 / 解析', 'Answer') : fc.tag || tr('问题（点击翻面）', 'Question (Click to flip)')}
                    </span>
                    <div className="text-base font-semibold leading-relaxed text-[var(--text-primary)]">
                      {cardFlipped ? fc.back : fc.front}
                    </div>
                    <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)]">
                      <RotateCw className="h-3 w-3" />
                      {tr('点击翻转', 'Flip')}
                    </span>
                  </button>
                  <div className="flex items-center gap-3 text-xs">
                    <button
                      type="button"
                      disabled={idx <= 0}
                      onClick={() => {
                        setCardIdx((v) => Math.max(0, v - 1))
                        setCardFlipped(false)
                      }}
                      className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                    >
                      {tr('上一张', 'Prev')}
                    </button>
                    <span className="font-mono text-[var(--text-secondary)]">
                      {idx + 1} / {structured.length}
                    </span>
                    <button
                      type="button"
                      disabled={idx >= structured.length - 1}
                      onClick={() => {
                        setCardIdx((v) => Math.min(structured.length - 1, v + 1))
                        setCardFlipped(false)
                      }}
                      className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                    >
                      {tr('下一张', 'Next')}
                    </button>
                  </div>
                </div>
              )
            })()
          ) : output.type === 'quiz' && Array.isArray(structured) && structured.length > 0 ? (
            /* 6. Interactive Quiz */
            <div className="flex flex-col gap-4">
              {structured.map((q: any, qIdx: number) => {
                const picked = quizChoices[qIdx]
                const answered = picked !== undefined
                const correctIdx = Number(q.answer_index ?? 0)
                return (
                  <div key={qIdx} className="rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
                    <div className="text-[13.5px] font-semibold text-[var(--text-primary)]">
                      {qIdx + 1}. {q.question}
                    </div>
                    <div className="mt-3 flex flex-col gap-1.5">
                      {(q.options || []).map((opt: string, oIdx: number) => {
                        const isPicked = picked === oIdx
                        const isCorrect = oIdx === correctIdx
                        let cls = 'bg-[var(--bg-subtle)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
                        if (answered) {
                          if (isCorrect) cls = 'bg-[var(--success-soft)] text-[var(--success)] font-semibold'
                          else if (isPicked) cls = 'bg-[var(--danger-soft)] text-[var(--danger)]'
                        }
                        return (
                          <button
                            key={oIdx}
                            type="button"
                            onClick={() => setQuizChoices((prev) => ({ ...prev, [qIdx]: oIdx }))}
                            className={`flex items-center justify-between rounded-xl px-3 py-2 text-left text-xs transition-colors cursor-pointer ${cls}`}
                          >
                            <span>{opt}</span>
                            {answered && isCorrect && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />}
                            {answered && isPicked && !isCorrect && <XCircle className="h-3.5 w-3.5 shrink-0" />}
                          </button>
                        )
                      })}
                    </div>
                    {answered && q.explanation && (
                      <div className="mt-2.5 rounded-lg bg-[var(--bg-subtle)]/70 px-3 py-2 text-xs text-[var(--text-secondary)]">
                        {q.explanation}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          ) : output.type === 'infographic' && structured && typeof structured === 'object' ? (
            /* 7. Infographic */
            <div className="flex flex-col gap-4">
              <div className="rounded-2xl bg-[var(--bg-card)] p-5 shadow-[var(--shadow-card)]">
                <h3 className="text-lg font-bold text-[var(--text-primary)]">{structured.headline}</h3>
                {structured.subtitle && (
                  <p className="mt-1 text-xs text-[var(--text-secondary)]">{structured.subtitle}</p>
                )}
                {Array.isArray(structured.metrics) && structured.metrics.length > 0 && (
                  <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {structured.metrics.map((m: any, i: number) => (
                      <div key={i} className="rounded-xl bg-[var(--bg-subtle)] p-3">
                        <div className="text-[11px] text-[var(--text-muted)]">{m.label}</div>
                        <div className="mt-1 text-base font-bold text-[var(--accent)]">{m.value}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {(structured.sections || []).map((sec: any, i: number) => (
                  <div key={i} className="rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)]">
                    <div className="text-[13px] font-semibold text-[var(--text-primary)]">{sec.title}</div>
                    <ul className="mt-2 flex flex-col gap-1.5 text-xs text-[var(--text-secondary)]">
                      {(sec.points || []).map((pt: string, j: number) => (
                        <li key={j} className="flex items-start gap-2">
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--accent)]" />
                          <span>{pt}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
              {structured.takeaway && (
                <div className="rounded-2xl bg-[var(--accent-soft)] px-4 py-3 text-xs font-medium text-[var(--accent)]">
                  {structured.takeaway}
                </div>
              )}
            </div>
          ) : output.type !== 'audio_overview' ? (
            /* 8. Report & Generic Markdown Fallback */
            <pre className="whitespace-pre-wrap break-words rounded-2xl bg-[var(--bg-card)] p-5 font-sans text-[13px] leading-relaxed text-[var(--text-primary)] shadow-[var(--shadow-card)] selectable">
              {output.markdown || output.step_text}
            </pre>
          ) : null}
        </div>
      </div>
    </div>
  )
}
