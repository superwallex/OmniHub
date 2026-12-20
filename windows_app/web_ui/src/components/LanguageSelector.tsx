import { useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, Globe } from 'lucide-react'
import { invokeAction } from '../api'
import { SUPPORTED_LANGUAGES, getLanguageLabel, normalizeLanguage, type AppLanguage } from '../i18n'

export function LanguageSelector({
  language,
  compact = false,
  direction = 'down',
  align = 'right',
  className = '',
}: {
  language?: string | null
  compact?: boolean
  direction?: 'up' | 'down'
  align?: 'left' | 'right'
  className?: string
}) {
  const current = normalizeLanguage(language)
  const [open, setOpen] = useState(false)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const selectLang = (code: AppLanguage) => {
    setOpen(false)
    if (code === current) return
    void invokeAction('set_language', { language: code })
  }

  const posClass =
    direction === 'up'
      ? `bottom-full mb-1.5 anim-pop-up ${align === 'left' ? 'left-0' : 'right-0'}`
      : `top-full mt-1.5 anim-pop-down ${align === 'left' ? 'left-0' : 'right-0'}`

  return (
    <div ref={wrapRef} className={`relative inline-flex ${className}`}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        title="Language"
        className={`inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] transition-colors hover:border-[var(--accent)] cursor-pointer ${
          compact ? 'h-6 px-2 text-[11px] font-medium' : 'h-8 px-3 text-xs font-medium'
        }`}
      >
        <Globe className={compact ? 'h-3 w-3 shrink-0 text-[var(--text-secondary)]' : 'h-3.5 w-3.5 shrink-0 text-[var(--text-secondary)]'} />
        <span className="whitespace-nowrap">{getLanguageLabel(current)}</span>
        <ChevronDown className={compact ? 'h-3 w-3 shrink-0 text-[var(--text-muted)]' : 'h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]'} />
      </button>

      {open && (
        <div
          role="listbox"
          className={`absolute z-50 min-w-[144px] rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1 shadow-[var(--shadow-float)] ${posClass}`}
        >
          {SUPPORTED_LANGUAGES.map((item) => {
            const active = item.code === current
            return (
              <button
                key={item.code}
                type="button"
                role="option"
                aria-selected={active}
                onClick={() => selectLang(item.code)}
                className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors cursor-pointer ${
                  active
                    ? 'bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                    : 'text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
                }`}
              >
                <span className="whitespace-nowrap">{item.label}</span>
                {active && <Check className="h-3.5 w-3.5 shrink-0" />}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
