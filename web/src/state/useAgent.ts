import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { api, toApiError } from '../api'
import type { Account, AuditEntry, ConfirmRequestEvent } from '../api'
import { initialState, reducer } from './reducer'

function newSessionId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })
}

type Loadable<T> = { data?: T; error?: string; loading: boolean }

/** Связывает reducer с API: поток чата, подтверждение, счёт, журнал, сброс. */
export function useAgent() {
  const [state, dispatch] = useReducer(reducer, initialState)
  const [account, setAccount] = useState<Loadable<Account>>({ loading: true })
  const [audit, setAudit] = useState<Loadable<AuditEntry[]>>({ loading: true })
  const [resetting, setResetting] = useState(false)
  const sessionId = useRef(newSessionId())
  const abortRef = useRef<AbortController | null>(null)

  const loadAccount = useCallback(async () => {
    setAccount((a) => ({ ...a, loading: true }))
    try {
      setAccount({ data: await api.getAccount(), loading: false })
    } catch (e) {
      setAccount((a) => ({ data: a.data, error: toApiError(e).message, loading: false }))
    }
  }, [])

  const loadAudit = useCallback(async () => {
    setAudit((a) => ({ ...a, loading: true }))
    try {
      const data = await api.getAudit()
      setAudit({ data, loading: false })
      dispatch({ type: 'audit_synced' })
    } catch (e) {
      setAudit((a) => ({ data: a.data, error: toApiError(e).message, loading: false }))
    }
  }, [])

  useEffect(() => {
    void loadAccount()
    void loadAudit()
    return () => abortRef.current?.abort()
  }, [loadAccount, loadAudit])

  const send = useCallback(
    async (message: string, choiceId?: string) => {
      const text = message.trim()
      if (!text || abortRef.current) return
      const ctrl = new AbortController()
      abortRef.current = ctrl
      dispatch({ type: 'user_sent', text })
      try {
        await api.chat(
          { session_id: sessionId.current, message: text, ...(choiceId ? { choice_id: choiceId } : {}) },
          (event) => dispatch({ type: 'event', event }),
          ctrl.signal,
        )
        dispatch({ type: 'stream_finished' })
      } catch (e) {
        const err = toApiError(e)
        if (err.code !== 'ABORTED') dispatch({ type: 'stream_failed', text: err.message })
        else dispatch({ type: 'stream_finished' })
      } finally {
        if (abortRef.current === ctrl) abortRef.current = null
        void loadAudit()
      }
    },
    [loadAudit],
  )

  const choose = useCallback(
    (itemKey: string, optionId: string, label: string) => {
      dispatch({ type: 'clarify_chosen', key: itemKey, optionId })
      void send(label, optionId)
    },
    [send],
  )

  const inFlight = useRef(new Set<string>())
  const confirm = useCallback(
    async (itemKey: string, req: ConfirmRequestEvent) => {
      // кнопка шлёт confirm ровно один раз, пока нет ответа
      if (inFlight.current.has(itemKey)) return
      inFlight.current.add(itemKey)
      dispatch({ type: 'confirm_started', key: itemKey })
      try {
        const result = await api.confirmPayment({ draft_id: req.draft_id, token: req.token })
        dispatch({ type: 'confirm_succeeded', key: itemKey, result })
        void loadAccount()
        void loadAudit()
      } catch (e) {
        dispatch({ type: 'confirm_failed', key: itemKey, text: toApiError(e).message })
      } finally {
        inFlight.current.delete(itemKey)
      }
    },
    [loadAccount, loadAudit],
  )

  const resetDemo = useCallback(async () => {
    setResetting(true)
    abortRef.current?.abort()
    abortRef.current = null
    try {
      await api.resetDemo()
      sessionId.current = newSessionId()
      dispatch({ type: 'reset' })
    } catch (e) {
      dispatch({ type: 'stream_failed', text: `Не удалось сбросить демо. ${toApiError(e).message}` })
    } finally {
      setResetting(false)
      void loadAccount()
      void loadAudit()
    }
  }, [loadAccount, loadAudit])

  return { state, account, audit, resetting, send, choose, confirm, resetDemo, loadAccount, loadAudit }
}
