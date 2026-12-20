import enDict from './locales/en.json'
import deDict from './locales/de.json'
import frDict from './locales/fr.json'
import esDict from './locales/es.json'
import jaDict from './locales/ja.json'
import koDict from './locales/ko.json'
import patternsJson from './locales/patterns.json'

export type AppLanguage = 'en' | 'de' | 'fr' | 'es' | 'ja' | 'ko' | 'zh'

export const SUPPORTED_LANGUAGES: ReadonlyArray<{ code: AppLanguage; label: string }> = [
  { code: 'en', label: 'English' },
  { code: 'de', label: 'Deutsch' },
  { code: 'fr', label: 'Français' },
  { code: 'es', label: 'Español' },
  { code: 'ja', label: '日本語' },
  { code: 'ko', label: '한국어' },
  { code: 'zh', label: '中文' },
]

const VALID_CODES = new Set<string>(SUPPORTED_LANGUAGES.map((l) => l.code))

const DICTS: Record<Exclude<AppLanguage, 'zh'>, Record<string, string>> = {
  en: enDict as Record<string, string>,
  de: deDict as Record<string, string>,
  fr: frDict as Record<string, string>,
  es: esDict as Record<string, string>,
  ja: jaDict as Record<string, string>,
  ko: koDict as Record<string, string>,
}

type PatternRule = { regex: RegExp; repl: Record<string, string> }
const RAW_PATTERNS = (patternsJson as { patterns?: Array<{ regex: string; repl: Record<string, string> }> }).patterns || []
const COMPILED_PATTERNS: PatternRule[] = []
for (const p of RAW_PATTERNS) {
  try {
    COMPILED_PATTERNS.push({ regex: new RegExp(p.regex), repl: p.repl || {} })
  } catch {
    // ignore invalid regex
  }
}

const RAW_SNIPPETS = (patternsJson as { snippets?: Record<string, Record<string, string>> }).snippets || {}
const SORTED_SNIPPETS: Array<[string, Record<string, string>]> = Object.entries(RAW_SNIPPETS).sort(
  (a, b) => b[0].length - a[0].length,
)

const ZH_CHAR_RE = /[\u4e00-\u9fff]/

export function normalizeLanguage(raw?: string | null): AppLanguage {
  const s = String(raw || '').trim().toLowerCase().replace('_', '-')
  if (VALID_CODES.has(s)) return s as AppLanguage
  const prefix = s.split('-', 1)[0]
  if (VALID_CODES.has(prefix)) return prefix as AppLanguage
  return 'zh'
}

export function getLanguageLabel(lang?: string | null): string {
  const code = normalizeLanguage(lang)
  return SUPPORTED_LANGUAGES.find((l) => l.code === code)?.label || '中文'
}

function applyParams(tpl: string, params?: Record<string, string | number>): string {
  if (!params || !tpl.includes('{')) return tpl
  let out = tpl
  for (const [k, v] of Object.entries(params)) {
    out = out.split(`{${k}}`).join(String(v))
  }
  return out
}

function lookupDict(code: Exclude<AppLanguage, 'zh'>, zh: string, en: string): string | undefined {
  const d = DICTS[code]
  if (d) {
    if (zh && d[zh]) return d[zh]
    if (en && d[en]) return d[en]
  }
  return undefined
}

export function translateRuntimeText(text: string, lang?: string | null, depth = 0): string {
  if (!text || depth > 2) return text
  const code = normalizeLanguage(lang)
  if (code === 'zh' || !ZH_CHAR_RE.test(text)) return text

  const stripped = text.trim()
  const exact = lookupDict(code, stripped, '')
  if (exact) return exact

  for (const rule of COMPILED_PATTERNS) {
    const m = rule.regex.exec(stripped)
    if (m) {
      const tpl = rule.repl[code] || rule.repl.en
      if (tpl) {
        return tpl.replace(/\\(\d+)/g, (_, idxStr) => {
          const val = m[Number(idxStr)] || ''
          return ZH_CHAR_RE.test(val) ? translateRuntimeText(val, code, depth + 1) : val
        })
      }
    }
  }

  if (code !== 'en') {
    const enExact = DICTS.en[stripped]
    if (enExact) return enExact
  }

  let out = stripped
  let changed = false
  for (const [zhSnip, map] of SORTED_SNIPPETS) {
    if (out.includes(zhSnip)) {
      const repl = map[code] || map.en
      if (repl) {
        out = out.split(zhSnip).join(repl)
        changed = true
      }
    }
  }
  return changed ? out : text
}

export type TrFn = (zh: string, en?: string, params?: Record<string, string | number>) => string

export function createTr(lang?: string | null): TrFn {
  const code = normalizeLanguage(lang)
  return (zh: string, en = '', params?: Record<string, string | number>) => {
    if (code === 'zh') {
      return applyParams(zh || en, params)
    }
    if (code === 'en') {
      if (en) return applyParams(en, params)
      return applyParams(DICTS.en[zh] || translateRuntimeText(zh, 'en'), params)
    }
    const hit = lookupDict(code, zh, en)
    if (hit) return applyParams(hit, params)
    const fallback = en || DICTS.en[zh] || translateRuntimeText(zh, code)
    return applyParams(fallback, params)
  }
}
