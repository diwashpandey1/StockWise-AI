import { useEffect, useState } from 'react'
import { control, PageTitle } from '../components/Ledger'
import PanelControls from '../components/PanelControls'
import { useAuth } from '../context/AuthContext'
import { clearUserCache, getCacheStats } from '../services/localCache'
import { currencies, useWorkspaceSettings } from '../services/workspaceSettings'
import { decimal, num } from '../utils/formatters'

export default function SettingsPage() {
  const { user, updatePreferences } = useAuth()
  const settings = useWorkspaceSettings()
  const [stats, setStats] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    getCacheStats(user?.uid).then(
      value => { if (active) setStats(value) },
      () => { if (active) setError('Browser storage is unavailable.') },
    )
    return () => { active = false }
  }, [user?.uid])

  async function clearCache() {
    try {
      await clearUserCache(user?.uid)
      setStats(await getCacheStats(user?.uid))
      setError('')
    } catch {
      setError('Unable to clear browser cache.')
    }
  }

  return (
    <>
      <PageTitle title="Workspace settings" sub="Preferences sync to your account and persist locally." />
      <div className="max-w-3xl space-y-7">
        <section className="border-t border-line pt-4">
          <h2 className="mb-3 text-lg font-semibold">Display and planning</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="space-y-1 text-xs">
              <span>Display currency</span>
              <select
                className={`${control} block w-full`}
                value={settings.currency}
                onChange={e => updatePreferences({ currency: e.target.value })}
              >
                {currencies.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span>Default service level</span>
              <select
                className={`${control} block w-full`}
                value={settings.defaultServiceLevel}
                onChange={e => updatePreferences({ defaultServiceLevel: Number(e.target.value) })}
              >
                {[.9, .95, .98, .99].map(n => <option key={n} value={n}>{Math.round(n * 100)}%</option>)}
              </select>
            </label>
            <label className="space-y-1 text-xs">
              <span>Lead-time shift (days)</span>
              <input
                type="number"
                min="-10"
                max="30"
                className={`${control} block w-full`}
                defaultValue={settings.defaultLeadTimeShift}
                onBlur={e => {
                  const n = Number(e.target.value)
                  if (e.target.value !== '' && Number.isInteger(n) && n >= -10 && n <= 30) {
                    updatePreferences({ defaultLeadTimeShift: n })
                  } else {
                    e.target.value = settings.defaultLeadTimeShift
                  }
                }}
              />
            </label>
            <label className="space-y-1 text-xs">
              <span>Holding cost rate</span>
              <input
                type="number"
                min=".05"
                max=".6"
                step=".01"
                placeholder="Dataset default"
                className={`${control} block w-full`}
                defaultValue={settings.defaultHoldingCostRate ?? ''}
                onBlur={e => {
                  const n = Number(e.target.value)
                  if (!e.target.value) updatePreferences({ defaultHoldingCostRate: null })
                  else if (n >= .05 && n <= .6) updatePreferences({ defaultHoldingCostRate: n })
                  else e.target.value = settings.defaultHoldingCostRate ?? ''
                }}
              />
            </label>
          </div>
          <p className="mt-3 text-xs text-ink-muted">Currency changes the display unit. Values are not converted using exchange rates.</p>
        </section>
        {['overview', 'insights'].map(group => (
          <section key={group} className="border-t border-line pt-4">
            <h2 className="mb-2 text-lg font-semibold">{group === 'overview' ? 'Overview panels' : 'Insights panels'}</h2>
            <PanelControls group={group} />
          </section>
        ))}
        <section className="border-t border-line pt-4">
          <h2 className="mb-3 text-lg font-semibold">Browser storage</h2>
          <div className="flex flex-wrap items-center justify-between gap-3 border-y border-line py-3 text-xs">
            <span className="numbers">{stats ? `${num(stats.entryCount)} entries · ${decimal(stats.megabytes, 2)} MB` : 'Checking storage'}</span>
            <button className={control} onClick={clearCache}>Clear local cache</button>
          </div>
          {error && <p role="alert" className="mt-2 text-xs text-[#991b1b]">{error}</p>}
        </section>
      </div>
    </>
  )
}
