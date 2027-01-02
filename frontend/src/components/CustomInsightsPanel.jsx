import { useMemo, useState } from 'react'
import { Area, Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts'
import { control, primary } from './Ledger'

const presets = [
  'Total Revenue', 'Gross Profit', 'Gross Margin %', 'Effective Discount %',
  'Price vs Competitor Gap %', 'Inventory Value', 'Days of Cover', 'Sell-Through Rate',
  'Promo Lift Ratio', 'Epidemic Demand Impact %',
]
const sources = {
  daily_trend: { label: 'Daily sales', x: ['date'], y: ['revenue', 'units_sold', 'avg_price'], groups: [] },
  turnover_scatter: { label: 'SKU inventory', x: ['sku_key', 'store_id', 'category', 'inventory_turnover'],
    y: ['inventory_turnover', 'stock_value', 'idle_capital', 'total_revenue'], groups: ['store_id', 'category', 'abc_class', 'health_status'] },
  store_category_matrix: { label: 'Store and category', x: ['store_id', 'category'],
    y: ['sku_count', 'at_risk_count', 'dead_stock_count', 'stockout_pct', 'revenue', 'idle_capital'],
    groups: ['store_id', 'category'] },
}
const colors = ['#0f5247', '#a48248', '#657684', '#a65d50', '#527364', '#78716c']
const emptyRows = []
const initial = {
  name: 'Sales chart', source: 'daily_trend', type: 'line', x: 'date', y: 'revenue',
  group: '', preset: 'Total Revenue', text: 'Revenue is {{Total Revenue}}.',
}
const normalize = s => String(s).toLowerCase().replace(/[^a-z0-9]/g, '')
const display = value => typeof value === 'number' && Number.isFinite(value)
  ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : 'N/A'

function readTemplates(key) {
  try {
    const saved = JSON.parse(globalThis.localStorage?.getItem(key) || '[]')
    return Array.isArray(saved) ? saved.filter(t => t && sources[t.source] && Array.isArray(sources[t.source].y)) : []
  } catch { return [] }
}

function chartData(rows, config) {
  const groups = config.group ? Array.from(new Set(rows.map(row => String(row[config.group] ?? 'Unknown')))) : ['Value']
  const series = groups.map((name, i) => ({ name, key: `series_${i}`, color: colors[i % colors.length] }))
  const points = new Map()
  const counts = new Map()
  const average = ['avg_price', 'inventory_turnover', 'stockout_pct'].includes(config.y)
  for (const row of rows) {
    const x = row[config.x], y = row[config.y]
    if (x == null || typeof y !== 'number' || !Number.isFinite(y)) continue
    const group = config.group ? String(row[config.group] ?? 'Unknown') : 'Value'
    const key = series[groups.indexOf(group)].key
    const point = points.get(String(x)) || { x }
    point[key] = (point[key] || 0) + y
    const countKey = JSON.stringify([String(x), key])
    counts.set(countKey, (counts.get(countKey) || 0) + 1)
    points.set(String(x), point)
  }
  if (average) {
    for (const [x, point] of points) {
      for (const { key } of series) {
        const count = counts.get(JSON.stringify([x, key]))
        if (count) point[key] /= count
      }
    }
  }
  return { points: [...points.values()], series }
}

export default function CustomInsightsPanel({ data, storageKey }) {
  const [config, setConfig] = useState(initial)
  const [templates, setTemplates] = useState(() => readTemplates(storageKey))
  const [notice, setNotice] = useState('')
  const update = (key, value) => setConfig(old => ({ ...old, [key]: value }))
  const source = sources[config.source] || sources.daily_trend
  const rows = data?.[config.source] || emptyRows
  const { points, series } = useMemo(() => chartData(rows, config), [rows, config])
  const metrics = data?.custom_metrics || {}
  const variables = new Map(Object.entries(metrics).map(([key, value]) => [normalize(key), value]))
  for (const field of source.y) {
    if (!variables.has(normalize(field))) {
      const values = rows.map(row => row[field]).filter(v => typeof v === 'number' && Number.isFinite(v))
      variables.set(normalize(field), values.length ? values.reduce((a, b) => a + b, 0) : null)
    }
  }
  const text = config.text.replace(/\{\{\s*([^{}]+?)\s*\}\}/g, (_, name) => display(variables.get(normalize(name))))
  function changeSource(value) {
    const next = sources[value]
    setConfig(old => ({ ...old, source: value, x: next.x[0], y: next.y[0], group: '' }))
  }
  function save(next) {
    try {
      globalThis.localStorage.setItem(storageKey, JSON.stringify(next))
      setTemplates(next)
      setNotice('Templates saved in this browser.')
    } catch { setNotice('Browser storage is unavailable.') }
  }
  function saveCurrent() {
    const name = config.name.trim()
    if (!name) { setNotice('Enter a template name.'); return }
    save([...templates.filter(t => t.name !== name), { ...config, name }])
  }
  function select(label, value, options, onChange) {
    return <label className="text-xs">{label}
      <select className={`${control} mt-1 block w-full`} value={value} onChange={e => onChange(e.target.value)}>
        {options.map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select>
    </label>
  }
  const options = values => values.map(v => [v, v])
  return (
    <section className="grid gap-5">
      <div className="border border-line bg-surface p-4">
        <h2 className="mb-3 text-lg font-semibold">Custom Insights</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {select('Data source', config.source, Object.entries(sources).map(([id, item]) => [id, item.label]), changeSource)}
          {select('Chart type', config.type, options(['line', 'bar', 'area', 'scatter', 'stacked_bar']), v => update('type', v))}
          {select('X axis', config.x, options(source.x), v => update('x', v))}
          {select('Y axis', config.y, options(source.y), v => update('y', v))}
          {select('Group by', config.group, [['', 'None'], ...options(source.groups)], v => update('group', v))}
          {select('KPI formula', config.preset, options(presets), v => update('preset', v))}
        </div>
        <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {presets.map(preset => <button type="button" key={preset} onClick={() => update('preset', preset)}
            className={`border p-2 text-left ${config.preset === preset ? 'border-accent' : 'border-line'}`}>
            <span className="block text-xs text-ink-secondary">{preset}</span>
            <span className="numbers text-lg font-semibold">{display(metrics[preset])}</span>
          </button>)}
        </div>
        {points.length ? <div className="mt-4 h-72">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={points}>
              <CartesianGrid stroke="#e2dfd9" vertical={false} />
              <XAxis dataKey="x" type={config.type === 'scatter' && config.x === 'inventory_turnover' ? 'number' : 'category'} />
              <YAxis /><Tooltip />
              {series.map(s => config.type === 'line'
                ? <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} dot={false} />
                : config.type === 'area' ? <Area key={s.key} dataKey={s.key} name={s.name} stroke={s.color} fill={s.color} fillOpacity={.2} />
                  : config.type === 'scatter' ? <Scatter key={s.key} dataKey={s.key} name={s.name} fill={s.color} />
                    : <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color}
                        stackId={config.type === 'stacked_bar' ? 'total' : undefined} />)}
            </ComposedChart>
          </ResponsiveContainer>
        </div> : <p className="mt-4 text-xs text-ink-secondary">No chart data for this selection.</p>}
      </div>
      <div className="border border-line bg-surface p-4">
        <h3 className="mb-2 font-semibold">Insight text</h3>
        <p className="mb-2 text-xs text-ink-secondary">Use variables such as {'{{Total Revenue}}'} or {'{{units_sold}}'}.</p>
        <textarea className={`${control} min-h-20 w-full`} value={config.text} onChange={e => update('text', e.target.value)} />
        <p className="mt-2 text-sm">{text}</p>
      </div>
      <div className="border border-line bg-surface p-4">
        <h3 className="mb-2 font-semibold">Saved templates</h3>
        <div className="flex flex-wrap gap-2">
          <input aria-label="Template name" className={control} value={config.name} onChange={e => update('name', e.target.value)} />
          <button type="button" className={primary} onClick={saveCurrent}>Save template</button>
        </div>
        {templates.map(t => <div key={t.name} className="mt-2 flex gap-3 text-sm">
          <button type="button" className="text-accent" onClick={() => setConfig({ ...initial, ...t })}>{t.name}</button>
          <button type="button" className="text-ink-secondary" onClick={() => save(templates.filter(item => item.name !== t.name))}>Delete</button>
        </div>)}
        {notice && <p className="mt-2 text-xs text-ink-secondary">{notice}</p>}
      </div>
    </section>
  )
}
