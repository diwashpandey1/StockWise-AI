import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { control, PageTitle } from '../components/Ledger'
import StateFeedback from '../components/StateFeedback'
import { useApi } from '../services/useApi'
import { dateLabel, decimal, modelLabel, money, num, pct } from '../utils/formatters'

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  const row = payload[0].payload
  return <div className="rounded-[2px] border border-line-strong bg-surface px-3 py-2 text-xs">
    <div className="numbers mb-1 text-ink-muted">{label}</div>
    {[['actual', 'Actual'], ['holdout', 'Holdout'], ['baseline', 'MA 28'], ['forecast', 'Forecast']].map(([key, label]) =>
      row[key] != null && <div key={key} className="flex justify-between gap-5"><span>{label}</span><span className="numbers">{decimal(row[key])}</span></div>)}
    {row.interval && <div className="numbers text-accent">{decimal(row.interval[0])} – {decimal(row.interval[1])}</div>}
  </div>
}

function chartRows(data, overlay) {
  const byDate = new Map()
  function add(date, values) { byDate.set(date, { date, ...byDate.get(date), ...values }) }
  data.history.forEach(p => add(p.date, { actual: p.units_sold }))
  if (overlay) data.test_comparison.forEach(p => add(p.date, { holdout: p.predicted, baseline: p.baseline_ma28 }))
  data.forecast.forEach(p => add(p.date, { forecast: p.predicted_demand, interval: [p.lower_bound, p.upper_bound] }))
  return [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date))
}

function Spec({ title, entries }) {
  return <section className="py-4 md:px-5 first:md:pl-0">
    <h2 className="mb-3 text-lg font-semibold tracking-tight">{title}</h2>
    {entries.map(([label, value, text]) => <div key={label} className="flex justify-between gap-4 border-b border-line py-2 text-xs">
      <span className="text-ink-secondary">{label}</span><span className={text ? 'text-right' : 'numbers text-right'}>{value}</span>
    </div>)}
  </section>
}

export default function ForecastPage() {
  const { skuKey } = useParams()
  const navigate = useNavigate()
  const [days, setDays] = useState(90)
  const [overlay, setOverlay] = useState(false)
  const products = useApi('/products', { limit: 1000 })
  const risk = useApi('/analytics/stockout-risk')
  const selected = skuKey || risk.data?.urgent_reorders?.[0]?.sku_key || products.data?.items?.[0]?.sku_key
  const result = useApi(selected ? `/products/${encodeURIComponent(selected)}/forecast` : null, { history_days: days })
  const data = result.data
  const p = data?.product
  return <>
    <PageTitle title="Demand forecast" sub={p ? `${p.product_name} · ${p.store_name}` : 'Daily demand and inventory specifications.'} />
    <div className="mb-4 flex flex-wrap items-center gap-3 border-y border-line py-3">
      <select aria-label="Select store SKU" className={`${control} numbers max-w-full`} value={selected || ''}
        onChange={e => navigate(`/forecast/${e.target.value}`)}>
        {!selected && <option value="">Select SKU</option>}
        {products.data?.items.map(x => <option key={x.sku_key} value={x.sku_key}>{x.sku_key} · {x.product_name}</option>)}
      </select>
      <div className="flex divide-x divide-line-strong rounded border border-line-strong">
        {[30, 60, 90, 180, 365].map(n => <button key={n} onClick={() => setDays(n)}
          className={`numbers px-2.5 py-1.5 text-xs ${n === days ? 'bg-ink text-canvas' : 'bg-surface hover:bg-hover'}`}>{n}d</button>)}
      </div>
      <label className="flex items-center gap-2 text-xs text-ink-secondary"><input type="checkbox" className="accent-action"
        checked={overlay} onChange={e => setOverlay(e.target.checked)} /> Show holdout overlay</label>
    </div>
    <StateFeedback {...result}>{data && <>
      {data.is_dormant_warning && <div className="mb-4 border-l-[3px] border-[#b45309] bg-[#f8f5ef] px-4 py-2.5 text-xs text-ink-secondary">
        Dormant SKU: 0 units sold in the last 60 days. Global tree forecasts may drift slightly above zero — do not rely on forecast alone for reordering.
      </div>}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold tracking-tight">Daily units</h2>
        <div className="flex gap-4 text-[11px] text-ink-secondary"><span>━ Actual</span><span className="text-accent">┄ Forecast</span>
          <span>▰ Interval</span>{overlay && <span>┄ Holdout / MA 28</span>}</div>
      </div>
      <div className="h-[360px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartRows(data, overlay)} margin={{ top: 18, right: 12, left: 0, bottom: 8 }}>
            <CartesianGrid vertical={false} stroke="#e2dfd9" />
            <XAxis dataKey="date" tick={{ fontFamily: 'IBM Plex Mono, monospace', fontSize: 10, fill: '#78716c' }} minTickGap={45} />
            <YAxis tick={{ fontFamily: 'IBM Plex Mono, monospace', fontSize: 10, fill: '#78716c' }} width={42} />
            <Tooltip content={<ChartTooltip />} />
            <Area dataKey="interval" stroke="none" fill="#0f5247" fillOpacity={0.10} connectNulls={false} isAnimationActive={false} />
            <Line dataKey="actual" stroke="#1a1917" strokeWidth={1.75} dot={false} isAnimationActive={false} />
            {overlay && <Line dataKey="holdout" stroke="#78716c" strokeDasharray="5 4" dot={false} isAnimationActive={false} />}
            {overlay && <Line dataKey="baseline" stroke="#a8a29e" strokeDasharray="2 4" dot={false} isAnimationActive={false} />}
            <Line dataKey="forecast" stroke="#0f5247" strokeWidth={2} strokeDasharray="6 4" dot={false} isAnimationActive={false} />
            {data.forecast[0] && <ReferenceLine x={data.forecast[0].date} stroke="#78716c" label={{ value: 'Forecast start', position: 'insideTopRight', fontSize: 10 }} />}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="grid divide-y divide-line border-t border-line md:grid-cols-2 md:divide-x md:divide-y-0">
        <Spec title="Inventory specification" entries={[
          ['Current stock', num(p.current_stock)], ['Safety stock', num(p.safety_stock)], ['Reorder point', num(p.rop)],
          ['EOQ', num(p.eoq)], ['Days to stockout', decimal(p.days_to_stockout)], ['Projected stockout', dateLabel(p.projected_stockout_date)],
          ['Lead time', `${p.lead_time_days}d`], ['Unit cost', money(p.unit_cost)], ['Suggested order', num(p.suggested_order_qty)],
          ['Action', p.recommended_action, true],
        ]} />
        <Spec title="Holdout accuracy" entries={[
          ['Model', modelLabel(data.model_info.model_name), true], ['MAE', decimal(data.sku_metrics?.model_mae, 3)],
          ['RMSE', decimal(data.sku_metrics?.model_rmse, 3)], ['WAPE', pct(data.sku_metrics?.model_wape_pct)],
          ['Baseline MAE', decimal(data.sku_metrics?.baseline_mae, 3)], ['Baseline RMSE', decimal(data.sku_metrics?.baseline_rmse, 3)],
        ]} />
      </div>
    </>}</StateFeedback>
  </>
}
