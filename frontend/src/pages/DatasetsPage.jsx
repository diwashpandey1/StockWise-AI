import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { control, PageTitle, primary } from '../components/Ledger'
import SyntheticCsvDialog from '../components/SyntheticCsvDialog'
import { useAuth } from '../context/AuthContext'
import { api, describeApiError } from '../services/api'
import { fields, inspectCsv } from '../services/csvInspect'
import { num } from '../utils/formatters'

const STAGES = [
  ['queued', 'Queued'],
  ['preprocessing', 'Feature engineering'],
  ['training', 'Model training'],
  ['forecasting', '60-day forecasting'],
  ['inventory', 'Inventory policy'],
  ['completed', 'Ready'],
]

export default function DatasetsPage() {
  const { authLoading, isAuthenticated, isVerified, activeDatasetId, datasets, selectDataset, registerDataset, removeDataset } = useAuth()
  const canUpload = !authLoading && isAuthenticated && isVerified
  const [inspection, setInspection] = useState(null)
  const [mapping, setMapping] = useState({})
  const [defaults, setDefaults] = useState({})
  const [singleStore, setSingleStore] = useState(false)
  const [filename, setFilename] = useState('')
  const [label, setLabel] = useState('')
  const [computeMode, setComputeMode] = useState('auto')
  const [horizon, setHorizon] = useState(60)
  const [errorInfo, setErrorInfo] = useState(null)
  const [dragging, setDragging] = useState(false)
  const [inspecting, setInspecting] = useState(false)
  const [processing, setProcessing] = useState(false)
  const [jobStatus, setJobStatus] = useState(null)
  const [deletingId, setDeletingId] = useState('')
  const [showSynthetic, setShowSynthetic] = useState(false)
  const pollRef = useRef(null)

  useEffect(() => () => clearInterval(pollRef.current), [])

  async function selectFile(file) {
    if (!file || authLoading) return
    clearInterval(pollRef.current)
    setErrorInfo(null)
    setInspection(null)
    setJobStatus(null)
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setErrorInfo({ message: 'Choose a .csv file.' })
      return
    }
    if (file.size > 25 * 1024 * 1024) {
      setErrorInfo({ message: 'CSV must be 25 MB or smaller.' })
      return
    }
    setInspecting(true)
    try {
      if (canUpload) {
        const formData = new FormData()
        formData.append('file', file)
        const result = await api('/datasets/inspect-csv', { method: 'POST', formData, cacheContext: null })
        setInspection(result)
        setMapping(result.suggested_mapping || {})
      } else {
        const local = inspectCsv(await file.text())
        const sampleRows = local.samples.map(row => Object.fromEntries(local.headers.map((h, i) => [h, row[i]])))
        const missingCounts = Object.fromEntries(local.headers.map((h, i) => [h, local.missing[i]]))
        setInspection({
          dataset_id: null,
          headers: local.headers,
          row_count: local.rowCount,
          sample_rows: sampleRows,
          missing_counts: missingCounts,
          suggested_mapping: local.mapping,
          inferred_date_format: local.dateFormat,
          fingerprint: { entity_count: null, date_count: null },
          recommended_mode: 'standard',
          routing_reasons: ['Sign in and verify your email to run server-side profiling and model training.'],
        })
        setMapping(local.mapping || {})
      }
      setFilename(file.name)
      setLabel(file.name.replace(/\.csv$/i, ''))
      setDefaults(Object.fromEntries(fields.filter(f => f.fallback).map(f => [f.key, f.fallback])))
      setSingleStore(false)
      setComputeMode('auto')
    } catch (err) {
      setErrorInfo(describeApiError(err))
    } finally {
      setInspecting(false)
    }
  }

  const missingRequired = fields.filter(
    f => f.required && !mapping[f.key] && !(f.key === 'store_id' && singleStore),
  )

  async function startProcessing() {
    if (authLoading || !canUpload || !inspection?.dataset_id || missingRequired.length) return
    setErrorInfo(null)
    setProcessing(true)
    const columnMapping = Object.fromEntries(
      fields
        .filter(f => {
          const val = mapping[f.key]
          return typeof val === 'string' && val.trim() !== '' && !(f.key === 'store_id' && singleStore)
        })
        .map(f => [f.key, mapping[f.key]]),
    )
    const fallbackDefaults = {}
    for (const f of fields) {
      if (columnMapping[f.key]) continue
      const raw = defaults[f.key]
      if (raw === undefined || raw === null) continue
      const text = String(raw).trim()
      if (!text) continue
      // Never send human-readable placeholder descriptions (e.g. "70% of price (estimated)", "Same as price") as numbers.
      if (f.computedFallback && text === f.fallback) continue
      if (f.numeric) {
        const parsed = Number(text)
        fallbackDefaults[f.key] = Number.isFinite(parsed) ? parsed : text
      } else {
        fallbackDefaults[f.key] = text
      }
    }
    if (singleStore) fallbackDefaults.store_id = 'STORE_1'

    const resolvedMode = computeMode === 'auto' ? inspection.recommended_mode || 'standard' : computeMode
    const parsedHorizon = Number(horizon)
    const resolvedHorizon = Number.isFinite(parsedHorizon) && parsedHorizon >= 7 && parsedHorizon <= 180
      ? Math.round(parsedHorizon)
      : 60

    try {
      const queued = await api(`/datasets/${encodeURIComponent(inspection.dataset_id)}/process`, {
        method: 'POST',
        body: {
          mapping: columnMapping,
          defaults: fallbackDefaults,
          mode: resolvedMode,
          horizon: resolvedHorizon,
        },
        cacheContext: null,
      })
      setJobStatus(queued)
      const estimatedFields = queued.estimated_fields || []

      clearInterval(pollRef.current)
      pollRef.current = setInterval(async () => {
        try {
          const status = await api(`/datasets/${encodeURIComponent(inspection.dataset_id)}/status`, {
            cacheContext: null,
          })
          setJobStatus(status)
          if (status.status === 'ready') {
            clearInterval(pollRef.current)
            setProcessing(false)
            await registerDataset(inspection.dataset_id, {
              id: inspection.dataset_id,
              label: label.trim() || filename,
              source: 'upload',
              filename,
              rowCount: inspection.row_count,
              skuCount: inspection.fingerprint?.entity_count ?? null,
              columnMapping,
              computeMode,
              resolvedMode,
              routingReasons: inspection.routing_reasons || [],
              estimatedFields,
              status: 'ready',
              datasetVersion: status.updated_at || String(Date.now()),
            })
            await selectDataset(inspection.dataset_id)
          } else if (status.status === 'failed') {
            clearInterval(pollRef.current)
            setProcessing(false)
            setErrorInfo({ message: status.error || 'Dataset processing failed.' })
          }
        } catch (err) {
          clearInterval(pollRef.current)
          setProcessing(false)
          setErrorInfo(describeApiError(err))
        }
      }, 2000)
    } catch (err) {
      setProcessing(false)
      setErrorInfo(describeApiError(err))
    }
  }

  async function handleDelete(datasetId) {
    if (authLoading || datasetId === 'demo') return
    setDeletingId(datasetId)
    setErrorInfo(null)
    try {
      if (inspection?.dataset_id === datasetId) {
        clearInterval(pollRef.current)
        setProcessing(false)
        setJobStatus(null)
        setInspection(null)
      }
      await removeDataset(datasetId)
    } catch (err) {
      setErrorInfo(describeApiError(err))
    } finally {
      setDeletingId('')
    }
  }

  const stageIndex = jobStatus ? Math.max(0, STAGES.findIndex(([key]) => key === jobStatus.stage)) : -1
  const progressPct = jobStatus?.status === 'ready' ? 100 : stageIndex >= 0 ? Math.round(((stageIndex + 1) / STAGES.length) * 100) : 0

  return (
    <>
      <PageTitle title="Datasets" sub="Upload a daily sales CSV, map columns, and run forecasting." />
      <div className="mb-4">
        <button type="button" className={control} onClick={() => setShowSynthetic(true)}>Generate Synthetic CSV</button>
      </div>
      {showSynthetic && <SyntheticCsvDialog onClose={() => setShowSynthetic(false)} onInspect={selectFile} />}

      {!authLoading && !canUpload && (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 border border-line-strong bg-surface px-4 py-3 text-xs">
          <span>
            {isAuthenticated
              ? 'Verify your email to upload and train your dataset.'
              : 'Sign in & verify email to upload and train your dataset. You can preview and map a CSV locally below.'}
          </span>
          <Link to={isAuthenticated ? '/verify-email' : '/login'} className="font-medium text-accent underline">
            {isAuthenticated ? 'Verify email' : 'Sign in'}
          </Link>
        </div>
      )}

      <section className="mb-8">
        <h2 className="mb-3 text-lg font-semibold">Saved datasets</h2>
        <div className="overflow-x-auto border-y border-line">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr>
                {['Label', 'Status', 'Mode', 'Rows / SKUs', 'Notes', 'Actions'].map(h => (
                  <th key={h} className="border-b border-line py-2 pr-4 font-medium text-ink-muted">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {datasets.map(d => {
                const isActive = d.id === activeDatasetId
                const isDemo = d.id === 'demo'
                const estimated = Array.isArray(d.estimatedFields) && d.estimatedFields.length > 0
                return (
                  <tr key={d.id} className={`border-b border-line last:border-0 ${isActive ? 'bg-hover' : ''}`}>
                    <td className="py-2.5 pr-4 font-medium">
                      {d.label || d.id}
                      {isActive && <span className="ml-2 text-[10px] uppercase tracking-wider text-accent">Active</span>}
                    </td>
                    <td className="numbers py-2.5 pr-4 text-ink-secondary">{d.status || 'ready'}</td>
                    <td className="numbers py-2.5 pr-4 text-ink-secondary">{d.resolvedMode || d.computeMode || '—'}</td>
                    <td className="numbers py-2.5 pr-4 text-ink-secondary">
                      {d.rowCount != null ? `${num(d.rowCount)} rows` : '—'}
                      {d.skuCount != null ? ` · ${num(d.skuCount)} SKUs` : ''}
                    </td>
                    <td className="py-2.5 pr-4 text-ink-muted">
                      {estimated ? `estimated: ${d.estimatedFields.join(', ')}` : isDemo ? 'Shared benchmark' : '—'}
                    </td>
                    <td className="py-2.5 pr-4">
                      <div className="flex items-center gap-3">
                        <button
                          className="text-accent hover:underline disabled:no-underline"
                          disabled={isActive || d.status !== 'ready'}
                          onClick={() => selectDataset(d.id)}
                        >
                          {isActive ? 'Selected' : 'Switch'}
                        </button>
                        <button
                          className="text-ink-secondary hover:text-[#991b1b] disabled:text-ink-muted"
                          disabled={!canUpload || isDemo || deletingId === d.id}
                          onClick={() => handleDelete(d.id)}
                        >
                          {deletingId === d.id ? 'Deleting...' : 'Delete'}
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mb-6">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">1. Upload CSV</h2>
          <a className="text-xs text-accent underline" href="/stockwise-template.csv" download>Download sample template</a>
        </div>
        <div
          className={`border border-dashed px-4 py-6 ${dragging ? 'border-accent bg-hover' : 'border-line-strong bg-surface'}`}
          onDragOver={e => { e.preventDefault(); setDragging(true) }}
          onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false) }}
          onDrop={e => { e.preventDefault(); setDragging(false); selectFile(e.dataTransfer.files[0]) }}
        >
          <p className="mb-3 text-xs text-ink-secondary">Drop a CSV here or choose a file. Maximum 25 MB and 250,000 rows.</p>
          <label className={`${primary} inline-block ${authLoading ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'}`}>
            Choose CSV
            <input
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              disabled={authLoading}
              onChange={e => { selectFile(e.target.files[0]); e.target.value = '' }}
            />
          </label>
          {authLoading && <span className="ml-3 text-xs text-ink-muted">Checking authentication...</span>}
          {!authLoading && inspecting && <span className="ml-3 text-xs text-ink-muted">Inspecting CSV on server...</span>}
          {inspection && (
            <span className="numbers ml-3 text-xs text-ink-secondary">
              {filename} · {num(inspection.row_count)} rows · {num(inspection.fingerprint?.entity_count)} SKUs · {num(inspection.fingerprint?.date_count)} days
            </span>
          )}
        </div>
        {errorInfo && (
          <p role="alert" className="mt-3 border-l-2 border-[#b91c1c] pl-3 text-xs text-[#991b1b]">
            {errorInfo.message}
            {errorInfo.actionTo && (
              <Link to={errorInfo.actionTo} className="ml-2 font-medium text-accent underline">
                {errorInfo.actionLabel}
              </Link>
            )}
          </p>
        )}
      </section>

      {inspection && (
        <>
          <section className="mb-6">
            <h2 className="mb-3 text-lg font-semibold">2. Column mapping &amp; compute mode</h2>
            <div className="mb-4 grid gap-4 border border-line bg-surface p-4 sm:grid-cols-3">
              <label className="space-y-1 text-xs">
                <span>Dataset label</span>
                <input className={`${control} block w-full`} value={label} onChange={e => setLabel(e.target.value)} />
              </label>
              <label className="space-y-1 text-xs">
                <span>Compute mode (recommended: {inspection.recommended_mode})</span>
                <select className={`${control} block w-full`} value={computeMode} onChange={e => setComputeMode(e.target.value)}>
                  <option value="auto">Auto ({inspection.recommended_mode})</option>
                  <option value="fast">Fast (Ridge only)</option>
                  <option value="standard">Standard (Ridge + Hist GBM)</option>
                  <option value="full">Full (Ridge + Hist GBM + XGBoost)</option>
                </select>
              </label>
              <label className="space-y-1 text-xs">
                <span>Forecast horizon (days)</span>
                <input
                  type="number"
                  min={7}
                  max={180}
                  className={`${control} block w-full`}
                  value={horizon}
                  onChange={e => setHorizon(e.target.value)}
                />
              </label>
            </div>

            {inspection.routing_reasons?.length > 0 && (
              <p className="mb-3 text-xs text-ink-secondary">{inspection.routing_reasons.join(' ')}</p>
            )}

            <label className="mb-3 flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                className="accent-action"
                checked={singleStore}
                onChange={e => setSingleStore(e.target.checked)}
              />
              Single store (assign STORE_1)
            </label>

            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr>
                    {['Canonical field', 'CSV column', 'Default if unmapped'].map(h => (
                      <th key={h} className="border-b border-line py-2 pr-4 font-medium text-ink-muted">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {fields.map(field => {
                    const constantStore = field.key === 'store_id' && singleStore
                    return (
                      <tr key={field.key} className="border-b border-line">
                        <td className="py-2 pr-4">
                          <span className="numbers">{field.key}</span>
                          <span className="ml-2 text-ink-muted">{field.required ? 'Required' : 'Optional'}</span>
                        </td>
                        <td className="py-2 pr-4">
                          <select
                            aria-label={`${field.key} CSV column`}
                            className={control}
                            disabled={constantStore || processing}
                            value={constantStore ? '' : mapping[field.key] || ''}
                            onChange={e => setMapping(old => ({ ...old, [field.key]: e.target.value }))}
                          >
                            <option value="">Unmapped</option>
                            {inspection.headers.map(h => <option key={h} value={h}>{h}</option>)}
                          </select>
                        </td>
                        <td className="py-2 pr-4">
                          {constantStore ? (
                            'STORE_1'
                          ) : !mapping[field.key] && field.fallback ? (
                            <input
                              aria-label={`${field.key} default`}
                              className={control}
                              disabled={processing}
                              value={defaults[field.key] ?? ''}
                              onChange={e => setDefaults(old => ({ ...old, [field.key]: e.target.value }))}
                            />
                          ) : (
                            <span className="text-ink-muted">—</span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            {missingRequired.length > 0 && (
              <p className="mt-3 text-xs text-ink-secondary">Map all required fields before processing.</p>
            )}
            <button
              className={`${primary} mt-4`}
              disabled={!canUpload || !inspection.dataset_id || missingRequired.length > 0 || processing}
              onClick={startProcessing}
            >
              {!canUpload
                ? 'Sign in & verify email to upload and train'
                : processing
                  ? 'Processing dataset...'
                  : 'Process & train models'}
            </button>

            {jobStatus && (
              <div className="mt-4 border border-line bg-surface p-4 text-xs">
                <div className="mb-2 flex items-center justify-between">
                  <span className="font-medium">Pipeline status: {jobStatus.status}</span>
                  <span className="numbers text-ink-secondary">{progressPct}%</span>
                </div>
                <div className="mb-3 h-1.5 w-full bg-line">
                  <div className="h-full bg-accent transition-all" style={{ width: `${progressPct}%` }} />
                </div>
                <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
                  {STAGES.map(([key, text], idx) => {
                    const done = jobStatus.status === 'ready' || stageIndex > idx
                    const active = jobStatus.status === 'processing' && stageIndex === idx
                    return (
                      <div key={key} className={`border-l-2 pl-2 ${done ? 'border-accent text-ink' : active ? 'border-ink font-medium text-ink' : 'border-line text-ink-muted'}`}>
                        {text}
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </section>

          <section>
            <h2 className="mb-2 text-lg font-semibold">CSV preview</h2>
            <p className="mb-3 text-xs text-ink-secondary">Detected date format · {inspection.inferred_date_format || 'mixed'}</p>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr>
                    {inspection.headers.map(h => (
                      <th key={h} className="border-b border-line py-2 pr-4">
                        {h}
                        <span className="block font-normal text-ink-muted">{inspection.missing_counts?.[h] ?? 0} missing</span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(inspection.sample_rows || []).map((row, i) => (
                    <tr key={i} className="border-b border-line">
                      {inspection.headers.map(h => (
                        <td key={h} className="max-w-64 truncate py-2 pr-4">{row[h] ?? '—'}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  )
}
