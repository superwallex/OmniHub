import type { AppState, LocalMediaItem } from './types'

export async function fetchState(): Promise<AppState> {
  const res = await fetch('/api/state', { cache: 'no-store' })
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`)
  }
  return (await res.json()) as AppState
}

export async function invokeAction<T = unknown>(
  action: string,
  payload: Record<string, unknown> = {},
): Promise<T> {
  const res = await fetch('/api/action', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, payload }),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error((data as { error?: string }).error || `Action ${action} failed`)
  }
  return data as T
}

export async function uploadMediaFile(
  file: File,
  opts?: { category?: string; collection_id?: string; project_id?: string },
): Promise<{ ok: boolean; message?: string; error?: string; item?: LocalMediaItem }> {
  const params = new URLSearchParams()
  params.set('filename', file.name || 'asset.png')
  if (opts?.category) params.set('category', opts.category)
  if (opts?.collection_id) params.set('collection_id', opts.collection_id)
  if (opts?.project_id) params.set('project_id', opts.project_id)

  const res = await fetch(`/api/media/upload?${params.toString()}`, {
    method: 'POST',
    headers: { 'Content-Type': file.type || 'application/octet-stream' },
    body: file,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    return {
      ok: false,
      error: (data as { error?: string; message?: string }).error || (data as { message?: string }).message || `HTTP ${res.status}`,
    }
  }
  return data as { ok: boolean; message?: string; item?: LocalMediaItem }
}

export async function uploadResearchAttachment(
  file: File,
): Promise<{ ok: boolean; path?: string; filename?: string; error?: string }> {
  const params = new URLSearchParams()
  params.set('filename', file.name || 'attachment.txt')
  const res = await fetch(`/api/research/upload?${params.toString()}`, {
    method: 'POST',
    headers: { 'Content-Type': file.type || 'application/octet-stream' },
    body: file,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    return {
      ok: false,
      error: (data as { error?: string }).error || `HTTP ${res.status}`,
    }
  }
  return data as { ok: boolean; path?: string; filename?: string; error?: string }
}

export async function pickLocalDirectory(): Promise<string | null> {
  const w = window as unknown as {
    pywebview?: { api?: { pick_directory?: () => Promise<string | null> } }
  }
  if (w.pywebview?.api?.pick_directory) {
    return await w.pywebview.api.pick_directory()
  }
  const resp = await invokeAction<{ path?: string | null }>('pick_directory')
  return resp.path ?? null
}

export async function copyToClipboard(text: string, tip?: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    await invokeAction('copy_text', { text, tip: tip || '' })
    return
  }
  if (tip) {
    await invokeAction('set_status', { message: tip }).catch(() => undefined)
  }
}

export function subscribeEvents(onState: (s: AppState) => void): () => void {
  if (typeof window !== 'undefined' && window.location.search.includes('snapshot=1')) {
    return () => undefined
  }
  let es: EventSource | null = null
  let closed = false
  let timer: number | null = null

  const connect = () => {
    if (closed) return
    es = new EventSource('/api/events')
    es.onmessage = (ev) => {
      try {
        const parsed = JSON.parse(ev.data) as AppState
        onState(parsed)
      } catch {
        // ignore heartbeat
      }
    }
    es.onerror = () => {
      es?.close()
      es = null
      if (!closed) {
        timer = window.setTimeout(connect, 1500)
      }
    }
  }

  connect()
  return () => {
    closed = true
    if (timer !== null) window.clearTimeout(timer)
    es?.close()
  }
}
