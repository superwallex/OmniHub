import { useCallback, useEffect, useRef } from 'react'
import { invokeAction } from '../api'

// Module-level monotonic sequence shared across all React mounts AND page reloads.
// Never resets to 0 when navigating between pages, so returning to a previously
// mounted embed host always passes a strictly higher seq than backend _last_seq.
let globalEmbedSeq = Date.now() * 1000

function nextEmbedSeq(): number {
  const nowFloor = Date.now() * 1000
  globalEmbedSeq = Math.max(globalEmbedSeq + 1, nowFloor)
  return globalEmbedSeq
}

/**
 * Shared hook to synchronize a WinForms child WebView2 overlay's exact viewport
 * ratios and visibility with a mounted React host container.
 */
export function useNativeWebEmbed({
  actionName,
  supported,
  visible,
}: {
  actionName: 'embedded_notebooklm_sync' | 'embedded_aistudio_sync' | 'embedded_flow_sync'
  supported: boolean
  visible: boolean
}) {
  const hostRef = useRef<HTMLDivElement>(null)

  const syncRect = useCallback(
    (command?: string) => {
      if (!supported) return
      const el = hostRef.current
      if (!el) return
      const rect = el.getBoundingClientRect()
      const vw = Math.max(1, window.innerWidth)
      const vh = Math.max(1, window.innerHeight)
      const seq = nextEmbedSeq()
      void invokeAction(actionName, {
        visible: true,
        seq,
        command: command || undefined,
        x_ratio: Math.max(0, rect.left / vw),
        y_ratio: Math.max(0, rect.top / vh),
        w_ratio: Math.max(0, rect.width / vw),
        h_ratio: Math.max(0, rect.height / vh),
      })
    },
    [actionName, supported],
  )

  useEffect(() => {
    if (!supported) return
    if (!visible) {
      const seq = nextEmbedSeq()
      void invokeAction(actionName, { visible: false, seq })
      return
    }

    const doSync = () => syncRect()
    doSync()
    const timer = window.setTimeout(doSync, 140)
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(doSync) : null
    if (ro && hostRef.current) ro.observe(hostRef.current)
    window.addEventListener('resize', doSync)

    return () => {
      window.clearTimeout(timer)
      if (ro) ro.disconnect()
      window.removeEventListener('resize', doSync)
      const seq = nextEmbedSeq()
      void invokeAction(actionName, { visible: false, seq })
    }
  }, [actionName, supported, visible, syncRect])

  return { hostRef, syncRect }
}
