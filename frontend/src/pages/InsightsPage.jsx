import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { control, PageTitle } from '../components/Ledger'
import CustomInsightsPanel from '../components/CustomInsightsPanel'
import StateFeedback from '../components/StateFeedback'
import { useAuth } from '../context/AuthContext'
import { useApi } from '../services/useApi'
import { useWorkspaceSettings } from '../services/workspaceSettings'
import { compactMoney, decimal, money, num, pct } from '../utils/formatters'

const tick = { fontFamily: 'IBM Plex Mono, monospace', fontSize: 10, fill: '#78716c' }
const tones = { Healthy: '#527364', 'Stockout Risk': '#a65d50', 'Low Stock': '#a48248', Overstock: '#657684', 'Dead Stock': '#78716c' }

function weekStart(dateText) {
  const date = new Date(`${String(dateText).slice(0, 10)}T00:00:00Z`)
  const shift = (date.getUTCDay() + 6) % 7
  date.setUTCDate(date.getUTCDate() - shift)
  return date.toISOString().slice(0, 10)
}

function HairlineTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="border border-line-strong bg-surface px-3 py-2 text-xs">
      {label && <div className="numbers mb-1 text-ink-muted">{label}</div>}
      {payload.map((entry, i) => (
        <div key={i} className="flex justify-between gap-5">
          <span>{entry.name}</span>
          <span className="numbers">
            {entry.name === 'Revenue' || entry.name === 'Inventory value'
              ? money(entry.value)
              : typeof entry.value === 'number'
                ? decimal(entry.value, 2)
                : entry.value}
          </span>
        </div>
      ))}
    </div>
  )
}

function Section({ title, note, children }) {
  return (
    <section className="border-t border-line pt-4">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      {note && <p className="mb-3 text-xs text-ink-secondary">{note}</p>}
      {children}
    </section>
  )
}

function Trend({ data, weekly, setWeekly }) {
  return (
    <Section title="Demand & revenue trend" note="Units sold and revenue over the selected period.">
      <div className="mb-2 flex gap-3 text-xs">
        {[false, true].map(w => (
          <button
            key={String(w)}
            className={weekly === w ? 'border-b border-accent text-accent' : 'text-ink-secondary'}
            onClick={() => setWeekly(w)}
          >
            {w ? 'Weekly' : 'Daily'}
          </button>
        ))}
      </div>
      {data.length ? (
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={data} margin={{ left: 0, right: 8, top: 8, bottom: 4 }}>
              <CartesianGrid vertical={false} stroke="#e2dfd9" />
              <XAxis dataKey="date" tick={tick} minTickGap={45} />
              <YAxis yAxisId="units" tick={tick} width={48} />
              <YAxis yAxisId="revenue" orientation="right" tick={tick} tickFormatter={compactMoney} width={65} />
              <Tooltip content={<HairlineTooltip />} />
              <Bar yAxisId="units" dataKey="units_sold" name="Units" fill="#57534e" maxBarSize={18} isAnimationActive={false} />
              <Line yAxisId="revenue" dataKey="revenue" name="Revenue" stroke="#0f5247" strokeWidth={2} dot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="text-xs text-ink-muted">No sales observations in this selection.</p>
      )}
    </Section>
  )
}

function Timeline({ data }) {
  return (
    <Section title="Stockout countdown" note="Active SKUs projected to run out within 60 days. The vertical mark shows lead time.">
      {data.length ? (
        data.map(p => (
          <Link
            key={p.sku_key}
            to={`/forecast/${encodeURIComponent(p.sku_key)}`}
            className="grid grid-cols-[minmax(90px,1fr)_minmax(80px,2fr)_70px] items-center gap-3 border-b border-line py-2 text-xs hover:bg-hover"
          >
            <span className="numbers truncate">{p.sku_key}</span>
            <span className="relative h-2 bg-line">
              <span className="absolute h-full bg-accent" style={{ width: `${(100 * p.days_to_stockout) / 60}%` }} />
              <span
                className="absolute -top-1 h-4 border-l-2 border-ink"
                style={{ left: `${Math.min(100, (100 * p.lead_time_days) / 60)}%` }}
              />
            </span>
            <span className="numbers text-right">{decimal(p.days_to_stockout)}d</span>
          </Link>
        ))
      ) : (
        <p className="text-xs text-ink-muted">No projected stockouts in this selection.</p>
      )}
    </Section>
  )
}

function ScatterPanel({ data }) {
  const navigate = useNavigate()
  const hasPoints = data.some(p => p.inventory_turnover != null && p.stock_value != null)
  return (
    <Section title="Turnover vs. inventory value" note="Select a point to open its forecast.">
      {hasPoints ? (
        <>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ left: 8, right: 15, top: 8, bottom: 12 }}>
                <CartesianGrid vertical={false} stroke="#e2dfd9" />
                <XAxis type="number" dataKey="inventory_turnover" name="Turnover" tick={tick} />
                <YAxis type="number" dataKey="stock_value" name="Inventory value" tick={tick} tickFormatter={compactMoney} width={70} />
                <Tooltip content={<HairlineTooltip />} cursor={{ stroke: '#cbc6bc' }} />
                {Object.entries(tones).map(([status, color]) => (
                  <Scatter
                    key={status}
                    name={status}
                    data={data.filter(p => p.health_status === status && p.inventory_turnover != null && p.stock_value != null)}
                    fill={color}
                    shape="circle"
                    isAnimationActive={false}
                    onClick={point => {
                      const sku = point?.sku_key || point?.payload?.sku_key
                      if (sku) navigate(`/forecast/${encodeURIComponent(sku)}`)
                    }}
                  />
                ))}
              </ScatterChart>
            </ResponsiveContainer>
          </div>
          <div className="flex flex-wrap gap-3 text-[11px] text-ink-secondary">
            {Object.entries(tones).map(([label, color]) => (
              <span key={label} className="flex items-center gap-1">
                <span className="h-2 w-2" style={{ backgroundColor: color }} />
                {label}
              </span>
            ))}
          </div>
        </>
      ) : (
        <p className="text-xs text-ink-muted">Turnover metrics are unavailable for this selection.</p>
      )}
    </Section>
  )
}

function Matrix({ data }) {
  const stores = [...new Set(data.map(c => c.store_id))].sort()
  const categories = [...new Set(data.map(c => c.category))].sort()
  const cells = new Map(data.map(c => [JSON.stringify([c.store_id, c.category]), c]))
  return (
    <Section title="Store × category risk" note="Share of SKUs classified as stockout risk. Select a cell to open inventory.">
      {data.length ? (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr>
                <th className="border-b border-line p-2">Store</th>
                {categories.map(c => <th key={c} className="border-b border-line p-2">{c}</th>)}
              </tr>
            </thead>
            <tbody>
              {stores.map(s => (
                <tr key={s}>
                  <th className="numbers border-b border-line p-2 font-medium">{s}</th>
                  {categories.map(c => {
                    const cell = cells.get(JSON.stringify([s, c]))
                    return (
                      <td key={c} className="border border-line">
                        {cell ? (
                          <Link
                            to={`/inventory?${new URLSearchParams({ store_id: s, category: c })}`}
                            className="numbers block px-3 py-3 text-center hover:underline"
                            style={{ backgroundColor: `rgba(167, 94, 69, ${0.04 + (Math.min(100, cell.stockout_pct) / 100) * 0.38})` }}
                          >
                            {pct(cell.stockout_pct)}
                          </Link>
                        ) : (
                          <span className="block p-2 text-center">—</span>
                        )}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-xs text-ink-muted">No store-category breakdown available.</p>
      )}
    </Section>
  )
}

function Elasticity({ data, note, correlation }) {
  return (
    <Section title="Discount & price vs. demand" note={note || 'Observed SKU-day sales by price relative to each SKU median.'}>
      {data.length ? (
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
              <CartesianGrid vertical={false} stroke="#e2dfd9" />
              <XAxis dataKey="price_band" tick={tick} />
              <YAxis tick={tick} width={42} />
              <Tooltip content={<HairlineTooltip />} />
              <Bar dataKey="avg_daily_units_sold" name="Avg daily units" fill="#0f5247" maxBarSize={36} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="mb-2 text-xs text-ink-muted">{note || 'Price variation is unavailable in this selection.'}</p>
      )}
      <p className="numbers text-xs text-ink-secondary">
        Discount/units correlation · {correlation == null ? 'Unavailable' : decimal(correlation, 2)}. Association does not establish causation.
      </p>
    </Section>
  )
}

export default function InsightsPage() {
  const { activeDataset, activeDatasetId, datasetVersion, user } = useAuth()
  const settings = useWorkspaceSettings()
  const [days, setDays] = useState(90)
  const [store, setStore] = useState('')
  const [category, setCategory] = useState('')
  const [weekly, setWeekly] = useState(false)
  const [view, setView] = useState('overview')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const templateKey = JSON.stringify(['stockwise.custom-insights.v1', user?.uid || 'guest',
    activeDatasetId || 'demo', datasetVersion || 'demo'])

  const products = useApi('/products', { limit: 1 })
  const insights = useApi('/analytics/insights', {
    days, store_id: store, category,
    start_date: view === 'custom' ? startDate : '',
    end_date: view === 'custom' ? endDate : '',
  })

  const trendData = useMemo(() => {
    const raw = insights.data?.daily_trend || []
    if (!weekly) return raw.map(d => ({ ...d, date: String(d.date).slice(0, 10) }))
    const buckets = new Map()
    for (const row of raw) {
      const key = weekStart(row.date)
      const prev = buckets.get(key) || { date: key, units_sold: 0, revenue: 0 }
      prev.units_sold += Number(row.units_sold || 0)
      prev.revenue += Number(row.revenue || 0)
      buckets.set(key, prev)
    }
    return [...buckets.values()].sort((a, b) => a.date.localeCompare(b.date))
  }, [insights.data, weekly])

  const d = insights.data
  const sections = d && {
    'insights.trend': <Trend data={trendData} weekly={weekly} setWeekly={setWeekly} />,
    'insights.timeline': <Timeline data={d.stockout_timeline || []} />,
    'insights.scatter': <ScatterPanel data={d.turnover_scatter || []} />,
    'insights.matrix': <Matrix data={d.store_category_matrix || []} />,
    'insights.elasticity': (
      <Elasticity
        data={d.price_elasticity || []}
        note={d.price_elasticity_note}
        correlation={d.discount_correlation}
      />
    ),
  }

  return (
    <>
      <PageTitle
        title="Supply-chain insights"
        sub={`${activeDataset?.label || 'Demo Dataset'} · demand, inventory exposure and pricing.`}
      />
      <div className="mb-4 flex gap-4" role="tablist" aria-label="Insights view">
        {[['overview', 'Overview'], ['custom', 'Custom Insights']].map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={view === id}
            className={view === id ? 'border-b border-accent text-accent' : 'text-ink-secondary'}
            onClick={() => setView(id)}>{label}</button>
        ))}
      </div>
      <div className="mb-5 flex flex-wrap items-center gap-2 border-y border-line py-3">
        <select aria-label="Date range" className={control} value={days} onChange={e => setDays(Number(e.target.value))}>
          {[14, 30, 90, 180, 365, 730].map(n => <option key={n} value={n}>{n} days</option>)}
        </select>
        {view === 'custom' && <>
          <label className="text-xs">From <input type="date" className={control} value={startDate}
            max={endDate || undefined} onChange={e => setStartDate(e.target.value)} /></label>
          <label className="text-xs">To <input type="date" className={control} value={endDate}
            min={startDate || undefined} onChange={e => setEndDate(e.target.value)} /></label>
          {(startDate || endDate) && <button type="button" className="text-xs text-accent"
            onClick={() => { setStartDate(''); setEndDate('') }}>Clear dates</button>}
        </>}
        {[
          ['Store', store, setStore, 'stores'],
          ['Category', category, setCategory, 'categories'],
        ].map(([label, value, setter, key]) => (
          <select key={label} aria-label={label} className={control} value={value} onChange={e => setter(e.target.value)}>
            <option value="">All {label.toLowerCase()}s</option>
            {products.data?.filters[key]?.map(v => <option key={v}>{v}</option>)}
          </select>
        ))}
        <span className="numbers ml-auto text-xs text-ink-muted">{num(d?.turnover_scatter?.length)} SKUs</span>
      </div>
      <StateFeedback loading={insights.loading} error={insights.error} retry={insights.retry}>
        {d && view === 'custom' && <CustomInsightsPanel key={templateKey} data={d} storageKey={templateKey} />}
        {d && view === 'overview' && (
          <div className="grid gap-6">
            {settings.panelOrder
              .filter(id => sections[id] && settings.visiblePanels[id] !== false)
              .map(id => <div key={id}>{sections[id]}</div>)}
          </div>
        )}
      </StateFeedback>
    </>
  )
}
