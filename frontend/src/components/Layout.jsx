import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { BarChart3, ChartNoAxesCombined, ClipboardList, Database, Layers3, LogIn, LogOut, Menu, Package, Settings, SlidersHorizontal, TriangleAlert, TrendingUp } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useApi } from '../services/useApi'
import { control } from './Ledger'
import { downloadPo } from '../services/api'
import { decimal, modelLabel, num } from '../utils/formatters'
import { useWorkspaceSettings } from '../services/workspaceSettings'

const links = [
  ['/', 'Overview', BarChart3], ['/inventory', 'Inventory', Package],
  ['/forecast', 'Forecasts', TrendingUp], ['/abc', 'ABC Pareto', Layers3],
  ['/risk', 'Risk & Excess', TriangleAlert], ['/scenario', 'What-If', SlidersHorizontal],
  ['/datasets', 'Datasets', Database],
  ['/settings', 'Settings', Settings],
  ['/insights', 'Insights', ChartNoAxesCombined],
]

export default function Layout() {
  const {
    user,
    isAuthenticated,
    isVerified,
    sessionExpired,
    dismissSessionExpired,
    activeDatasetId,
    datasets,
    selectDataset,
    logout,
  } = useAuth()
  const { currency } = useWorkspaceSettings()
  const { data: health, error } = useApi('/health', undefined, null)
  const { data: dashboard } = useApi('/analytics/dashboard')
  const [open, setOpen] = useState(false)
  const [exportError, setExportError] = useState('')
  const { pathname } = useLocation()
  const current = links.find(([path]) => path === '/' ? pathname === '/' : pathname.startsWith(path))?.[1] || 'Overview'
  const connected = health?.data_loaded
  const readyDatasets = datasets.filter(d => d.status === 'ready' || d.id === 'demo')

  async function exportOrder() {
    try { await downloadPo(); setExportError('') } catch (err) { setExportError(err.message) }
  }

  return (
    <div className="min-h-screen bg-canvas">
      <aside className="bg-rail border-line lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-[212px] lg:flex-col lg:border-r">
        <div className="flex h-16 items-center justify-between px-5 lg:h-20">
          <div>
            <div className="text-xl font-semibold tracking-[-0.055em]">StockWise</div>
            <div className="numbers text-[10px] text-ink-muted">inventory / ops</div>
          </div>
          <button className="lg:hidden" aria-label="Toggle navigation" aria-expanded={open} onClick={() => setOpen(!open)}>
            <Menu size={20} />
          </button>
        </div>
        <nav className={`${open ? 'block' : 'hidden'} border-t border-line pb-4 lg:block lg:border-t-0`}>
          <div className="mb-2 px-5 text-[10px] font-medium uppercase tracking-[0.15em] text-ink-muted">Workspace</div>
          {links.map(([path, label, Icon]) => (
            <NavLink
              key={path}
              to={path}
              end={path === '/'}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                `flex h-10 items-center gap-3 border-l-2 px-[18px] text-[13px] ${isActive ? 'border-ink font-semibold text-ink' : 'border-transparent text-ink-secondary hover:bg-hover'}`
              }
            >
              <Icon size={15} strokeWidth={1.6} />
              <span>{label}</span>
              {path === '/risk' && (
                <span className="numbers ml-auto text-[11px] text-ink-muted">{num(dashboard?.kpis.at_risk_skus)}</span>
              )}
            </NavLink>
          ))}
          <div className="mt-3 border-t border-line px-5 pt-3 lg:hidden">
            {isAuthenticated ? (
              <>
                <div className="numbers truncate text-[11px] text-ink-secondary">{user?.email}</div>
                {!isVerified && (
                  <Link to="/verify-email" onClick={() => setOpen(false)} className="mt-1 inline-block text-xs text-accent underline">
                    Verify email
                  </Link>
                )}
                <button onClick={() => logout()} className="mt-2 flex items-center gap-1.5 text-xs text-ink-secondary hover:text-ink">
                  <LogOut size={13} /> Sign out
                </button>
              </>
            ) : (
              <Link to="/login" onClick={() => setOpen(false)} className="flex items-center gap-1.5 text-xs text-accent hover:underline">
                <LogIn size={13} /> Sign in
              </Link>
            )}
          </div>
        </nav>
        <div className="hidden space-y-2.5 border-t border-line px-5 py-4 lg:mt-auto lg:block">
          <div className="flex items-center gap-2 text-xs text-ink-secondary">
            <span className={`h-1.5 w-1.5 rounded-full ${connected ? 'bg-[#2f6f4e]' : 'bg-[#6b7280]'}`} />
            {connected ? <>Connected · <span className="numbers">{num(dashboard?.kpis.total_skus ?? health.sku_count)} SKUs</span></> : error ? 'Offline' : 'Connecting'}
          </div>
          <div className="numbers text-[10px] text-ink-muted">
            {modelLabel(dashboard?.model_summary.model_name)} · R² {decimal(dashboard?.model_summary.r2, 3)}
          </div>
          <div className="border-t border-line pt-2.5">
            {isAuthenticated ? (
              <>
                <div className="numbers truncate text-[11px] text-ink-secondary" title={user?.email || ''}>{user?.email}</div>
                {!isVerified && (
                  <Link to="/verify-email" className="mt-1 inline-block text-[11px] text-accent underline">
                    Verify email
                  </Link>
                )}
                <button onClick={() => logout()} className="mt-1.5 flex items-center gap-1.5 text-xs text-ink-secondary hover:text-ink">
                  <LogOut size={13} strokeWidth={1.6} /> Sign out
                </button>
              </>
            ) : (
              <Link to="/login" className="flex items-center gap-1.5 text-xs font-medium text-accent hover:underline">
                <LogIn size={13} strokeWidth={1.6} /> Sign in
              </Link>
            )}
          </div>
        </div>
      </aside>
      <div className="lg:ml-[212px]">
        <header className="sticky top-0 z-10 flex h-12 items-center justify-between gap-3 border-b border-line bg-canvas px-4 md:px-7">
          <div className="flex items-center gap-2 text-[13px] font-medium">
            <span className="text-ink-muted">Operations</span>
            <span className="text-line-strong">/</span>
            <span>{current}</span>
          </div>
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-1.5 text-xs text-ink-secondary">
              <span className="hidden sm:inline">Dataset</span>
              <select
                aria-label="Active dataset"
                className={`${control} max-w-[180px]`}
                value={activeDatasetId}
                onChange={e => selectDataset(e.target.value)}
              >
                {readyDatasets.map(d => (
                  <option key={d.id} value={d.id}>{d.label || d.id}</option>
                ))}
              </select>
            </label>
            <button
              onClick={exportOrder}
              className="flex items-center gap-2 rounded border border-line-strong bg-surface px-2.5 py-1.5 text-xs font-medium hover:bg-hover"
            >
              <ClipboardList size={14} strokeWidth={1.6} /> Export PO (.csv)
            </button>
          </div>
        </header>
        {sessionExpired && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 border-b border-[#b91c1c] bg-surface px-4 py-2 text-xs text-[#991b1b] md:px-7">
            <span>Session expired — sign in again to save or train.</span>
            <div className="flex items-center gap-3">
              <Link to="/login" className="font-medium text-ink underline">Sign in</Link>
              <button type="button" onClick={dismissSessionExpired} className="text-ink-secondary underline">Dismiss</button>
            </div>
          </div>
        )}
        {exportError && <div role="alert" className="border-b border-line px-6 py-2 text-xs text-[#991b1b]">{exportError}</div>}
        <main className="mx-auto max-w-[1800px] px-4 py-6 md:px-7">
          <Outlet key={`${currency}-${activeDatasetId}`} />
        </main>
      </div>
    </div>
  )
}
