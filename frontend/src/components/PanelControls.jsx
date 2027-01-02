import { useAuth } from '../context/AuthContext'
import { panels, useWorkspaceSettings } from '../services/workspaceSettings'

export default function PanelControls({ group }) {
  const { updatePreferences } = useAuth()
  const settings = useWorkspaceSettings()
  const labels = Object.fromEntries(panels)
  const order = settings.panelOrder.filter(id => id.startsWith(group + '.'))

  function toggle(id) {
    updatePreferences(old => ({
      ...old,
      visiblePanels: { ...old.visiblePanels, [id]: !old.visiblePanels[id] },
    }))
  }

  function move(id, direction) {
    updatePreferences(old => {
      const next = [...old.panelOrder]
      const groupOrder = next.filter(key => key.startsWith(group + '.'))
      const neighbor = groupOrder[groupOrder.indexOf(id) + direction]
      if (!neighbor) return old
      const a = next.indexOf(id)
      const b = next.indexOf(neighbor)
      ;[next[a], next[b]] = [next[b], next[a]]
      return { ...old, panelOrder: next }
    })
  }

  return (
    <div>
      {order.map((id, index) => (
        <div key={id} className="flex items-center gap-3 border-b border-line py-2.5 text-xs">
          <label className="flex flex-1 items-center gap-2">
            <input
              type="checkbox"
              className="accent-action"
              checked={settings.visiblePanels[id] !== false}
              onChange={() => toggle(id)}
            />
            {labels[id]}
          </label>
          <button
            aria-label={`Move ${labels[id]} up`}
            className="px-2 text-ink-secondary"
            disabled={index === 0}
            onClick={() => move(id, -1)}
          >
            ↑
          </button>
          <button
            aria-label={`Move ${labels[id]} down`}
            className="px-2 text-ink-secondary"
            disabled={index === order.length - 1}
            onClick={() => move(id, 1)}
          >
            ↓
          </button>
        </div>
      ))}
    </div>
  )
}
