import { useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { api, queryString } from './api'

export function useApi(path, params, cacheContext) {
  const { user, authLoading, activeDatasetId, datasetVersion } = useAuth()
  const effectiveUid = user?.uid || 'guest'
  const effectiveDatasetId = activeDatasetId || 'demo'
  const resolvedContext =
    cacheContext !== undefined
      ? cacheContext
      : {
          uid: effectiveUid,
          datasetId: effectiveDatasetId,
          datasetVersion: effectiveDatasetId === 'demo' ? 'demo' : datasetVersion || effectiveDatasetId,
        }

  const key = path ? path + queryString(params) : ''
  const contextKey = resolvedContext ? JSON.stringify(resolvedContext) : ''
  const [result, setResult] = useState(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (!key || authLoading) return undefined
    const controller = new AbortController()
    const parsedContext = contextKey ? JSON.parse(contextKey) : null
    api(key, {
      signal: controller.signal,
      cacheContext: parsedContext,
      datasetId: parsedContext?.datasetId || effectiveDatasetId,
      forceRefresh: version > 0,
    }).then(
      data => setResult({ key, version, contextKey, data }),
      error => {
        if (error.name !== 'AbortError') setResult({ key, version, contextKey, error: error.message })
      },
    )
    return () => controller.abort()
  }, [key, version, contextKey, authLoading, effectiveDatasetId])

  const current =
    result?.key === key && result?.version === version && result?.contextKey === contextKey ? result : null
  return {
    data: current?.data,
    error: current?.error,
    loading: Boolean(key && (authLoading || !current)),
    retry: () => setVersion(v => v + 1),
  }
}
