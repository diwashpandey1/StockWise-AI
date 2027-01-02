export default function MetricStrip({ items }) {
  const columns = items.length === 3 ? 'sm:grid-cols-3' : items.length === 4 ? 'sm:grid-cols-4' : 'sm:grid-cols-5'
  return <div className={`grid grid-cols-2 divide-x divide-y divide-line border-y border-line sm:divide-y-0 ${columns}`}>
    {items.map(({ label, value, sub }) =>
      <div key={label} className={`min-w-0 px-3 py-4 first:pl-0 ${items.length === 5 ? 'sm:col-span-1' : ''}`}>
        <div className="text-[10px] font-medium uppercase tracking-[0.1em] text-ink-muted">{label}</div>
        <div className="numbers mt-1 text-[clamp(17px,2vw,25px)] font-medium leading-tight tracking-[-0.055em]">{value}</div>
        {sub && <div className="mt-1 text-[11px] text-ink-secondary">{sub}</div>}
      </div>)}
  </div>
}
