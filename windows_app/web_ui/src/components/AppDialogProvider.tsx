import { createTr } from '../i18n'
import React, { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react'

export type DialogTone = 'info' | 'success' | 'warning' | 'error' | 'danger'

export interface AlertDialogOptions {
  title?: string
  message: string
  tone?: DialogTone
  confirmLabel?: string
  actionLabel?: string
  onAction?: () => void
}

export interface ConfirmDialogOptions {
  title?: string
  message: string
  tone?: 'info' | 'warning' | 'danger'
  confirmLabel?: string
  cancelLabel?: string
}

type QueueItem =
  | {
      kind: 'alert'
      options: AlertDialogOptions
      resolve: () => void
    }
  | {
      kind: 'confirm'
      options: ConfirmDialogOptions
      resolve: (ok: boolean) => void
    }

interface AppDialogContextValue {
  showAlert: (options: AlertDialogOptions | string) => Promise<void>
  showConfirm: (options: ConfirmDialogOptions | string) => Promise<boolean>
  hasOpenDialog: boolean
}

const AppDialogContext = createContext<AppDialogContextValue | null>(null)

export function useAppDialog(): AppDialogContextValue {
  const ctx = useContext(AppDialogContext)
  if (!ctx) {
    throw new Error('useAppDialog must be used within AppDialogProvider')
  }
  return ctx
}

export function AppDialogProvider({
  language,
  children,
}: {
  language?: string
  children: React.ReactNode
}) {
  const isEn = language === 'en'
  const tr = useCallback((zh: string, en: string) => createTr(language)(zh, en), [language])

  const [queue, setQueue] = useState<QueueItem[]>([])
  const current = queue[0] || null
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const pressedOutsideRef = useRef(false)
  const titleId = useId()

  const showAlert = useCallback((input: AlertDialogOptions | string) => {
    const options: AlertDialogOptions = typeof input === 'string' ? { message: input } : input
    return new Promise<void>((resolve) => {
      setQueue((prev) => [...prev, { kind: 'alert', options, resolve }])
    })
  }, [])

  const showConfirm = useCallback((input: ConfirmDialogOptions | string) => {
    const options: ConfirmDialogOptions = typeof input === 'string' ? { message: input } : input
    return new Promise<boolean>((resolve) => {
      setQueue((prev) => [...prev, { kind: 'confirm', options, resolve }])
    })
  }, [])

  const finishCurrent = useCallback((confirmed: boolean) => {
    setQueue((prev) => {
      const [head, ...rest] = prev
      if (head) {
        if (head.kind === 'alert') {
          head.resolve()
        } else {
          head.resolve(confirmed)
        }
      }
      return rest
    })
  }, [])

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (current && !dlg.open) {
      dlg.showModal()
    } else if (!current && dlg.open) {
      dlg.close()
    }
  }, [current])

  const isPointerOutside = (e: React.PointerEvent<HTMLDialogElement>) => {
    const dlg = dialogRef.current
    if (!dlg) return false
    const r = dlg.getBoundingClientRect()
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
  }

  const tone: DialogTone = current?.options.tone || (current?.kind === 'confirm' ? 'warning' : 'info')

  const defaultTitle =
    current?.kind === 'confirm'
      ? tr('确认操作', 'Confirm')
      : tone === 'error' || tone === 'danger'
        ? tr('提示', 'Notice')
        : tone === 'success'
          ? tr('完成', 'Done')
          : tone === 'warning'
            ? tr('注意', 'Warning')
            : tr('提示', 'Notice')

  const iconNode =
    tone === 'error' || tone === 'danger' ? (
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--danger-soft)] text-[var(--danger)]">
        <XCircle className="h-4 w-4" />
      </span>
    ) : tone === 'warning' ? (
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--warning-soft)] text-[var(--warning)]">
        <AlertTriangle className="h-4 w-4" />
      </span>
    ) : tone === 'success' ? (
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--success-soft)] text-[var(--success)]">
        <CheckCircle2 className="h-4 w-4" />
      </span>
    ) : (
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent)]">
        <Info className="h-4 w-4" />
      </span>
    )

  return (
    <AppDialogContext.Provider value={{ showAlert, showConfirm, hasOpenDialog: Boolean(current) }}>
      {children}
      <dialog
        ref={dialogRef}
        {...({ closedby: 'any' } as Record<string, string>)}
        aria-labelledby={titleId}
        onCancel={(e) => {
          e.preventDefault()
          finishCurrent(false)
        }}
        onPointerDown={(e) => {
          pressedOutsideRef.current = isPointerOutside(e)
        }}
        onPointerUp={(e) => {
          if (pressedOutsideRef.current && isPointerOutside(e)) {
            pressedOutsideRef.current = false
            finishCurrent(false)
          }
          pressedOutsideRef.current = false
        }}
        className="m-auto w-[min(92vw,420px)] max-w-none overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-2xl"
      >
        {current && (
          <>
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
              <div className="flex items-center gap-2.5">
                {iconNode}
                <h2 id={titleId} className="text-sm font-bold text-[var(--text-primary)]">
                  {current.options.title || defaultTitle}
                </h2>
              </div>
              <button
                type="button"
                aria-label={tr('关闭', 'Close')}
                onClick={() => finishCurrent(false)}
                className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="px-5 py-4 text-xs leading-relaxed text-[var(--text-secondary)] whitespace-pre-wrap selectable">
              {current.options.message}
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] bg-[var(--bg-subtle)]/35 px-5 py-3">
              {current.kind === 'confirm' ? (
                <>
                  <button
                    type="button"
                    onClick={() => finishCurrent(false)}
                    className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    {current.options.cancelLabel || tr('取消', 'Cancel')}
                  </button>
                  <button
                    type="button"
                    autoFocus
                    onClick={() => finishCurrent(true)}
                    className={`inline-flex h-8 items-center rounded-lg px-4 text-xs font-semibold text-white cursor-pointer ${
                      tone === 'danger'
                        ? 'bg-[var(--danger)] hover:opacity-90'
                        : 'bg-[var(--accent)] hover:bg-[var(--accent-hover)]'
                    }`}
                  >
                    {current.options.confirmLabel || tr('确定', 'Confirm')}
                  </button>
                </>
              ) : (
                <>
                  {current.options.actionLabel && current.options.onAction && (
                    <button
                      type="button"
                      onClick={() => {
                        const cb = current.options.onAction
                        finishCurrent(false)
                        cb?.()
                      }}
                      className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3.5 text-xs font-medium text-[var(--accent)] hover:border-[var(--accent)] cursor-pointer"
                    >
                      {current.options.actionLabel}
                    </button>
                  )}
                  <button
                    type="button"
                    autoFocus
                    onClick={() => finishCurrent(true)}
                    className="inline-flex h-8 items-center rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                  >
                    {current.options.confirmLabel || tr('确定', 'OK')}
                  </button>
                </>
              )}
            </div>
          </>
        )}
      </dialog>
    </AppDialogContext.Provider>
  )
}
