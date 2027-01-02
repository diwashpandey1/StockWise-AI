import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AbcTag, StatusDot } from './StatusDot'
import CoverageBar from './CoverageBar'
import { decimal, money, num } from '../utils/formatters'

export const control = 'rounded border border-line-strong bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent'
export const primary = 'rounded bg-action px-3 py-2 text-xs font-medium text-canvas hover:bg-[#292524]'
export const heading = 'mb-4 text-lg font-semibold tracking-[-0.035em]'
export function PageTitle({ title, sub }) {
  return <div className="mb-5"><h1 className="text-[27px] font-semibold leading-tight tracking-[-0.055em]">{title}</h1>
    {sub && <p className="mt-1 text-xs text-ink-secondary">{sub}</p>}</div>
}
export function SkuCell({ item }) {
  return <Link to={`/forecast/${item.sku_key}`} className="block max-w-48 hover:text-accent">
    <span className="numbers block text-xs font-medium">{item.sku_key}</span>
    <span className="block truncate text-[11px] text-ink-muted">{item.product_name}</span>
  </Link>
}
const baseColumns = [
  { key: 'sku_key', label: 'SKU', render: item => <SkuCell item={item} /> },
  { key: 'store_id', label: 'Store', mono: true }, { key: 'category', label: 'Cat.' },
  { key: 'abc_class', label: 'ABC', render: item => <AbcTag value={item.abc_class} /> },
  { key: 'health_status', label: 'Status', render: item => <StatusDot status={item.health_status} /> },
  { key: 'current_stock', label: 'On Hand', numeric: true, format: num },
  { key: 'rop', label: 'ROP', numeric: true, format: num },
  { key: 'safety_stock', label: 'Safety', numeric: true, format: num },
  { key: 'days_to_stockout', label: 'Cover', render: item => <CoverageBar days={item.days_to_stockout} lead={item.lead_time_days} /> },
  { key: 'inventory_turnover', label: 'Turnover', numeric: true, format: decimal },
  { key: 'idle_capital', label: 'Idle Cap.', numeric: true, format: money },
  { key: 'suggested_order_qty', label: 'Order Qty', numeric: true, format: num },
]
export function Ledger({ rows, columns = baseColumns, sortable = true }) {
  const [sort, setSort] = useState(null)
  const navigate = useNavigate()
  const sorted = sort ? [...rows].sort((a, b) => {
    if (a[sort.key] == null) return 1
    if (b[sort.key] == null) return -1
    const x = a[sort.key], y = b[sort.key]
    return (typeof x === 'number' ? x - y : String(x).localeCompare(String(y))) * sort.dir
  }) : rows
  function toggle(key) { setSort(s => ({ key, dir: s?.key === key ? -s.dir : 1 })) }
  return <div className="overflow-x-auto">
    <table className="w-full border-collapse text-left text-xs">
      <thead className="sticky top-12 z-[1] bg-canvas"><tr>{columns.map(col =>
        <th key={col.key} className={`whitespace-nowrap border-b border-line py-2.5 pr-3 text-[10px] font-medium uppercase tracking-[0.07em] text-ink-muted ${col.numeric ? 'text-right' : ''}`}>
          {sortable ? <button onClick={() => toggle(col.key)}>{col.label}{sort?.key === col.key ? sort.dir === 1 ? ' ↑' : ' ↓' : ''}</button> : col.label}
        </th>)}</tr></thead>
      <tbody>{sorted.map(item => <tr key={item.sku_key} onClick={() => navigate(`/forecast/${item.sku_key}`)} className="cursor-pointer border-b border-line hover:bg-hover">
        {columns.map(col => <td key={col.key} className={`h-[38px] whitespace-nowrap py-1 pr-3 ${col.numeric ? 'numbers text-right' : col.mono ? 'numbers' : ''}`}>
          {col.render ? col.render(item) : col.format ? col.format(item[col.key]) : item[col.key] ?? '—'}
        </td>)}</tr>)}</tbody>
    </table>
  </div>
}
