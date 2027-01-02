import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { control, PageTitle, primary } from '../components/Ledger'
import MetricStrip from '../components/MetricStrip'
import StateFeedback from '../components/StateFeedback'
import { api } from '../services/api'
import { useApi } from '../services/useApi'
import { useWorkspaceSettings } from '../services/workspaceSettings'
import { decimal, money, num } from '../utils/formatters'

const defaults = { service_level: .95, lead_time_shift: 0, demand_multiplier: 1, holding_cost_rate: .22,
  useHolding: false, store_id: '', category: '' }
function requestBody(form) {
  return { service_level: form.service_level, lead_time_shift: form.lead_time_shift,
    demand_multiplier: form.demand_multiplier, holding_cost_rate: form.useHolding ? form.holding_cost_rate : null,
    store_id: form.store_id || null, category: form.category || null }
}
function Slider({ label, value, min, max, step, display, onChange, children }) {
  return <div className="space-y-2">
    <div className="flex items-center justify-between gap-2"><span className="text-xs font-medium">{label}</span>
      <span className="numbers text-xs">{display}</span></div>
    <input aria-label={label} type="range" min={min} max={max} step={step} value={value}
      onChange={e => onChange(Number(e.target.value))} />
    {children}
  </div>
}
const impactFields = [['safety_stock', 'Safety stock'], ['rop', 'ROP'], ['days_to_stockout', 'Cover days'],
  ['health_status', 'Status'], ['suggested_order_qty', 'Order qty']]
function displayImpact(value) { return typeof value === 'number' ? decimal(value, 1) : value ?? '—' }

export default function ScenarioPage() {
  const settings = useWorkspaceSettings()
  const [initial] = useState(() => ({ ...defaults, service_level: settings.defaultServiceLevel,
    lead_time_shift: settings.defaultLeadTimeShift, useHolding: settings.defaultHoldingCostRate != null,
    holding_cost_rate: settings.defaultHoldingCostRate ?? defaults.holding_cost_rate }))
  const [form, setForm] = useState(initial)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const products = useApi('/products', { limit: 1 })
  useEffect(() => {
    const controller = new AbortController()
    api('/forecast/scenario', { body: requestBody(initial), signal: controller.signal }).then(
      data => { if (!controller.signal.aborted) { setResult(data); setBusy(false) } },
      err => { if (err.name !== 'AbortError') { setError(err.message); setBusy(false) } },
    )
    return () => controller.abort()
  }, [initial])
  function update(key, value) { setForm(old => ({ ...old, [key]: value })) }
  async function run(values) {
    setBusy(true); setError('')
    try { setResult(await api('/forecast/scenario', { body: requestBody(values) })) }
    catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  function reset() { setForm(initial); run(initial) }
  const counts = Object.entries(result?.health_count_comparison || {}).map(([status, v]) => ({ status, baseline: v.before, simulated: v.after }))
  const kpis = result && [
    ['at_risk_skus', 'At-risk SKUs', num], ['total_idle_capital', 'Idle capital', money],
    ['total_suggested_order_units', 'Order units', num], ['total_suggested_order_cost', 'PO cost', money],
  ].map(([key, label, format]) => {
    const before = result.baseline_kpis[key], after = result.simulated_kpis[key], delta = after - before
    return { label, value: `${format(before)} → ${format(after)}`, sub: `${delta > 0 ? '+' : delta < 0 ? '−' : ''}${format(Math.abs(delta))} change` }
  })
  return <>
    <PageTitle title="What-If simulation" sub="Recalculate replenishment decisions against the current inventory snapshot." />
    <div className="grid divide-y divide-line border-y border-line lg:grid-cols-[290px_minmax(0,1fr)] lg:divide-x lg:divide-y-0">
      <form className="space-y-5 py-4 lg:pr-5" onSubmit={e => { e.preventDefault(); run(form) }}>
        <h2 className="text-lg font-semibold">Parameters</h2>
        <Slider label="Service level" value={form.service_level} min={.5} max={.999} step={.001}
          display={`${(form.service_level * 100).toFixed(1)}%`} onChange={v => update('service_level', v)}>
          <div className="flex gap-3">{[.9, .95, .98, .99].map(v => <button type="button" key={v}
            className="numbers text-xs text-accent underline" onClick={() => update('service_level', v)}>{v * 100}</button>)}</div>
        </Slider>
        <Slider label="Lead time shift" value={form.lead_time_shift} min={-10} max={30} step={1}
          display={`${form.lead_time_shift > 0 ? '+' : ''}${form.lead_time_shift}d`} onChange={v => update('lead_time_shift', v)} />
        <Slider label="Demand multiplier" value={form.demand_multiplier} min={.5} max={3} step={.05}
          display={`${decimal(form.demand_multiplier, 2)}×`} onChange={v => update('demand_multiplier', v)} />
        <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={form.useHolding}
          className="accent-action" onChange={e => update('useHolding', e.target.checked)} /> Override holding cost rate</label>
        {form.useHolding && <Slider label="Holding cost rate" value={form.holding_cost_rate} min={.05} max={.6} step={.01}
          display={`${Math.round(form.holding_cost_rate * 100)}%`} onChange={v => update('holding_cost_rate', v)} />}
        {[['store_id', 'Store', 'stores'], ['category', 'Category', 'categories']].map(([key, label, list]) =>
          <label key={key} className="block space-y-1 text-xs"><span>{label}</span>
            <select className={`${control} block w-full`} value={form[key]} onChange={e => update(key, e.target.value)}>
              <option value="">All {label.toLowerCase()}s</option>
              {products.data?.filters[list].map(v => <option key={v}>{v}</option>)}
            </select></label>)}
        <div className="flex items-center gap-3"><button disabled={busy} className={primary}>Run simulation</button>
          <button type="button" onClick={reset} disabled={busy} className="text-xs text-ink-secondary underline">Reset</button></div>
      </form>
      <section className="min-w-0 py-4 lg:pl-5">
        <h2 className="mb-3 text-lg font-semibold">Simulation results</h2>
        <StateFeedback loading={busy && !result} error={error} retry={() => run(form)}>
          {result && <>
            <MetricStrip items={kpis} />
            <h3 className="mb-2 mt-5 text-sm font-semibold">Health distribution</h3>
            <div className="mb-2 flex gap-4 text-[11px] text-ink-secondary"><span>■ Baseline</span><span className="text-accent">■ Simulated</span></div>
            <div className="h-[230px]"><ResponsiveContainer width="100%" height="100%">
              <BarChart data={counts} layout="vertical" margin={{ left: 4, right: 15 }}>
                <CartesianGrid horizontal={false} stroke="#e2dfd9" />
                <XAxis type="number" tick={{ fontSize: 10, fontFamily: 'IBM Plex Mono' }} />
                <YAxis type="category" dataKey="status" width={95} tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ border: '1px solid #cbc6bc', borderRadius: 2, boxShadow: 'none', fontSize: 11 }} />
                <Bar dataKey="baseline" fill="#a8a29e" barSize={8} isAnimationActive={false} />
                <Bar dataKey="simulated" fill="#0f5247" barSize={8} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer></div>
            <h3 className="mb-2 mt-4 text-sm font-semibold">Most impacted SKUs</h3>
            <div className="overflow-x-auto"><table className="w-full text-left text-xs">
              <thead><tr>{['SKU', ...impactFields.map(f => f[1])].map(v => <th key={v}
                className="whitespace-nowrap border-b border-line py-2 pr-3 font-medium text-ink-muted">{v}</th>)}</tr></thead>
              <tbody>{result.impacted_skus.map(p => <tr key={p.sku_key} className="border-b border-line">
                <td className="numbers whitespace-nowrap py-2 pr-3">{p.sku_key}</td>
                {impactFields.map(([key]) => <td key={key} className="numbers whitespace-nowrap py-2 pr-3">
                  {displayImpact(p.before[key])} → {displayImpact(p.after[key])}</td>)}
              </tr>)}</tbody>
            </table></div>
          </>}
        </StateFeedback>
      </section>
    </div>
  </>
}
