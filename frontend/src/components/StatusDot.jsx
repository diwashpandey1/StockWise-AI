import { statuses, statusColor } from '../utils/status'
export function StatusDot({ status }) {
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-medium" style={{ color: statuses[status]?.[1] }}>
    <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ backgroundColor: statusColor(status) }} />{status}
  </span>
}
export function AbcTag({ value }) {
  return <span className="numbers inline-block rounded-[2px] border border-line-strong px-1.5 py-0.5 text-[11px] leading-none">{value}</span>
}
