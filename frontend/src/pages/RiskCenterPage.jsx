import { useState } from 'react'
import { AbcTag, StatusDot } from '../components/StatusDot'
import CoverageBar from '../components/CoverageBar'
import { control, Ledger, PageTitle, primary, SkuCell } from '../components/Ledger'
import MetricStrip from '../components/MetricStrip'
import StateFeedback from '../components/StateFeedback'
import { downloadPo } from '../services/api'
import { useApi } from '../services/useApi'
import { money, num } from '../utils/formatters'

const reorderCols = [
  { key: 'sku_key', label: 'SKU / Product', render: item => <SkuCell item={item} /> },
  { key: 'store_id', label: 'Store', mono: true },
  { key: 'health_status', label: 'Status', render: item => <StatusDot status={item.health_status} /> },
  { key: 'days_to_stockout', label: 'Cover', render: item => <CoverageBar days={item.days_to_stockout} lead={item.lead_time_days} /> },
  { key: 'rop', label: 'ROP', numeric: true, format: num },
  { key: 'suggested_order_qty', label: 'Order Qty', numeric: true, format: num },
  { key: 'unit_cost', label: 'Unit cost', numeric: true, format: money },
  { key: 'estimated_order_cost', label: 'PO cost', numeric: true, render: p => money(p.suggested_order_qty * p.unit_cost) },
  { key: 'lead_time_days', label: 'Lead days', numeric: true, format: num },
  { key: 'recommended_action', label: 'Action' },
]
const excessCols = [
  { key: 'sku_key', label: 'SKU / Product', render: item => <SkuCell item={item} /> },
  { key: 'abc_class', label: 'ABC', render: item => <AbcTag value={item.abc_class} /> },
  { key: 'health_status', label: 'Status', render: item => <StatusDot status={item.health_status} /> },
  ...[['excess_units', 'Excess units', num], ['idle_capital', 'Idle capital', money], ['stock_value', 'Stock value', money]]
    .map(([key, label, format]) => ({ key, label, numeric: true, format })),
  { key: 'recommended_action', label: 'Action' },
]

export default function RiskCenterPage() {
  const result = useApi('/analytics/stockout-risk')
  const products = useApi('/products', { limit: 1 })
  const [tab, setTab] = useState('queue')
  const [store, setStore] = useState('')
  const [low, setLow] = useState(true)
  const [error, setError] = useState('')
  const urgent = result.data?.urgent_reorders || []
  const excess = result.data?.excess_inventory || []
  const queue = urgent.filter(p => (!store || p.store_id === store) && (low || p.health_status !== 'Low Stock'))
  async function exportOrder() {
    try { await downloadPo({ include_low_stock: low, store_id: store }); setError('') } catch (err) { setError(err.message) }
  }
  return <>
    <PageTitle title="Risk & excess" sub="Replenishment actions and capital tied up in stock." />
    <StateFeedback {...result}>{result.data && <>
      <MetricStrip items={[
        { label: 'Urgent items', value: num(urgent.length), sub: 'Risk + low stock' },
        { label: 'Suggested units', value: num(result.data.summary.suggested_order_units) },
        { label: 'Estimated PO', value: money(urgent.reduce((sum, p) => sum + p.suggested_order_qty * p.unit_cost, 0)) },
        { label: 'Excess / dead', value: num(excess.length) },
        { label: 'Idle capital', value: money(result.data.summary.idle_capital) },
      ]} />
      <div className="mt-5 flex gap-5 border-b border-line">
        {[['queue', 'Reorder queue'], ['excess', 'Excess & dead stock']].map(([key, label]) => <button key={key} onClick={() => setTab(key)}
          className={`border-b-2 py-2.5 text-xs font-medium ${tab === key ? 'border-ink' : 'border-transparent text-ink-muted'}`}>{label}</button>)}
      </div>
      {tab === 'queue' ? <>
        <div className="flex flex-wrap items-center gap-3 py-3">
          <select className={control} aria-label="Store" value={store} onChange={e => setStore(e.target.value)}>
            <option value="">All stores</option>{products.data?.filters.stores.map(s => <option key={s}>{s}</option>)}
          </select>
          <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="accent-action" checked={low}
            onChange={e => setLow(e.target.checked)} /> Include low stock</label>
          <button className={`${primary} ml-auto`} onClick={exportOrder}>Export PO (.csv)</button>
        </div>
        {error && <div role="alert" className="text-xs text-[#991b1b]">{error}</div>}
        {queue.length ? <Ledger rows={queue} columns={reorderCols} /> : <StateFeedback empty />}
      </> : <Ledger rows={excess} columns={excessCols} />}
    </>}</StateFeedback>
  </>
}
