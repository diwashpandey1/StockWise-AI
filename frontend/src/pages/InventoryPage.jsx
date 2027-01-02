import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { control, Ledger, PageTitle } from '../components/Ledger'
import StateFeedback from '../components/StateFeedback'
import { useAuth } from '../context/AuthContext'
import { useApi } from '../services/useApi'
import { useWorkspaceSettings } from '../services/workspaceSettings'
import { num } from '../utils/formatters'

const fields = [['store_id', 'Store', 'stores'], ['category', 'Category', 'categories'],
  ['abc_class', 'ABC', 'abc_classes'], ['health_status', 'Status', 'health_statuses']]

export default function InventoryPage() {
  const { updatePreferences } = useAuth()
  const { savedFilters } = useWorkspaceSettings()
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('search') || '')
  const [presetName, setPresetName] = useState('')
  const timer = useRef(null)
  useEffect(() => () => clearTimeout(timer.current), [])
  const query = Object.fromEntries(['search', ...fields.map(f => f[0])].map(k => [k, params.get(k)]))
  const result = useApi('/products', { ...query, limit: 1000 })
  function update(key, value) {
    setParams(old => { const next = new URLSearchParams(old); value ? next.set(key, value) : next.delete(key); return next })
  }
  function changeSearch(value) {
    setSearch(value)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => update('search', value), 300)
  }
  function reset() { clearTimeout(timer.current); setSearch(''); setParams({}) }
  function savePreset(e) {
    e.preventDefault()
    const name = presetName.trim()
    if (!name) return
    const filters = Object.fromEntries(Object.entries({ ...query, search }).filter(([, value]) => value))
    updatePreferences(old => ({ ...old, savedFilters: [...old.savedFilters, { id: crypto.randomUUID(), name, filters }] }))
    setPresetName('')
  }
  function applyPreset(preset) {
    clearTimeout(timer.current)
    setSearch(preset.filters.search || '')
    setParams(preset.filters)
  }
  function deletePreset(id) {
    updatePreferences(old => ({ ...old, savedFilters: old.savedFilters.filter(p => p.id !== id) }))
  }
  return <>
    <PageTitle title="Inventory ledger" sub="Store-level stock, reorder points and coverage." />
    <div className="flex flex-wrap items-center gap-2 border-y border-line py-3">
      <input className={`${control} min-w-40`} placeholder="Search SKU or product" value={search} onChange={e => changeSearch(e.target.value)} />
      {fields.map(([key, label, options]) => <select key={key} aria-label={label} className={control}
        value={params.get(key) || ''} onChange={e => update(key, e.target.value)}>
        <option value="">{label}: All</option>{result.data?.filters[options]?.map(v => <option key={v}>{v}</option>)}
      </select>)}
      <button className="px-1 text-xs text-ink-secondary underline" onClick={reset}>Reset</button>
      <span className="numbers ml-auto text-xs text-ink-muted">{num(result.data?.total)} matches</span>
    </div>
    <section className="border-b border-line py-3">
      <form onSubmit={savePreset} className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium">Filter presets</span>
        <input className={control} aria-label="Preset name" placeholder="Preset name" maxLength={60}
          value={presetName} onChange={e => setPresetName(e.target.value)} />
        <button className={control} disabled={!presetName.trim()}>Save current filters</button>
      </form>
      {savedFilters.length > 0 && <div className="mt-2 flex flex-wrap gap-3">
        {savedFilters.map(preset => <div key={preset.id} className="flex items-center gap-2 border-b border-line text-xs">
          <button className="py-1 text-accent hover:underline" onClick={() => applyPreset(preset)}>{preset.name}</button>
          <button aria-label={`Delete preset ${preset.name}`} className="text-ink-muted" onClick={() => deletePreset(preset.id)}>Delete</button>
        </div>)}
      </div>}
    </section>
    <StateFeedback {...result} empty={result.data?.total === 0}>
      {result.data && <Ledger rows={result.data.items} />}
    </StateFeedback>
  </>
}
