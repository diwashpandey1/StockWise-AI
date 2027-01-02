import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AbcTag, StatusDot } from '../components/StatusDot'
import CustomizeDrawer from '../components/CustomizeDrawer'
import MetricStrip from '../components/MetricStrip'
import StateFeedback from '../components/StateFeedback'
import { heading, Ledger, PageTitle, SkuCell } from '../components/Ledger'
import { useApi } from '../services/useApi'
import { useWorkspaceSettings } from '../services/workspaceSettings'
import { decimal, modelLabel, money, num, pct } from '../utils/formatters'
import { statusColor } from '../utils/status'

const healthOrder = ['Healthy', 'Stockout Risk', 'Low Stock', 'Overstock', 'Dead Stock']
const queueCols = [
  { key: 'sku_key', label: 'SKU / Product', render: item => <SkuCell item={item} /> },
  { key: 'store_id', label: 'Store', mono: true },
  { key: 'health_status', label: 'Status', render: item => <StatusDot status={item.health_status} /> },
  { key: 'days_to_stockout', label: 'Cover', numeric: true, format: decimal },
  { key: 'suggested_order_qty', label: 'Qty', numeric: true, format: num },
  { key: 'estimated_order_cost', label: 'Cost', numeric: true, render: item => money(item.suggested_order_qty * item.unit_cost) },
]

export default function OverviewPage() {
  const dash = useApi('/analytics/dashboard')
  const risk = useApi('/analytics/stockout-risk')
  const settings = useWorkspaceSettings()
  const [customizing, setCustomizing] = useState(false)
  const d = dash.data
  const sections = d && {
    'overview.metrics': <MetricStrip items={[
      { label: 'Inventory value', value: money(d.kpis.total_inventory_value), sub: `${num(d.kpis.total_skus)} store-SKUs` },
      { label: 'At-risk SKUs', value: num(d.kpis.at_risk_skus), sub: 'Stockout risk' },
      { label: 'Idle capital', value: money(d.kpis.total_idle_capital), sub: 'Dead stock + overstock' },
      { label: 'Suggested PO', value: num(d.kpis.total_suggested_order_units), sub: money(d.kpis.total_suggested_order_cost) },
      { label: 'Forecast accuracy', value: pct(d.model_summary.accuracy_pct),
        sub: `${modelLabel(d.model_summary.model_name)}${d.model_summary.is_partial_benchmark ? ' · partial benchmark' : ''}` },
    ]} />,
    'overview.queue': <section className="min-w-0">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold tracking-tight">Urgent reorder queue</h2>
        <Link className="text-xs font-medium text-accent hover:underline" to="/risk">Open full queue →</Link>
      </div>
      <p className="mb-3 text-xs text-ink-secondary">Prioritized by stockout timing and revenue impact.</p>
      <StateFeedback {...risk}>{risk.data && <Ledger rows={risk.data.urgent_reorders.slice(0, 8)} columns={queueCols} sortable={false} />}</StateFeedback>
    </section>,
    'overview.health': <section>
      <h2 className={heading}>Inventory health</h2>
      <div className="mb-3 flex h-2.5 overflow-hidden">
        {healthOrder.map(s => <div key={s} style={{ backgroundColor: statusColor(s),
          width: `${d.kpis.total_skus ? 100 * (d.health_breakdown[s] || 0) / d.kpis.total_skus : 0}%` }} />)}
      </div>
      {healthOrder.map(s => <Link key={s} to={`/inventory?health_status=${encodeURIComponent(s)}`}
        className="flex justify-between border-b border-line py-1.5 last:border-0 hover:text-accent">
        <StatusDot status={s} /><span className="numbers text-xs">{num(d.health_breakdown[s])}</span>
      </Link>)}
    </section>,
    'overview.abc': <section>
      <h2 className={heading}>ABC revenue split</h2>
      <div className="grid grid-cols-3 pb-1 text-[10px] uppercase tracking-wider text-ink-muted"><span>Class</span><span className="text-right">SKUs</span><span className="text-right">Revenue</span></div>
      {d.abc_summary.map(t => <div key={t.abc_class} className="grid grid-cols-3 items-center border-b border-line py-1.5 last:border-0">
        <span><AbcTag value={t.abc_class} /></span><span className="numbers text-right text-xs">{num(t.sku_count)}</span>
        <span className="numbers text-right text-xs">{pct(t.revenue_share_pct)}</span></div>)}
    </section>,
    'overview.benchmark': <section>
      <h2 className={heading}>Model benchmark</h2>
      <div className="overflow-x-auto"><table className="w-full text-left text-[11px]">
        <thead className="text-ink-muted"><tr>{['Model', 'MAE', 'RMSE', 'R²', 'WAPE'].map(x => <th key={x} className="py-1 font-medium">{x}</th>)}</tr></thead>
        <tbody>{Object.entries(d.model_summary.metrics || {}).map(([name, m]) => <tr key={name}
          className={name === d.model_summary.model_name ? 'border-l-2 border-ink bg-hover' : 'border-l-2 border-transparent'}>
          <td className="py-1.5 pl-1">{modelLabel(name)}</td><td className="numbers">{decimal(m.mae, 2)}</td>
          <td className="numbers">{decimal(m.rmse, 2)}</td><td className="numbers">{decimal(m.r2, 3)}</td><td className="numbers">{pct(m.wape_pct)}</td>
        </tr>)}</tbody>
      </table></div>
      {d.top_features.length > 0 && <div className="mt-4 space-y-1.5">
        <div className="text-[10px] uppercase tracking-wider text-ink-muted">Leading features</div>
        {d.top_features.slice(0, 5).map(f => <div key={f.feature} className="grid grid-cols-[minmax(0,1fr)_72px] items-center gap-3">
          <span className="numbers truncate text-[10px]">{f.feature}</span><span className="h-1 bg-line">
            <span className="block h-full bg-accent" style={{ width: `${Math.max(0, f.importance) / (d.top_features[0].importance || 1) * 100}%` }} /></span></div>)}
      </div>}
    </section>,
  }
  return <>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <PageTitle title="Operations overview" sub="Inventory position, replenishment priorities and forecast performance." />
      <button className="border border-line-strong bg-surface px-3 py-2 text-xs hover:bg-hover" onClick={() => setCustomizing(true)}>Customize</button>
    </div>
    {customizing && <CustomizeDrawer onClose={() => setCustomizing(false)} />}
    <StateFeedback {...dash}>{d && <div className="grid gap-6">
      {settings.panelOrder.filter(id => sections[id] && settings.visiblePanels[id] !== false)
        .map(id => <div key={id} className="min-w-0">{sections[id]}</div>)}
    </div>}</StateFeedback>
  </>
}
