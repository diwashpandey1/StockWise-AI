import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import PanelControls from './PanelControls'

export default function CustomizeDrawer({ onClose }) {
  const dialog = useRef(null)
  useEffect(() => {
    const element = dialog.current
    if (!element.open) element.showModal()
  }, [])
  return <dialog ref={dialog} onClose={onClose} className="fixed inset-y-0 right-0 left-auto m-0 h-full max-h-full w-full max-w-[400px] border-l border-line bg-canvas p-5 text-ink backdrop:bg-black/20">
    <div className="mb-5 flex items-center justify-between">
      <h2 className="text-lg font-semibold">Customize dashboard</h2>
      <button autoFocus className="text-xs text-ink-secondary underline" onClick={onClose}>Close</button>
    </div>
    {['overview', 'insights'].map(group => <section key={group} className="mb-5 border-t border-line pt-3">
      <h3 className="mb-1 text-sm font-semibold">{group === 'overview' ? 'Overview' : 'Insights'}</h3>
      <PanelControls group={group} />
    </section>)}
    <Link to="/settings" onClick={onClose} className="text-xs text-accent underline">Open workspace settings</Link>
  </dialog>
}
