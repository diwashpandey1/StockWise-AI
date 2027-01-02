import { useMemo, useState } from 'react'
import { control, primary } from './Ledger'
import { generateSyntheticCsv, syntheticPresets } from '../services/syntheticCsv'

export default function SyntheticCsvDialog({ onClose, onInspect }) {
  const [preset, setPreset] = useState('Clean Daily Grid')
  const [settings, setSettings] = useState({
    start_date: '2025-01-01', days: 120, stores: 2, products: 3,
    demand_profile: 'steady', seed: 42, ...syntheticPresets['Clean Daily Grid'],
  })
  const [error, setError] = useState('')
  const preview = useMemo(() => {
    try {
      return { rows: generateSyntheticCsv(settings, { countOnly: true }) }
    } catch (err) {
      return { error: err.message }
    }
  }, [settings])
  const change = (key, value) => setSettings(previous => ({ ...previous, [key]: value }))

  function makeFile() {
    const csv = generateSyntheticCsv(settings)
    return new File([csv], `synthetic-seed-${settings.seed}.csv`, { type: 'text/csv' })
  }

  function generate(download) {
    try {
      const file = makeFile()
      setError('')
      if (download) {
        const url = URL.createObjectURL(file)
        const link = document.createElement('a')
        link.href = url
        link.download = file.name
        link.click()
        URL.revokeObjectURL(url)
      } else {
        onClose()
        onInspect(file)
      }
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onKeyDown={e => { if (e.key === 'Escape') onClose() }}>
      <section role="dialog" aria-modal="true" aria-labelledby="synthetic-title"
        className="max-h-[90vh] w-full max-w-xl overflow-y-auto border border-line bg-surface p-5 shadow-lg">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="synthetic-title" className="text-lg font-semibold">Generate Synthetic CSV</h2>
          <button type="button" className={control} onClick={onClose}>Close</button>
        </div>
        <div className="grid gap-3 text-sm sm:grid-cols-2">
          <label>Preset
            <select autoFocus className={`${control} mt-1 block w-full`} value={preset} onChange={e => {
              setPreset(e.target.value)
              setSettings(old => ({ ...old, ...syntheticPresets[e.target.value] }))
            }}>
              {Object.keys(syntheticPresets).map(name => <option key={name}>{name}</option>)}
            </select>
          </label>
          <label>Demand profile
            <select className={`${control} mt-1 block w-full`} value={settings.demand_profile}
              onChange={e => change('demand_profile', e.target.value)}>
              {['steady', 'seasonal', 'trend_up', 'promo_spikes', 'epidemic_shocks'].map(name => <option key={name}>{name}</option>)}
            </select>
          </label>
          <label>Start date
            <input type="date" className={`${control} mt-1 block w-full`} value={settings.start_date}
              onChange={e => change('start_date', e.target.value)} />
          </label>
          {[
            ['days', 'Days', 1, 730, 1], ['stores', 'Stores', 1, 250000, 1],
            ['products', 'Products', 1, 250000, 1], ['seed', 'Seed', 0, 4294967295, 1],
            ['duplicate_rate', 'Duplicate rate', 0, 1, 0.01], ['missing_day_rate', 'Missing-day rate', 0, 1, 0.01],
          ].map(([key, title, min, max, step]) => (
            <label key={key}>{title}
              <input type="number" min={min} max={max} step={step} className={`${control} mt-1 block w-full`}
                value={settings[key]} onChange={e => change(key, e.target.value === '' ? NaN : Number(e.target.value))} />
            </label>
          ))}
        </div>
        <div className="mt-4 border border-line bg-hover p-3 text-sm" aria-live="polite">
          <span className="font-medium">Rows to generate</span>
          <span className="ml-2 numbers">{preview.rows?.toLocaleString() ?? '—'}</span>
          <p className="mt-1 text-xs text-ink-secondary">
            {preview.error || 'Exact count for the current seed, including duplicates and missing days. The CSV header is excluded.'}
          </p>
        </div>
        <p className="mt-3 text-xs text-ink-secondary">Generated locally. The seed is included in the CSV filename. Maximum 250,000 rows.</p>
        {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
        <div className="mt-4 flex gap-3">
          <button type="button" className={primary} onClick={() => generate(false)}>Generate &amp; inspect</button>
          <button type="button" className={control} onClick={() => generate(true)}>Download CSV</button>
        </div>
      </section>
    </div>
  )
}
