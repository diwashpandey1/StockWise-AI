import { useSyncExternalStore } from 'react'

const STORAGE_KEY = 'stockwise.workspace.v1'
export const panels = [
  ['overview.metrics', 'Key metrics'], ['overview.queue', 'Urgent reorder queue'],
  ['overview.health', 'Inventory health'], ['overview.abc', 'ABC revenue split'],
  ['overview.benchmark', 'Model benchmark'], ['insights.trend', 'Demand & revenue trend'],
  ['insights.timeline', 'Stockout countdown'], ['insights.scatter', 'Turnover scatter'],
  ['insights.matrix', 'Store risk heatmap'], ['insights.elasticity', 'Discount & demand'],
]
export const currencies = [['USD', 'USD $'], ['NPR', 'NPR रू'], ['INR', 'INR ₹'], ['EUR', 'EUR €'], ['GBP', 'GBP £']]
const defaults = {
  currency: 'USD', defaultServiceLevel: .95, defaultLeadTimeShift: 0, defaultHoldingCostRate: null,
  visiblePanels: Object.fromEntries(panels.map(([id]) => [id, true])),
  panelOrder: panels.map(([id]) => id), savedFilters: [],
}

function read() {
  try {
    const stored = JSON.parse(globalThis.localStorage?.getItem(STORAGE_KEY) || '{}')
    const ids = new Set(panels.map(([id]) => id))
    const order = [...new Set([...(Array.isArray(stored.panelOrder) ? stored.panelOrder : []), ...ids])]
    return { ...defaults, ...stored, currency: currencies.some(([id]) => id === stored.currency) ? stored.currency : 'USD',
      visiblePanels: { ...defaults.visiblePanels, ...stored.visiblePanels }, panelOrder: order.filter(id => ids.has(id)),
      savedFilters: Array.isArray(stored.savedFilters) ? stored.savedFilters : [] }
  } catch { return { ...defaults } }
}
let settings = read()
const listeners = new Set()
function notify() { listeners.forEach(fn => fn()) }
function subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn) }
export function getWorkspaceSettings() { return settings }
export function updateWorkspaceSettings(update) {
  settings = typeof update === 'function' ? update(settings) : { ...settings, ...update }
  try { globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify(settings)) } catch { /* storage unavailable */ }
  notify()
}
if (typeof window !== 'undefined') window.addEventListener('storage', e => {
  if (e.key === STORAGE_KEY || e.key === null) { settings = read(); notify() }
})
export function useWorkspaceSettings() {
  return useSyncExternalStore(subscribe, getWorkspaceSettings, getWorkspaceSettings)
}
export function movePanel(id, direction) {
  updateWorkspaceSettings(old => {
    const order = [...old.panelOrder]
    const i = order.indexOf(id), j = i + direction
    if (i < 0 || j < 0 || j >= order.length) return old
    ;[order[i], order[j]] = [order[j], order[i]]
    return { ...old, panelOrder: order }
  })
}
