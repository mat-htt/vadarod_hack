import { useEffect, useMemo, useRef, useState } from 'react'
import { isMock } from './api'
import { AccountPanel, type Suggestion } from './components/AccountPanel'
import { AuditLog } from './components/AuditLog'
import { Chat, type ChatHandle } from './components/Chat'
import { DevPanel } from './components/DevPanel'
import { TracePanel } from './components/TracePanel'
import { btnGhost } from './components/ui'
import { useAgent } from './state/useAgent'

const SUGGESTIONS: Suggestion[] = [
  { text: 'Оплати все счета поставщиков, оставь не меньше 3000', hint: 'многошаговый платёж' },
  { text: 'Сколько я потратил на рекламу в ноябре?', hint: 'расходы по категории' },
  { text: 'Переведи Иванову 500 за доставку', hint: 'уточнение: найдено 2 Иванова' },
  { text: 'Заплати ПринтЛайну 50000 за тираж', hint: 'ошибка: не хватает средств' },
  { text: 'Переведи Петрову 300 за дизайн баннера', hint: 'ошибка: неверный УНП получателя' },
]

type Tab = 'chat' | 'dev'
const tabFromHash = (): Tab => (window.location.hash === '#dev' ? 'dev' : 'chat')

export default function App() {
  const { state, account, audit, resetting, send, choose, confirm, resetDemo, loadAccount } = useAgent()
  const chatRef = useRef<ChatHandle>(null)
  const [highlight, setHighlight] = useState<{ ref: string; n: number }>()
  const [tab, setTab] = useState<Tab>(tabFromHash)

  useEffect(() => {
    const onHash = () => setTab(tabFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  function openTab(next: Tab) {
    setTab(next)
    window.location.hash = next === 'dev' ? 'dev' : ''
  }

  const auditEntries = useMemo(() => [...state.liveAudit, ...(audit.data ?? [])], [state.liveAudit, audit.data])

  return (
    <div className="min-h-screen bg-bg">
      <header className="sticky top-0 z-10 bg-bg/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <span aria-hidden="true" className="grid h-9 w-9 place-items-center rounded-[12px] bg-accent text-[15px] font-bold text-white">
              ИП
            </span>
            <div>
              <h1 className="text-[17px] font-semibold leading-tight">Ассистент ИП</h1>
              <p className="text-xs text-muted">AI-агент бизнес-банка · все данные вымышлены</p>
            </div>
          </div>
          <nav aria-label="Разделы" className="flex gap-1 rounded-full bg-surface p-1 shadow-soft">
            {(['chat', 'dev'] as const).map((t) => (
              <button
                key={t}
                type="button"
                aria-current={tab === t ? 'page' : undefined}
                onClick={() => openTab(t)}
                className={
                  'min-h-[40px] rounded-full px-4 text-sm font-medium transition-colors ' +
                  (tab === t ? 'bg-accent text-white' : 'text-muted hover:text-text')
                }
              >
                {t === 'chat' ? 'Чат' : 'Dev · сценарии'}
              </button>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            {isMock && (
              <span className="rounded-full bg-warn-soft px-3 py-1 text-xs font-medium text-warn">демо · заглушки</span>
            )}
            <button type="button" className={btnGhost} onClick={() => void resetDemo()} disabled={resetting}>
              {resetting ? 'Сбрасываем…' : 'Сбросить демо'}
            </button>
          </div>
        </div>
      </header>

      {tab === 'dev' && (
        <DevPanel
          busy={state.busy}
          resetting={resetting}
          onReset={() => void resetDemo()}
          onRun={(prompt) => {
            openTab('chat')
            void send(prompt)
          }}
        />
      )}

      <main hidden={tab !== 'chat'} className="mx-auto grid max-w-[1440px] grid-cols-1 items-start gap-4 px-4 pb-8 sm:px-6 min-[860px]:grid-cols-[minmax(0,1fr)_340px] min-[1180px]:grid-cols-[300px_minmax(0,1fr)_380px]">
        <AccountPanel
          account={account.data}
          error={account.error}
          loading={account.loading}
          onRetry={() => void loadAccount()}
          suggestions={SUGGESTIONS}
          onSuggest={(t) => void send(t)}
          disabled={state.busy}
        />

        <Chat
          ref={chatRef}
          items={state.items}
          steps={state.steps}
          busy={state.busy}
          online={!account.error}
          live={account.error ? 'нет связи с агентом' : isMock ? 'агент на связи · сценарии-заглушки' : 'агент на связи'}
          onSend={(t) => void send(t)}
          onChoose={choose}
          onConfirm={(key, ev) => void confirm(key, ev)}
          onSource={(ref) => setHighlight((h) => ({ ref, n: (h?.n ?? 0) + 1 }))}
        />

        <div className="order-3 grid gap-4 min-[860px]:order-none">
          <TracePanel steps={state.steps} busy={state.busy} highlight={highlight} />
          <AuditLog entries={auditEntries} error={audit.error} />
        </div>
      </main>
    </div>
  )
}
