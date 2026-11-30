import { useCallback, useEffect, useState } from 'react'
import { api, toApiError, type DevCatalog, type DevScenario } from '../api'
import { btnGhost, btnPrimary, btnSecondary, card, sectionTitle } from './ui'

interface Props {
  /** Отправить запрос агенту и перейти в чат. */
  onRun: (prompt: string) => void
  onReset: () => void
  resetting: boolean
  busy: boolean
}

const BANK_DOCS = 'http://localhost:8001/docs'

/** Dev-вкладка: всё, что умеет агент сейчас, и что запланировано. Каталог приходит с бэкенда. */
export function DevPanel({ onRun, onReset, resetting, busy }: Props) {
  const [catalog, setCatalog] = useState<DevCatalog>()
  const [error, setError] = useState<string>()
  const [notice, setNotice] = useState<string>()

  const load = useCallback(async () => {
    setError(undefined)
    try {
      setCatalog(await api.getScenarios())
    } catch (e) {
      setError(toApiError(e).message)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function run(item: DevScenario) {
    setNotice(undefined)
    if (item.kind === 'bank_fail') {
      try {
        await api.bankFail('BANK_UNAVAILABLE')
      } catch (e) {
        setNotice(toApiError(e).message)
        return
      }
    }
    onRun(item.prompt)
  }

  async function armBankFail() {
    try {
      await api.bankFail('BANK_UNAVAILABLE')
      setNotice('Готово: следующий запрос к банку вернёт ошибку «банк недоступен».')
    } catch (e) {
      setNotice(toApiError(e).message)
    }
  }

  const ready = catalog?.groups.flatMap((g) => g.items).filter((i) => i.status === 'ready').length ?? 0
  const planned = catalog?.groups.flatMap((g) => g.items).filter((i) => i.status === 'planned').length ?? 0

  return (
    <div className="mx-auto grid max-w-[1440px] gap-4 px-4 pb-8 sm:px-6">
      <section className={`${card} grid gap-4 p-5`} aria-label="Режим разработки">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-[20px] font-semibold">Dev: все возможности агента</h2>
            <p className="max-w-[70ch] text-sm text-muted">
              Пока нет модели, агент понимает запросы по ключевым словам. Здесь собраны формулировки, которые точно
              работают. «Запустить» отправит запрос в чат.
            </p>
          </div>
          <dl className="grid grid-cols-[auto_auto] gap-x-3 gap-y-1 text-sm">
            <dt className="text-muted">Мозг агента</dt>
            <dd className="font-medium">
              {catalog ? (catalog.provider === 'scripted' ? 'сценарная заглушка' : `модель ${catalog.model ?? ''}`) : '—'}
            </dd>
            <dt className="text-muted">Сценариев</dt>
            <dd className="font-medium tabular-nums">
              {catalog ? `${ready} готово · ${planned} в плане` : '—'}
            </dd>
          </dl>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={btnSecondary} onClick={onReset} disabled={resetting}>
            {resetting ? 'Сбрасываем…' : 'Сбросить демо-данные'}
          </button>
          <button type="button" className={btnSecondary} onClick={() => void armBankFail()}>
            Сбой банка на следующий запрос
          </button>
          <a className={btnGhost} href={BANK_DOCS} target="_blank" rel="noreferrer">
            API банка (Swagger) ↗
          </a>
        </div>
        {notice && (
          <p role="status" className="rounded-ctl bg-surface-2 px-4 py-3 text-sm">
            {notice}
          </p>
        )}
      </section>

      {error && (
        <section className={`${card} flex flex-wrap items-center justify-between gap-3 p-5`} role="alert">
          <p className="text-sm text-danger">{error}</p>
          <button type="button" className={btnGhost} onClick={() => void load()}>
            Повторить
          </button>
        </section>
      )}

      {catalog?.groups.map((group) => (
        <section key={group.id} className="grid gap-3" aria-label={group.title}>
          <h3 className={`${sectionTitle} px-1`}>{group.title}</h3>
          <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(280px,1fr))]">
            {group.items.map((item) => (
              <article key={item.id} className={`${card} flex flex-col gap-3 p-4`}>
                <div className="flex items-start justify-between gap-2">
                  <h4 className="text-[15px] font-semibold leading-snug">{item.title}</h4>
                  <StatusChip item={item} />
                </div>
                <p className="rounded-ctl bg-surface-2 px-3 py-2 text-sm">«{item.prompt}»</p>
                <p className="text-[13px] text-muted">{item.expect}</p>
                <div className="mt-auto">
                  {item.status === 'ready' ? (
                    <button
                      type="button"
                      className={`${btnPrimary} w-full`}
                      onClick={() => void run(item)}
                      disabled={busy}
                    >
                      {item.kind === 'bank_fail' ? 'Включить сбой и запустить' : 'Запустить'}
                    </button>
                  ) : (
                    <p className="text-[13px] text-muted">Появится в следующих версиях</p>
                  )}
                </div>
              </article>
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}

function StatusChip({ item }: { item: DevScenario }) {
  if (item.status === 'planned') {
    return <span className="shrink-0 rounded-full bg-surface-2 px-2.5 py-0.5 text-xs font-medium text-muted">в плане</span>
  }
  if (item.expect_error) {
    return (
      <span className="shrink-0 rounded-full bg-danger-soft px-2.5 py-0.5 text-xs font-medium text-danger">
        ошибка {item.expect_error}
      </span>
    )
  }
  return <span className="shrink-0 rounded-full bg-accent-soft px-2.5 py-0.5 text-xs font-medium text-accent">готово</span>
}
