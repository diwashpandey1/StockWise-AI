import { getCached, setCached } from './localCache.js'

const DEFAULT_PROD_API_BASE_URL = 'https://stockwise-ai-g5gv.onrender.com'
const DEFAULT_DEV_API_BASE_URL = 'http://localhost:8000'

export function normalizeApiBaseUrl(rawUrl, isProd = false) {
  const fallback = isProd ? DEFAULT_PROD_API_BASE_URL : DEFAULT_DEV_API_BASE_URL
  const candidate = typeof rawUrl === 'string' && rawUrl.trim() ? rawUrl.trim() : fallback
  return candidate.replace(/\/+$/, '').replace(/\/api$/i, '')
}

export function normalizeApiPath(path = '') {
  const raw = String(path || '').trim()
  if (!raw) return '/'
  const withLeadingSlash = raw.startsWith('/') ? raw : `/${raw}`
  const strippedApi = withLeadingSlash.replace(/^\/api(?=\/|$)/i, '')
  return strippedApi ? (strippedApi.startsWith('/') ? strippedApi : `/${strippedApi}`) : '/'
}

export const API_BASE_URL = normalizeApiBaseUrl(
  import.meta.env?.VITE_API_BASE_URL || import.meta.env?.VITE_API_URL,
  Boolean(import.meta.env?.PROD),
)

export function buildApiUrl(path, params, baseUrl = API_BASE_URL) {
  const normalizedBase = normalizeApiBaseUrl(baseUrl, Boolean(import.meta.env?.PROD))
  const normalizedPath = normalizeApiPath(path)
  return `${normalizedBase}/api${normalizedPath}${queryString(params)}`
}

const cacheablePath = /^\/(analytics\/(dashboard|abc-analysis|stockout-risk|insights)|products(?:\/[^/]+\/forecast)?)$/

let contextProvider = null
let pendingRefreshPromise = null
let unauthorizedInFlight = false

export function setApiContextProvider(provider) {
  contextProvider = provider
  pendingRefreshPromise = null
  unauthorizedInFlight = false
}

function getContext() {
  return contextProvider ? contextProvider() : null
}

function cacheKeyFor(path, params) {
  const url = new URL(path, 'http://stockwise.local')
  if (url.pathname !== '/analytics/insights') return path + queryString(params)
  const values = {
    days: url.searchParams.get('days') || 90,
    store_id: url.searchParams.get('store_id'),
    category: url.searchParams.get('category'),
    ...params,
  }
  const encode = value => encodeURIComponent(String(value ?? '')).replace(/_/g, '%5F')
  return `insights_${encode(values.days)}_${encode(values.store_id)}_${encode(values.category)}`
}

export function queryString(params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value))
  })
  return query.size ? `?${query}` : ''
}

export function formatCooldown(seconds) {
  const total = Math.max(0, Math.ceil(Number(seconds) || 0))
  if (total <= 0) return ''
  if (total < 60) return `${total}s`
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const remSeconds = total % 60
  if (hours > 0) return minutes > 0 ? `${hours}h ${minutes}m` : `${hours}h`
  return remSeconds > 0 ? `${minutes}m ${remSeconds}s` : `${minutes}m`
}

export function describeApiError(err) {
  const status = err?.status
  const rawMessage = err?.message || 'Request failed.'
  if (status === 401) {
    return {
      status,
      code: 'AUTH_REQUIRED',
      message: 'Your session expired or your sign-in token is missing. Sign in and try again.',
      actionTo: '/login',
      actionLabel: 'Sign in',
    }
  }
  if (status === 403) {
    if (/verif/i.test(rawMessage)) {
      return {
        status,
        code: 'EMAIL_NOT_VERIFIED',
        message: 'Email verification is required before uploading or processing datasets.',
        actionTo: '/verify-email',
        actionLabel: 'Verify email',
      }
    }
    return { status, code: 'FORBIDDEN', message: rawMessage }
  }
  if (status === 429) {
    const cooldownText = formatCooldown(err?.retryAfterSeconds)
    return {
      status,
      code: 'RATE_LIMITED',
      retryAfterSeconds: err?.retryAfterSeconds ?? null,
      message: cooldownText
        ? `Compute rate limit reached. Try again in ${cooldownText}.`
        : rawMessage || 'Compute rate limit reached. Please try again later.',
    }
  }
  if (status === 503) {
    const isAuthSetup = /firebase|service account|authentication|admin/i.test(rawMessage)
    return {
      status,
      code: 'SERVICE_UNAVAILABLE',
      message: isAuthSetup
        ? `Backend Firebase Admin / service account is not configured. ${rawMessage}`
        : rawMessage || 'Backend service is temporarily unavailable.',
    }
  }
  return {
    status: status ?? null,
    code: err?.code || 'REQUEST_FAILED',
    message: rawMessage,
  }
}

async function buildApiError(response, fallbackPrefix = 'Request failed') {
  const payload = await response.json().catch(() => ({}))
  const rawMessage =
    typeof payload.detail === 'string'
      ? payload.detail
      : Array.isArray(payload.detail)
        ? payload.detail
            .map(item => {
              if (typeof item === 'string') return item
              const loc = Array.isArray(item?.loc) ? item.loc.slice(1).join('.') : ''
              return loc ? `${loc}: ${item?.msg || 'invalid value'}` : item?.msg || 'invalid value'
            })
            .join('; ')
        : payload.detail?.message || `${fallbackPrefix} (${response.status})`
  const headerRetry = response.headers?.get?.('Retry-After')
  const retryAfterRaw = payload.retry_after_seconds ?? (headerRetry != null && headerRetry !== '' ? Number(headerRetry) : NaN)
  const retryAfterSeconds = Number.isFinite(Number(retryAfterRaw)) && Number(retryAfterRaw) > 0
    ? Math.ceil(Number(retryAfterRaw))
    : null

  const error = new Error(rawMessage)
  error.status = response.status
  error.detail = payload.detail ?? null
  if (retryAfterSeconds !== null) error.retryAfterSeconds = retryAfterSeconds
  error.code =
    response.status === 401
      ? 'AUTH_REQUIRED'
      : response.status === 403
        ? (/verif/i.test(rawMessage) ? 'EMAIL_NOT_VERIFIED' : 'FORBIDDEN')
        : response.status === 429
          ? 'RATE_LIMITED'
          : response.status === 503
            ? 'SERVICE_UNAVAILABLE'
            : 'REQUEST_FAILED'
  return error
}

async function refreshTokenOnce(getFreshToken) {
  if (!pendingRefreshPromise) {
    pendingRefreshPromise = Promise.resolve()
      .then(() => getFreshToken(true))
      .catch(() => null)
      .finally(() => {
        pendingRefreshPromise = null
      })
  }
  return pendingRefreshPromise
}

function triggerAuthExpired(ctx) {
  const handler = ctx?.onSessionExpired || ctx?.onUnauthorized
  if (!handler || unauthorizedInFlight) return
  unauthorizedInFlight = true
  Promise.resolve()
    .then(() => handler())
    .catch(() => {})
    .finally(() => {
      unauthorizedInFlight = false
    })
}

async function buildHeaders(ctx, { hasJsonBody, datasetIdOverride, tokenOverride } = {}) {
  const headers = {}
  const datasetId = datasetIdOverride || ctx?.activeDatasetId || 'demo'
  headers['X-Dataset-Id'] = datasetId
  if (hasJsonBody) headers['Content-Type'] = 'application/json'
  if (tokenOverride) {
    headers.Authorization = `Bearer ${tokenOverride}`
  } else if (ctx?.getFreshToken) {
    const token = await ctx.getFreshToken(false).catch(() => null)
    if (token) headers.Authorization = `Bearer ${token}`
  }
  return headers
}

async function fetchWithRetry(url, initBuilder, ctx) {
  if (ctx?.waitForAuth) {
    await ctx.waitForAuth().catch(() => {})
  }
  const initialInit = await initBuilder(null)
  const hadAuthHeader = Boolean(initialInit.headers?.Authorization)
  let response = await fetch(url, initialInit)
  if (response.status === 401 && hadAuthHeader && ctx?.getFreshToken) {
    const refreshed = await refreshTokenOnce(ctx.getFreshToken)
    if (refreshed) {
      response = await fetch(url, await initBuilder(refreshed))
    }
    if (response.status === 401) {
      triggerAuthExpired(ctx)
    }
  } else if (response.status === 401) {
    triggerAuthExpired(ctx)
  }
  return response
}

export async function api(
  path,
  { method, params, body, formData, signal, cacheContext, forceRefresh = false, datasetId } = {},
) {
  const ctx = getContext()
  const resolvedMethod = method || (body !== undefined || formData !== undefined ? 'POST' : 'GET')
  const normalizedPath = normalizeApiPath(path)
  const pathname = normalizedPath.split('?')[0]
  const resolvedDatasetId = datasetId || cacheContext?.datasetId || ctx?.activeDatasetId || 'demo'
  const effectiveCacheContext =
    cacheContext !== undefined
      ? cacheContext
      : ctx?.uid
        ? {
            uid: ctx.uid,
            datasetId: resolvedDatasetId,
            datasetVersion: ctx.datasetVersion || 'demo',
          }
        : null

  const cacheParts =
    resolvedMethod === 'GET' && cacheablePath.test(pathname) && effectiveCacheContext
      ? { ...effectiveCacheContext, cacheKey: cacheKeyFor(normalizedPath, params) }
      : null

  if (cacheParts && !forceRefresh) {
    const cached = await getCached(cacheParts).catch(() => undefined)
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
    if (cached !== undefined) return cached
  }

  const url = buildApiUrl(normalizedPath, params)
  const response = await fetchWithRetry(
    url,
    async (forcedToken) => {
      const headers = await buildHeaders(ctx, {
        hasJsonBody: body !== undefined && !formData,
        datasetIdOverride: resolvedDatasetId,
        tokenOverride: forcedToken,
      })
      return {
        method: resolvedMethod,
        headers,
        body: formData || (body === undefined ? undefined : JSON.stringify(body)),
        signal,
      }
    },
    ctx,
  )

  if (!response.ok) {
    throw await buildApiError(response, 'Request failed')
  }

  const data = await response.json()
  if (cacheParts) await setCached(cacheParts, data).catch(() => {})
  return data
}

export async function downloadPo(params) {
  const ctx = getContext()
  const url = buildApiUrl('/inventory/export-po', params)
  const response = await fetchWithRetry(
    url,
    async (forcedToken) => {
      const headers = await buildHeaders(ctx, { tokenOverride: forcedToken })
      return { method: 'GET', headers }
    },
    ctx,
  )
  if (!response.ok) {
    throw await buildApiError(response, 'Export failed')
  }
  const blobUrl = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = blobUrl
  link.download = 'stockwise_purchase_order.csv'
  link.click()
  URL.revokeObjectURL(blobUrl)
}
