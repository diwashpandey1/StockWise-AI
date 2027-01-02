import { decimal } from '../utils/formatters'
export default function CoverageBar({ days, lead }) {
  const width = Math.max(0, Math.min(100, (days ?? 0) / 30 * 100))
  const tick = Math.max(0, Math.min(100, (lead ?? 0) / 30 * 100))
  return <span className="inline-flex items-center gap-2 whitespace-nowrap">
    <span className="relative h-[5px] w-14 rounded-[2px] bg-line">
      <span className="absolute inset-y-0 left-0 rounded-[2px] bg-accent" style={{ width: `${width}%` }} />
      <span className="absolute -top-[3px] h-[11px] w-px bg-ink-secondary" style={{ left: `${tick}%` }} />
    </span><span className="numbers text-xs">{decimal(days)}d</span>
  </span>
}
