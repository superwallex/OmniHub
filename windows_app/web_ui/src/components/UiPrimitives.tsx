import React, { useEffect, useRef, useState } from 'react'
import { ChevronDown, Minus, Plus, Upload, X } from 'lucide-react'

export function Card({
  title,
  right,
  children,
  className = '',
}: {
  title?: React.ReactNode
  right?: React.ReactNode
  children: React.ReactNode
  className?: string
}) {
  return (
    <div
      className={`rounded-2xl bg-[var(--bg-card)] p-4 shadow-[var(--shadow-card)] ${className}`}
    >
      {(title || right) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          {title ? (
            <div className="shrink-0 whitespace-nowrap text-[13.5px] font-semibold tracking-tight text-[var(--text-primary)]">
              {title}
            </div>
          ) : (
            <span />
          )}
          {right && <div className="flex min-w-0 flex-wrap items-center justify-end gap-1.5">{right}</div>}
        </div>
      )}
      {children}
    </div>
  )
}

export function SectionGroup({
  title,
  right,
  children,
  className = '',
}: {
  title?: React.ReactNode
  right?: React.ReactNode
  children: React.ReactNode
  className?: string
}) {
  return (
    <div className={`flex flex-col gap-2 ${className}`}>
      {(title || right) && (
        <div className="flex items-center justify-between gap-2 px-1">
          {title ? (
            <div className="text-[11.5px] font-semibold tracking-wide text-[var(--text-muted)]">
              {title}
            </div>
          ) : (
            <span />
          )}
          {right}
        </div>
      )}
      <div className="overflow-hidden rounded-2xl bg-[var(--bg-card)] shadow-[var(--shadow-card)]">
        {children}
      </div>
    </div>
  )
}

export function SettingRow({
  title,
  description,
  icon,
  children,
  className = '',
}: {
  title: React.ReactNode
  description?: React.ReactNode
  icon?: React.ReactNode
  children?: React.ReactNode
  className?: string
}) {
  return (
    <div
      className={`inset-row flex min-h-[48px] items-center justify-between gap-4 border-b border-[var(--border)] px-4 py-2.5 last:border-b-0 ${className}`}
    >
      <div className="flex min-w-0 flex-1 items-center gap-3">
        {icon && (
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--bg-subtle)] text-[var(--text-secondary)]">
            {icon}
          </span>
        )}
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-medium leading-snug text-[var(--text-primary)]">{title}</div>
          {description && (
            <div className="mt-0.5 text-[11.5px] leading-snug text-[var(--text-muted)]">{description}</div>
          )}
        </div>
      </div>
      {children && <div className="flex shrink-0 items-center gap-2">{children}</div>}
    </div>
  )
}

export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
  className = '',
}: {
  value: T
  onChange: (next: T) => void
  options: Array<{ id: T; label: React.ReactNode; badge?: number }>
  className?: string
}) {
  return (
    <div className={`inline-flex items-center gap-0.5 rounded-[10px] bg-[var(--seg-bg)] p-0.5 ${className}`}>
      {options.map((opt) => {
        const active = value === opt.id
        return (
          <button
            key={opt.id}
            type="button"
            onClick={() => onChange(opt.id)}
            className={`inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1 text-xs transition-all cursor-pointer whitespace-nowrap ${
              active
                ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                : 'font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <span>{opt.label}</span>
            {opt.badge !== undefined && opt.badge > 0 && (
              <span className="rounded-full bg-[var(--bg-hover)] px-1.5 py-0.2 font-mono text-[10px] text-[var(--text-muted)]">
                {opt.badge}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

export function Badge({
  children,
  tone = 'neutral',
  className = '',
}: {
  children: React.ReactNode
  tone?: 'neutral' | 'accent' | 'success' | 'warning' | 'danger'
  className?: string
}) {
  const toneMap: Record<string, string> = {
    neutral: 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border)]',
    accent: 'bg-[var(--accent-soft)] text-[var(--accent)] border-transparent',
    success: 'bg-[var(--success-soft)] text-[var(--success)] border-transparent',
    warning: 'bg-[var(--warning-soft)] text-[var(--warning)] border-transparent',
    danger: 'bg-[var(--danger-soft)] text-[var(--danger)] border-transparent',
  }
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${toneMap[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

export function ToggleSwitch({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean
  onChange: (next: boolean) => void
  label?: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 text-xs font-medium text-[var(--text-primary)] disabled:opacity-50 cursor-pointer"
    >
      <span
        className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors duration-150 ${
          checked ? 'bg-[var(--switch-on)]' : 'bg-[var(--switch-off)]'
        }`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform duration-150 ${
            checked ? 'translate-x-[18px]' : 'translate-x-[3px]'
          }`}
        />
      </span>
      {label && <span>{label}</span>}
    </button>
  )
}

export function Stepper({
  value,
  min,
  max,
  step = 1,
  onChange,
  widthClass = 'w-20',
}: {
  value: number
  min: number
  max: number
  step?: number
  onChange: (next: number) => void
  widthClass?: string
}) {
  const [draft, setDraft] = useState(String(value))
  useEffect(() => {
    setDraft(String(value))
  }, [value])

  const clamp = (n: number) => Math.max(min, Math.min(max, n))

  const commitDraft = () => {
    const parsed = parseInt(draft.trim(), 10)
    if (Number.isNaN(parsed)) {
      setDraft(String(value))
      return
    }
    const clamped = clamp(parsed)
    setDraft(String(clamped))
    if (clamped !== value) onChange(clamped)
  }

  return (
    <div className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] overflow-hidden h-8">
      <button
        type="button"
        onClick={() => onChange(clamp(value - step))}
        className="flex h-full w-7 items-center justify-center text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
      >
        <Minus className="h-3.5 w-3.5" />
      </button>
      <input
        type="text"
        inputMode="numeric"
        value={draft}
        onChange={(e) => {
          const digits = e.target.value.replace(/[^\d]/g, '')
          setDraft(digits)
          if (digits !== '') {
            const parsed = parseInt(digits, 10)
            if (!Number.isNaN(parsed) && parsed >= min && parsed <= max && parsed !== value) {
              onChange(parsed)
            }
          }
        }}
        onBlur={commitDraft}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            commitDraft()
          } else if (e.key === 'Escape') {
            setDraft(String(value))
          }
        }}
        className={`${widthClass} h-full border-x border-[var(--border)] bg-transparent text-center font-mono text-xs font-medium text-[var(--text-primary)] outline-none`}
      />
      <button
        type="button"
        onClick={() => onChange(clamp(value + step))}
        className="flex h-full w-7 items-center justify-center text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
      >
        <Plus className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

export function Select({
  value,
  onChange,
  options,
  className = '',
}: {
  value: string | number
  onChange: (val: string) => void
  options: Array<{ value: string | number; label: string }>
  className?: string
}) {
  return (
    <div className={`relative inline-flex items-center ${className}`}>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-8 w-full appearance-none rounded-lg border border-[var(--border)] bg-[var(--bg-input)] pl-2.5 pr-7 text-xs font-medium text-[var(--text-primary)] outline-none transition-colors hover:border-[var(--border-strong)] focus:border-[var(--accent)] cursor-pointer"
      >
        {options.map((opt) => (
          <option key={opt.value} value={opt.value} className="bg-[var(--bg-card)] text-[var(--text-primary)]">
            {opt.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
    </div>
  )
}

export function SparklineChart({
  data,
  color,
  label,
  valueText,
}: {
  data: number[]
  color: string
  label: string
  valueText: string
}) {
  const pts = data.length >= 2 ? data : [0, 0]
  const w = 180
  const h = 38
  const stepX = w / Math.max(1, pts.length - 1)
  const coords = pts.map((v, i) => {
    const clamped = Math.max(0, Math.min(100, v))
    const x = i * stepX
    const y = h - 3 - (clamped / 100) * (h - 6)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  })
  const linePath = `M ${coords.join(' L ')}`
  const areaPath = `${linePath} L ${w},${h} L 0,${h} Z`
  const gradId = `grad-${label.replace(/[^a-zA-Z0-9]/g, '')}`

  return (
    <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)]/60 px-3 py-2">
      <div className="mb-1 flex items-center justify-between text-[11px]">
        <span className="font-medium text-[var(--text-secondary)]">{label}</span>
        <span className="font-mono font-semibold text-[var(--text-primary)]">{valueText}</span>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} className="h-9 w-full overflow-visible" preserveAspectRatio="none">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.28" />
            <stop offset="100%" stopColor={color} stopOpacity="0.01" />
          </linearGradient>
        </defs>
        <path d={areaPath} fill={`url(#${gradId})`} />
        <path d={linePath} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </div>
  )
}

export function ImageDropZone({
  label,
  imageDataUrl,
  onPick,
  onClear,
}: {
  label: string
  imageDataUrl: string | null
  onPick: (dataUrl: string) => void
  onClear: () => void
}) {
  const inputRef = useRef<HTMLInputElement>(null)

  const handleFile = (file: File) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        onPick(reader.result)
      }
    }
    reader.readAsDataURL(file)
  }

  return (
    <div
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        const file = e.dataTransfer.files?.[0]
        if (file) handleFile(file)
      }}
      onClick={() => !imageDataUrl && inputRef.current?.click()}
      className="relative flex h-24 flex-1 flex-col items-center justify-center overflow-hidden rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/60 text-center transition-colors hover:border-[var(--accent)] cursor-pointer"
    >
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) handleFile(f)
          e.target.value = ''
        }}
      />
      {imageDataUrl ? (
        <>
          <img src={imageDataUrl} alt={label} className="h-full w-full object-cover" />
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onClear()
            }}
            className="absolute right-1.5 top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80 cursor-pointer"
          >
            <X className="h-3 w-3" />
          </button>
        </>
      ) : (
        <div className="flex flex-col items-center gap-1 px-2">
          <Upload className="h-4 w-4 text-[var(--accent)]" />
          <span className="text-[11px] font-medium text-[var(--text-secondary)]">{label}</span>
        </div>
      )}
    </div>
  )
}
