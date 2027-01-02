import { Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AbcTag } from '../components/StatusDot'
import { Ledger, PageTitle, SkuCell } from '../components/Ledger'
import StateFeedback from '../components/StateFeedback'
import { useApi } from '../services/useApi'
import { money, num, pct } from '../utils/formatters'

const colors = { A: '#44403c', B: '#78716c', C: '#a8a29e' }
const columns = [
  { key: 'sku_key', label: 'SKU / Product', render: item => <SkuCell item={item} /> },
  { key: 'abc_class', label: 'Class', render: item => <AbcTag value={item.abc_class} /> },
  { key: 'total_revenue', label: 'Revenue', numeric: true, format: money },
  { key: 'revenue_share_pct', label: 'Share', numeric: true, format: pct },
  { key: 'cumulative_revenue_pct', label: 'Cumulative', numeric: true, format: pct },
  { key: 'stock_value', label: 'Stock value', numeric: true, format: money },
]

export default function AbcAnalysisPage() {
  const abc = useApi('/analytics/abc-analysis')
  const products = useApi('/products', { sort_by: 'total_revenue', sort_order: 'desc', limit: 1000 })
  const tiers = abc.data?.tiers || []
  const tierBySku = Object.fromEntries((products.data?.items || []).map(p => [p.sku_key, p.abc_class]))
  return <>
    <PageTitle title="ABC revenue analysis" sub="Revenue concentration across store-SKUs." />
    <StateFeedback {...abc}>{abc.data && <>
      <div className="grid divide-y divide-line border-y border-line sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        {tiers.map(t => <section key={t.abc_class} className="px-4 py-4 first:pl-0">
          <div className="flex items-center gap-2"><AbcTag value={t.abc_class} /><span className="text-xs uppercase tracking-wider text-ink-muted">Class {t.abc_class}</span></div>
          <div className="numbers mt-2 text-2xl font-medium tracking-tight">{pct(t.revenue_share_pct)}</div>
          <div className="mt-2 space-y-1 text-xs text-ink-secondary">
            <div><span className="numbers">{num(t.sku_count)}</span> SKUs · <span className="numbers">{num(t.stockout_risk_count)}</span> at risk</div>
            <div>Revenue <span className="numbers">{money(t.total_revenue)}</span></div>
            <div>Stock value <span className="numbers">{money(t.inventory_value)}</span></div>
          </div>
        </section>)}
      </div>
      <h2 className="mb-2 mt-6 text-lg font-semibold">Revenue concentration</h2>
      <div className="h-[320px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={abc.data.pareto} margin={{ top: 12, right: 8, left: 8, bottom: 8 }}>
            <CartesianGrid vertical={false} stroke="#e2dfd9" />
            <XAxis dataKey="sku_key" tick={false} axisLine={false} />
            <YAxis yAxisId="revenue" tickFormatter={v => `$${Math.round(v / 1000)}k`} width={64} tick={{ fontSize: 10 }} />
            <YAxis yAxisId="share" orientation="right" domain={[0, 100]} tickFormatter={v => `${v}%`} width={42} tick={{ fontSize: 10 }} />
            <Tooltip formatter={(v, name) => name === 'Cumulative %' ? pct(v) : money(v)}
              contentStyle={{ border: '1px solid #cbc6bc', borderRadius: 2, boxShadow: 'none', fontFamily: 'IBM Plex Mono', fontSize: 11 }} />
            <Bar yAxisId="revenue" dataKey="total_revenue" name="Revenue" isAnimationActive={false}>
              {abc.data.pareto.map(p => <Cell key={p.sku_key} fill={colors[tierBySku[p.sku_key]] || colors.C} />)}
            </Bar>
            <Line yAxisId="share" dataKey="cumulative_revenue_pct" name="Cumulative %" stroke="#0f5247" strokeWidth={2} dot={false} isAnimationActive={false} />
            {[80, 95].map(n => <ReferenceLine key={n} yAxisId="share" y={n} stroke="#78716c" strokeDasharray="3 4" />)}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </>}</StateFeedback>
    <h2 className="mb-3 mt-6 text-lg font-semibold">Revenue ledger</h2>
    <StateFeedback {...products}>{products.data && <Ledger rows={products.data.items} columns={columns} />}</StateFeedback>
  </>
}
