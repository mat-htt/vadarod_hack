import type { BarChartData } from '../api'
import { fmtAmount } from '../format'

/**
 * Горизонтальные столбцы для одной серии (например, расходы по категориям).
 * Один цвет — акцент: это величина, а не разные сущности, поэтому легенда не нужна.
 * Суммы приходят от агента строками; ширина столбца — только отображение, деньги не пересчитываются.
 * Это таблица: её читают скринридеры, а у каждого столбца есть подпись и значение текстом.
 */
export function BarChart({ chart }: { chart: BarChartData }) {
  const max = Math.max(...chart.items.map((i) => Number(i.value)), 0)
  return (
    <figure className="mt-3 rounded-ctl bg-surface px-3 py-3">
      <figcaption className="mb-2 text-[13px] font-medium text-text">{chart.title}</figcaption>
      <table className="w-full table-fixed border-separate border-spacing-y-[6px] text-[13px]">
        <colgroup>
          <col className="w-[38%]" />
          <col />
          <col className="w-[88px]" />
        </colgroup>
        <thead className="sr-only">
          <tr>
            <th scope="col">Категория</th>
            <th scope="col">Доля</th>
            <th scope="col">Сумма, {chart.unit}</th>
          </tr>
        </thead>
        <tbody>
          {chart.items.map((item) => {
            const share = max > 0 ? Math.max((Number(item.value) / max) * 100, 1.5) : 0
            return (
              <tr key={item.label} className="group" title={`${item.label}: ${fmtAmount(item.value)} ${chart.unit}`}>
                <th scope="row" className="truncate pr-2 text-left font-normal text-muted group-hover:text-text">
                  {item.label}
                </th>
                <td className="align-middle">
                  <div className="h-[10px] w-full rounded-full bg-surface-2" aria-hidden="true">
                    <div
                      className="h-full rounded-full bg-accent opacity-80 transition-opacity group-hover:opacity-100"
                      style={{ width: `${share}%` }}
                    />
                  </div>
                </td>
                <td className="whitespace-nowrap pl-2 text-right tabular-nums text-text">{fmtAmount(item.value)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </figure>
  )
}
