import { createTr } from '../i18n'
import { LanguageSelector } from './LanguageSelector'
import React, { useEffect, useRef, useState } from 'react'
import { Eye, EyeOff, Fingerprint, KeyRound, Lock, Power, ShieldCheck } from 'lucide-react'
import { invokeAction } from '../api'
import { useAppDialog } from './AppDialogProvider'
import type { AppState } from '../types'

export function LockScreen({ state }: { state: AppState }) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const lock = state.app_lock
  const { showAlert, showConfirm } = useAppDialog()

  const hasPasscode = Boolean(lock?.has_passcode)
  const preferHello = Boolean(
    lock?.windows_hello_available && (lock?.unlock_method === 'windows_hello' || !hasPasscode),
  )
  const [passcode, setPasscode] = useState('')
  const [showPass, setShowPass] = useState(false)
  const [busy, setBusy] = useState(false)
  const [helloBusy, setHelloBusy] = useState(false)
  const [forgotMode, setForgotMode] = useState(false)
  const [wipeBusy, setWipeBusy] = useState(false)

  const inputRef = useRef<HTMLInputElement>(null)
  const autoPromptedRef = useRef(false)

  const handleUnlockPasscode = async (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    if (!passcode.trim() || busy || helloBusy) return
    setBusy(true)
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('unlock_app_passcode', {
        passcode,
      })
      if (res && res.ok) {
        setPasscode('')
      } else {
        void showAlert({
          tone: 'error',
          title: tr('解锁失败', 'Unlock Failed'),
          message: res?.message || tr('密码不正确，请重试。', 'Incorrect passcode.'),
        })
      }
    } catch {
      void showAlert({
        tone: 'error',
        title: tr('解锁失败', 'Unlock Failed'),
        message: tr('解锁请求失败，请重试。', 'Unlock request failed.'),
      })
    } finally {
      setBusy(false)
    }
  }

  const handleUnlockHello = async () => {
    if (helloBusy || busy) return
    setHelloBusy(true)
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('unlock_app_hello')
      if (!res?.ok) {
        void showAlert({
          tone: 'error',
          title: 'Windows Hello',
          message: res?.message || tr('Windows Hello 验证未通过。', 'Windows Hello canceled or failed.'),
        })
        window.setTimeout(() => inputRef.current?.focus(), 60)
      }
    } catch {
      void showAlert({
        tone: 'error',
        title: 'Windows Hello',
        message: tr('无法调用系统 Windows Hello。', 'Windows Hello unavailable.'),
      })
    } finally {
      setHelloBusy(false)
    }
  }

  // Trigger Windows Hello automatically once on lock when user configured it as preferred
  useEffect(() => {
    if (preferHello && !autoPromptedRef.current) {
      autoPromptedRef.current = true
      void handleUnlockHello()
    } else if (!preferHello) {
      window.setTimeout(() => inputRef.current?.focus(), 80)
    }
  }, [preferHello])

  return (
    <div className="relative flex h-screen w-screen flex-col items-center justify-center bg-[var(--bg-rail)] p-6 text-[var(--text-primary)] select-none">
      <div className="absolute right-5 top-5">
        <LanguageSelector language={state.language} compact />
      </div>
      <div className="anim-dialog w-full max-w-[400px] rounded-2xl bg-[var(--bg-card)] p-7 shadow-[var(--shadow-float)]">
        {/* Brand + Lock Icon */}
        <div className="flex flex-col items-center text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)]">
            <Lock className="h-6 w-6" />
          </div>
          <h1 className="text-base font-bold tracking-tight text-[var(--text-primary)]">
            {tr('OmniHub 已锁定', 'OmniHub Locked')}
          </h1>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            {state.cli_logged_in
              ? tr(`当前账户：${state.display_account_label}`, `Account: ${state.display_account_label}`)
              : tr('请验证身份以继续使用', 'Verify your identity to unlock')}
          </p>
        </div>

        {forgotMode ? (
          <div className="mt-6 space-y-3 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] p-4">
            <div className="text-xs font-semibold text-[var(--text-primary)]">
              {tr('重置安全锁', 'Reset App Lock')}
            </div>
            <p className="text-[11.5px] leading-relaxed text-[var(--text-secondary)]">
              {tr('重置将退出账号并清除本地密钥与缓存。', 'Resetting signs out and clears local keys and cache.')}
            </p>
            <div className="flex flex-col gap-2 pt-1">
              <button
                type="button"
                disabled={wipeBusy}
                onClick={async () => {
                  const ok = await showConfirm({
                    tone: 'danger',
                    title: tr('确认清除本地数据', 'Confirm Data Erase'),
                    message: tr(
                      '此操作将退出账号，并永久清空本地保存的密钥与网页登录态，是否继续？',
                      'This will sign out and permanently erase local keys and web sessions. Continue?',
                    ),
                    confirmLabel: tr('确认清除', 'Erase'),
                  })
                  if (!ok) return
                  setWipeBusy(true)
                  try {
                    const res = await invokeAction<{ ok?: boolean; message?: string }>('forgot_passcode_wipe_reset')
                    if (!res?.ok) {
                      void showAlert({ tone: 'error', title: tr('重置失败', 'Reset Failed'), message: res?.message || tr('重置失败，请重试。', 'Reset failed.') })
                    }
                  } finally {
                    setWipeBusy(false)
                  }
                }}
                className="inline-flex h-9 w-full items-center justify-center rounded-xl bg-rose-600 text-xs font-semibold text-white cursor-pointer hover:bg-rose-700 disabled:opacity-50"
              >
                {wipeBusy
                  ? tr('正在清除...', 'Erasing...')
                  : tr('清除本地数据并解锁', 'Erase Data & Unlock')}
              </button>
              <button
                type="button"
                disabled={wipeBusy}
                onClick={() => setForgotMode(false)}
                className="inline-flex h-8 w-full items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--bg-card)] text-xs text-[var(--text-secondary)] cursor-pointer hover:text-[var(--text-primary)]"
              >
                {tr('返回', 'Back')}
              </button>
            </div>
          </div>
        ) : (
          <>
            {/* Passcode Unlock Form (shown when a passcode is set) */}
            {hasPasscode && (
              <form onSubmit={handleUnlockPasscode} className="mt-6 flex flex-col gap-3">
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
                  <input
                    ref={inputRef}
                    type={showPass ? 'text' : 'password'}
                    value={passcode}
                    onChange={(e) => setPasscode(e.target.value)}
                    placeholder={tr('输入密码...', 'Enter passcode...')}
                    className="h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--bg-input)] pl-9 pr-9 text-xs text-[var(--text-primary)] outline-none transition-colors focus:border-[var(--accent)]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPass((v) => !v)}
                    aria-label={tr('显示或隐藏密码', 'Toggle passcode visibility')}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    {showPass ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                  </button>
                </div>

                <button
                  type="submit"
                  disabled={!passcode.trim() || busy || helloBusy}
                  className="inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-xl bg-[var(--accent)] text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                >
                  <ShieldCheck className="h-4 w-4" />
                  <span>{busy ? tr('验证中...', 'Verifying...') : tr('解锁', 'Unlock')}</span>
                </button>
              </form>
            )}

            {/* Windows Hello Primary (if no passcode) or Secondary Button */}
            {lock?.windows_hello_available && (
              <div className={hasPasscode ? 'mt-3' : 'mt-6'}>
                <button
                  type="button"
                  disabled={helloBusy || busy}
                  onClick={() => void handleUnlockHello()}
                  className={
                    hasPasscode
                      ? 'inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/75 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:opacity-50 cursor-pointer'
                      : 'inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-xl bg-[var(--accent)] text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer'
                  }
                >
                  <Fingerprint className={`h-4 w-4 ${hasPasscode ? 'text-[var(--accent)]' : 'text-white'}`} />
                  <span>
                    {helloBusy
                      ? tr('等待 Windows Hello...', 'Waiting for Windows Hello...')
                      : tr('使用 Windows Hello 解锁', 'Unlock with Windows Hello')}
                  </span>
                </button>
              </div>
            )}
          </>
        )}

        {/* Footer Actions */}
        <div className="mt-5 flex items-center justify-between border-t border-[var(--border)] pt-3.5 text-[11px] text-[var(--text-muted)]">
          <span>
            {lock?.unlock_method === 'windows_hello'
              ? 'Windows Hello'
              : tr('自定义密码', 'Passcode')}
          </span>
          <div className="flex items-center gap-3">
            {!forgotMode && hasPasscode && (
              <button
                type="button"
                onClick={() => setForgotMode(true)}
                className="font-medium text-[var(--text-secondary)] hover:text-[var(--accent)] cursor-pointer"
              >
                {tr('忘记密码', 'Forgot')}
              </button>
            )}
            <button
              type="button"
              onClick={() => invokeAction('confirm_app_close')}
              className="inline-flex items-center gap-1 font-medium text-[var(--text-secondary)] hover:text-[var(--danger)] cursor-pointer"
            >
              <Power className="h-3 w-3" />
              <span>{tr('退出', 'Exit')}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
