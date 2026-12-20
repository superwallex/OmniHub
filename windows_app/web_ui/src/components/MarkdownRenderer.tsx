import React, { useMemo } from 'react'
import { Check, Copy } from 'lucide-react'
import { copyToClipboard } from '../api'

type ListItemNode = {
  indent: number
  text: string
  checked?: boolean
}

type BlockNode =
  | { type: 'code'; lang: string; body: string }
  | { type: 'heading'; level: number; text: string }
  | { type: 'hr' }
  | { type: 'blockquote'; lines: string[] }
  | { type: 'table'; headers: string[]; alignments: Array<'left' | 'center' | 'right'>; rows: string[][] }
  | { type: 'list'; ordered: boolean; start: number; items: ListItemNode[] }
  | { type: 'paragraph'; lines: string[] }

const TABLE_SEP_RE = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/
const HEADING_RE = /^(#{1,6})\s+(.+?)\s*#*$/
const HR_RE = /^(?:-{3,}|\*{3,}|_{3,})\s*$/
const UL_RE = /^(\s*)[-*+]\s+(.*)$/
const OL_RE = /^(\s*)(\d+)\.\s+(.*)$/
const TASK_RE = /^\[( |x|X)\]\s+(.*)$/
const FENCE_OPEN_RE = /^\s*```([a-zA-Z0-9_+-]*)\s*$/
const FENCE_CLOSE_RE = /^\s*```\s*$/

function parseTableCells(line: string): string[] {
  let trimmed = line.trim()
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1)
  if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1)
  return trimmed.split('|').map((c) => c.trim())
}

function parseTableAlignments(sepLine: string): Array<'left' | 'center' | 'right'> {
  return parseTableCells(sepLine).map((cell) => {
    const left = cell.startsWith(':')
    const right = cell.endsWith(':')
    if (left && right) return 'center'
    if (right) return 'right'
    return 'left'
  })
}

function isBlockStarter(lines: string[], idx: number): boolean {
  const line = lines[idx]
  if (!line.trim()) return true
  if (FENCE_OPEN_RE.test(line)) return true
  if (HEADING_RE.test(line)) return true
  if (HR_RE.test(line)) return true
  if (/^\s*>\s?/.test(line)) return true
  if (UL_RE.test(line) || OL_RE.test(line)) return true
  if (
    idx + 1 < lines.length &&
    line.includes('|') &&
    TABLE_SEP_RE.test(lines[idx + 1])
  ) {
    return true
  }
  return false
}

function parseMarkdownBlocks(raw: string): BlockNode[] {
  const normalized = raw.replace(/\r\n/g, '\n')
  const lines = normalized.split('\n')
  const blocks: BlockNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) {
      i += 1
      continue
    }

    const fenceMatch = FENCE_OPEN_RE.exec(line)
    if (fenceMatch) {
      const lang = fenceMatch[1] || 'text'
      const bodyLines: string[] = []
      i += 1
      while (i < lines.length && !FENCE_CLOSE_RE.test(lines[i])) {
        bodyLines.push(lines[i])
        i += 1
      }
      if (i < lines.length && FENCE_CLOSE_RE.test(lines[i])) {
        i += 1
      }
      blocks.push({ type: 'code', lang, body: bodyLines.join('\n') })
      continue
    }

    const headingMatch = HEADING_RE.exec(line)
    if (headingMatch) {
      blocks.push({
        type: 'heading',
        level: headingMatch[1].length,
        text: headingMatch[2],
      })
      i += 1
      continue
    }

    if (HR_RE.test(line)) {
      blocks.push({ type: 'hr' })
      i += 1
      continue
    }

    if (/^\s*>\s?/.test(line)) {
      const qLines: string[] = []
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        qLines.push(lines[i].replace(/^\s*>\s?/, ''))
        i += 1
      }
      blocks.push({ type: 'blockquote', lines: qLines })
      continue
    }

    if (
      i + 1 < lines.length &&
      line.includes('|') &&
      TABLE_SEP_RE.test(lines[i + 1])
    ) {
      const headers = parseTableCells(line)
      const alignments = parseTableAlignments(lines[i + 1])
      i += 2
      const rows: string[][] = []
      while (
        i < lines.length &&
        lines[i].trim() &&
        lines[i].includes('|') &&
        !FENCE_OPEN_RE.test(lines[i])
      ) {
        rows.push(parseTableCells(lines[i]))
        i += 1
      }
      blocks.push({ type: 'table', headers, alignments, rows })
      continue
    }

    const ulFirst = UL_RE.exec(line)
    const olFirst = OL_RE.exec(line)
    if (ulFirst || olFirst) {
      const ordered = Boolean(olFirst)
      const start = olFirst ? Math.max(1, parseInt(olFirst[2], 10) || 1) : 1
      const items: ListItemNode[] = []
      while (i < lines.length) {
        const cur = lines[i]
        const m = ordered ? OL_RE.exec(cur) : UL_RE.exec(cur)
        if (!m) break
        const indentSpaces = m[1].replace(/\t/g, '  ').length
        const indent = Math.min(3, Math.floor(indentSpaces / 2))
        let itemText = ordered ? m[3] : m[2]
        let checked: boolean | undefined
        if (!ordered) {
          const tm = TASK_RE.exec(itemText)
          if (tm) {
            checked = tm[1].toLowerCase() === 'x'
            itemText = tm[2]
          }
        }
        items.push({ indent, text: itemText, checked })
        i += 1
      }
      blocks.push({ type: 'list', ordered, start, items })
      continue
    }

    const paraLines: string[] = []
    while (i < lines.length && !isBlockStarter(lines, i)) {
      paraLines.push(lines[i])
      i += 1
    }
    if (paraLines.length > 0) {
      blocks.push({ type: 'paragraph', lines: paraLines })
    } else {
      i += 1
    }
  }

  return blocks
}

function isSafeHttpUrl(url: string): boolean {
  return /^https?:\/\/[^\s]+$/i.test(url.trim())
}

const INLINE_TOKEN_RE = /(`[^`\n]+`|\[[^\]\n]+\]\([^)\n]+\)|\*\*[^*\n]+\*\*|~~[^~\n]+~~|\*[^*\n]+\*)/g

function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(INLINE_TOKEN_RE)
  return parts.map((part, idx) => {
    if (!part) return null
    if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
      return (
        <code
          key={idx}
          className="rounded bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[12px] text-[var(--accent)]"
        >
          {part.slice(1, -1)}
        </code>
      )
    }
    if (part.startsWith('[') && part.endsWith(')')) {
      const lm = /^\[([^\]\n]+)\]\(([^)\n]+)\)$/.exec(part)
      if (lm && isSafeHttpUrl(lm[2])) {
        return (
          <a
            key={idx}
            href={lm[2].trim()}
            target="_blank"
            rel="noreferrer"
            className="text-[var(--accent)] underline decoration-[var(--accent)]/40 underline-offset-2 hover:decoration-[var(--accent)]"
          >
            {lm[1]}
          </a>
        )
      }
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length >= 4) {
      return (
        <strong key={idx} className="font-semibold text-[var(--text-primary)]">
          {renderInline(part.slice(2, -2))}
        </strong>
      )
    }
    if (part.startsWith('~~') && part.endsWith('~~') && part.length >= 4) {
      return (
        <del key={idx} className="text-[var(--text-muted)] line-through">
          {renderInline(part.slice(2, -2))}
        </del>
      )
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length >= 3) {
      return (
        <em key={idx} className="italic">
          {renderInline(part.slice(1, -1))}
        </em>
      )
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>
  })
}

export function MarkdownRenderer({
  content,
  tr,
}: {
  content: string
  tr: (zh: string, en: string) => string
}) {
  const blocks = useMemo(() => parseMarkdownBlocks(content || ''), [content])

  return (
    <div className="flex flex-col gap-2.5 text-[13.5px] leading-relaxed text-[var(--text-primary)] selectable">
      {blocks.map((blk, idx) => {
        if (blk.type === 'code') {
          return (
            <div
              key={idx}
              className="my-0.5 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--code-bg)] text-[var(--code-fg)]"
            >
              <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5 text-[11px] text-slate-400">
                <span className="font-mono">{blk.lang}</span>
                <button
                  type="button"
                  onClick={() => copyToClipboard(blk.body, tr('已复制代码', 'Copied'))}
                  className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-white/10 hover:text-white cursor-pointer"
                >
                  <Copy className="h-3 w-3" />
                  {tr('复制', 'Copy')}
                </button>
              </div>
              <pre className="overflow-x-auto p-3 font-mono text-[11.5px] leading-relaxed">{blk.body}</pre>
            </div>
          )
        }

        if (blk.type === 'heading') {
          if (blk.level === 1) {
            return (
              <h1
                key={idx}
                className="mt-2 border-b border-[var(--border)] pb-1.5 text-[17px] font-bold tracking-tight text-[var(--text-primary)] first:mt-0"
              >
                {renderInline(blk.text)}
              </h1>
            )
          }
          if (blk.level === 2) {
            return (
              <h2
                key={idx}
                className="mt-2 text-[15.5px] font-bold tracking-tight text-[var(--text-primary)] first:mt-0"
              >
                {renderInline(blk.text)}
              </h2>
            )
          }
          if (blk.level === 3) {
            return (
              <h3
                key={idx}
                className="mt-1.5 text-[14px] font-semibold text-[var(--text-primary)] first:mt-0"
              >
                {renderInline(blk.text)}
              </h3>
            )
          }
          return (
            <h4 key={idx} className="mt-1 text-[13.5px] font-semibold text-[var(--text-primary)] first:mt-0">
              {renderInline(blk.text)}
            </h4>
          )
        }

        if (blk.type === 'hr') {
          return <hr key={idx} className="my-1.5 border-t border-[var(--border)]" />
        }

        if (blk.type === 'blockquote') {
          return (
            <blockquote
              key={idx}
              className="rounded-r-lg border-l-[3px] border-[var(--accent)]/60 bg-[var(--bg-subtle)]/55 px-3 py-2 text-[13px] text-[var(--text-secondary)]"
            >
              <MarkdownRenderer content={blk.lines.join('\n')} tr={tr} />
            </blockquote>
          )
        }

        if (blk.type === 'table') {
          return (
            <div key={idx} className="my-0.5 overflow-x-auto rounded-xl border border-[var(--border)]">
              <table className="w-full border-collapse text-left text-[12.5px]">
                <thead className="bg-[var(--bg-subtle)]/80 text-[var(--text-primary)]">
                  <tr>
                    {blk.headers.map((h, ci) => (
                      <th
                        key={ci}
                        style={{ textAlign: blk.alignments[ci] || 'left' }}
                        className="border-b border-[var(--border)] px-3 py-2 font-semibold"
                      >
                        {renderInline(h)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)] bg-[var(--bg-card)]">
                  {blk.rows.map((row, ri) => (
                    <tr key={ri} className="hover:bg-[var(--bg-hover)]/45">
                      {blk.headers.map((_, ci) => (
                        <td
                          key={ci}
                          style={{ textAlign: blk.alignments[ci] || 'left' }}
                          className="px-3 py-1.5 text-[var(--text-secondary)]"
                        >
                          {renderInline(row[ci] ?? '')}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }

        if (blk.type === 'list') {
          const ListTag = blk.ordered ? 'ol' : 'ul'
          return (
            <ListTag
              key={idx}
              start={blk.ordered ? blk.start : undefined}
              className={`flex flex-col gap-1 pl-5 ${blk.ordered ? 'list-decimal' : 'list-disc'}`}
            >
              {blk.items.map((item, ii) => (
                <li
                  key={ii}
                  style={item.indent > 0 ? { marginLeft: `${item.indent * 16}px` } : undefined}
                  className={item.checked !== undefined ? 'list-none -ml-4 flex items-start gap-2' : 'pl-0.5'}
                >
                  {item.checked !== undefined && (
                    <span
                      className={`mt-1 inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded border ${
                        item.checked
                          ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                          : 'border-[var(--border-strong)] bg-[var(--bg-input)]'
                      }`}
                    >
                      {item.checked && <Check className="h-2.5 w-2.5" />}
                    </span>
                  )}
                  <span className="min-w-0 break-words">{renderInline(item.text)}</span>
                </li>
              ))}
            </ListTag>
          )
        }

        return (
          <p key={idx} className="break-words">
            {blk.lines.map((ln, li) => (
              <React.Fragment key={li}>
                {li > 0 && <br />}
                {renderInline(ln)}
              </React.Fragment>
            ))}
          </p>
        )
      })}
    </div>
  )
}
