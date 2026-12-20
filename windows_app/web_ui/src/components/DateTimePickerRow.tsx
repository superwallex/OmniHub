import { createTr } from '../i18n'
import React from 'react'

export function toLocalDatetimeInputValue(ms: number): string {
  const d = new Date(ms)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

export function nextClockTimestamp(hour: number, minute: number): number {
  const now = new Date()
  const target = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hour, minute, 0, 0)
  if (target.getTime() <= now.getTime() + 60 * 1000) {
    target.setDate(target.getDate() + 1)
  }
  return target.getTime()
}

export function DateTimePickerRow({
  value,
  onChange,
  isEn,
  language,
}: {
  value: string
  onChange: (nextVal: string) => void
  isEn: boolean
  language?: string
}) {
  const tr = createTr(language ?? (isEn ? 'en' : 'zh'))
  const minStr = toLocalDatetimeInputValue(Date.now())

  return (
    <div className="flex flex-col gap-2">
      <input
        type="datetime-local"
        min={minStr}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
      />
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => onChange(toLocalDatetimeInputValue(Date.now() + 30 * 60 * 1000))}
          className="rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
        >
          {tr('+30分钟', '+30m')}
        </button>
        <button
          type="button"
          onClick={() => onChange(toLocalDatetimeInputValue(Date.now() + 60 * 60 * 1000))}
          className="rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
        >
          {tr('+1小时', '+1h')}
        </button>
        <button
          type="button"
          onClick={() => onChange(toLocalDatetimeInputValue(nextClockTimestamp(23, 30)))}
          className="rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
        >
          {tr('23:30 启动', '23:30')}
        </button>
        <button
          type="button"
          onClick={() => onChange(toLocalDatetimeInputValue(nextClockTimestamp(2, 0)))}
          className="rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
        >
          {tr('02:00 启动', '02:00')}
        </button>
      </div>
    </div>
  )
}
