export default function StateFeedback({ loading, error, retry, empty, children }) {
  if (loading) return <div aria-label="Loading" className="space-y-3 py-6">{[0, 1, 2].map(i =>
    <div key={i} className="h-3 rounded-[2px] bg-[#ebe8e2]" style={{ width: `${90 - i * 19}%` }} />)}</div>
  if (error) return <div role="alert" className="my-4 flex items-center justify-between border-l-[3px] border-[#b91c1c] bg-hover px-4 py-3 text-xs text-[#991b1b]">
    {error}<button className="underline" onClick={retry}>Retry</button></div>
  if (empty) return <div className="border-y border-line py-8 text-ink-muted">No matching records.</div>
  return children
}
