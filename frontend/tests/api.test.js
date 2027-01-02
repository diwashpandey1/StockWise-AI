import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import test from 'node:test'
import {
  api,
  buildApiUrl,
  describeApiError,
  downloadPo,
  formatCooldown,
  normalizeApiBaseUrl,
  normalizeApiPath,
  setApiContextProvider,
} from '../src/services/api.js'
import { clearAllCache, getCached, invalidateDatasetCache, setCached } from '../src/services/localCache.js'

const originalFetch = globalThis.fetch
const originalUrl = globalThis.URL
const originalDocument = globalThis.document

test.afterEach(async () => {
  globalThis.fetch = originalFetch
  globalThis.URL = originalUrl
  globalThis.document = originalDocument
  setApiContextProvider(null)
  await clearAllCache()
})

test('401 triggers one forced token refresh and retries once with X-Dataset-Id', async () => {
  const refreshCalls = []
  const unauthorizedCalls = []
  const seenRequests = []

  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'ds-alpha',
    datasetVersion: 'v1',
    getFreshToken: async (force) => {
      refreshCalls.push(force)
      return force ? 'fresh-token' : 'stale-token'
    },
    onUnauthorized: () => unauthorizedCalls.push(true),
  }))

  globalThis.fetch = async (url, init) => {
    seenRequests.push({ url, headers: init.headers })
    if (seenRequests.length === 1) {
      return new Response(JSON.stringify({ detail: 'Expired token' }), { status: 401 })
    }
    return new Response(JSON.stringify({ ok: true }), { status: 200 })
  }

  const data = await api('/analytics/dashboard')
  assert.deepEqual(data, { ok: true })
  assert.equal(seenRequests.length, 2)
  assert.deepEqual(refreshCalls, [false, true])
  assert.equal(unauthorizedCalls.length, 0)
  assert.equal(seenRequests[0].headers.Authorization, 'Bearer stale-token')
  assert.equal(seenRequests[1].headers.Authorization, 'Bearer fresh-token')
  assert.equal(seenRequests[1].headers['X-Dataset-Id'], 'ds-alpha')

  const cached = await getCached({ uid: 'u1', datasetId: 'ds-alpha', datasetVersion: 'v1', cacheKey: '/analytics/dashboard' })
  assert.deepEqual(cached, { ok: true })
})

test('persistent 401 triggers one refresh, one retry, calls onUnauthorized once, and never caches error', async () => {
  let forceRefreshCount = 0
  let unauthorizedCount = 0
  let fetchCount = 0

  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'demo',
    datasetVersion: 'demo',
    getFreshToken: async (force) => {
      if (force) forceRefreshCount += 1
      return force ? 'bad-refreshed' : 'bad-initial'
    },
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
  }))

  globalThis.fetch = async () => {
    fetchCount += 1
    return new Response(JSON.stringify({ detail: 'Invalid token' }), { status: 401 })
  }

  await assert.rejects(() => api('/analytics/dashboard'), err => err.status === 401)
  assert.equal(forceRefreshCount, 1)
  assert.equal(fetchCount, 2)
  assert.equal(unauthorizedCount, 1)
  const cached = await getCached({ uid: 'u1', datasetId: 'demo', datasetVersion: 'demo', cacheKey: '/analytics/dashboard' })
  assert.equal(cached, undefined)
})

test('concurrent 401 responses coalesce refresh and onUnauthorized calls', async () => {
  let forceRefreshCount = 0
  let unauthorizedCount = 0

  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'demo',
    datasetVersion: 'demo',
    getFreshToken: async (force) => {
      if (force) {
        forceRefreshCount += 1
        await new Promise(resolve => setTimeout(resolve, 15))
        return 'still-bad'
      }
      return 'initial'
    },
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
  }))

  globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Unauthorized' }), { status: 401 })

  const results = await Promise.allSettled([
    api('/analytics/dashboard'),
    api('/analytics/abc-analysis'),
    api('/products'),
  ])
  assert.ok(results.every(r => r.status === 'rejected' && r.reason.status === 401))
  assert.equal(forceRefreshCount, 1)
  assert.equal(unauthorizedCount, 1)
})

test('403, 404, and 500 responses are never cached in IndexedDB', async () => {
  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'demo',
    datasetVersion: 'demo',
    getFreshToken: async () => 'valid',
  }))

  for (const [status, path] of [[403, '/analytics/dashboard'], [404, '/products'], [500, '/analytics/stockout-risk']]) {
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: `err-${status}` }), { status })
    await assert.rejects(() => api(path), err => err.status === status)
    const cached = await getCached({ uid: 'u1', datasetId: 'demo', datasetVersion: 'demo', cacheKey: path })
    assert.equal(cached, undefined, `Status ${status} must not be cached`)
  }
})

test('downloadPo sends Authorization and X-Dataset-Id and retries once on 401', async () => {
  const seenHeaders = []
  let clicked = false

  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'ds-po-1',
    datasetVersion: 'v2',
    getFreshToken: async (force) => (force ? 'po-fresh' : 'po-stale'),
  }))

  globalThis.URL = Object.assign(function (...args) { return new originalUrl(...args) }, originalUrl, {
    createObjectURL: () => 'blob:mock',
    revokeObjectURL: () => {},
  })
  globalThis.document = {
    createElement: () => ({ click: () => { clicked = true } }),
  }

  globalThis.fetch = async (_url, init) => {
    seenHeaders.push(init.headers)
    if (seenHeaders.length === 1) return new Response('unauthorized', { status: 401 })
    return new Response('sku_key\nS1_P1\n', { status: 200, headers: { 'Content-Type': 'text/csv' } })
  }

  await downloadPo({ include_low_stock: true })
  assert.equal(clicked, true)
  assert.equal(seenHeaders.length, 2)
  assert.equal(seenHeaders[0].Authorization, 'Bearer po-stale')
  assert.equal(seenHeaders[1].Authorization, 'Bearer po-fresh')
  assert.equal(seenHeaders[1]['X-Dataset-Id'], 'ds-po-1')
})

test('deleting a dataset invalidates all cached versions without affecting demo or other users', async () => {
  await setCached({ uid: 'u1', datasetId: 'ds-del', datasetVersion: 'v1', cacheKey: '/analytics/dashboard' }, { a: 1 })
  await setCached({ uid: 'u1', datasetId: 'ds-del', datasetVersion: 'v2', cacheKey: '/products' }, { b: 2 })
  await setCached({ uid: 'u1', datasetId: 'demo', datasetVersion: 'demo', cacheKey: '/analytics/dashboard' }, { d: 3 })
  await setCached({ uid: 'u2', datasetId: 'ds-del', datasetVersion: 'v1', cacheKey: '/analytics/dashboard' }, { u: 4 })

  await invalidateDatasetCache('u1', 'ds-del')

  assert.equal(await getCached({ uid: 'u1', datasetId: 'ds-del', datasetVersion: 'v1', cacheKey: '/analytics/dashboard' }), undefined)
  assert.equal(await getCached({ uid: 'u1', datasetId: 'ds-del', datasetVersion: 'v2', cacheKey: '/products' }), undefined)
  assert.deepEqual(await getCached({ uid: 'u1', datasetId: 'demo', datasetVersion: 'demo', cacheKey: '/analytics/dashboard' }), { d: 3 })
  assert.deepEqual(await getCached({ uid: 'u2', datasetId: 'ds-del', datasetVersion: 'v1', cacheKey: '/analytics/dashboard' }), { u: 4 })
})

test('guest demo request omits Authorization and persistent 401 invokes onSessionExpired without refresh loop', async () => {
  let seenAuth
  let sessionExpiredCalls = 0
  let refreshCalls = 0

  setApiContextProvider(() => ({
    uid: 'guest',
    activeDatasetId: 'demo',
    datasetVersion: 'demo',
    getFreshToken: async (force) => {
      if (force) refreshCalls += 1
      return null
    },
    onSessionExpired: () => {
      sessionExpiredCalls += 1
    },
  }))

  globalThis.fetch = async (_url, init) => {
    seenAuth = init.headers.Authorization
    return new Response(JSON.stringify({ ok: true }), { status: 200 })
  }

  const demoData = await api('/analytics/dashboard')
  assert.deepEqual(demoData, { ok: true })
  assert.equal(seenAuth, undefined)
  assert.equal(refreshCalls, 0)
  assert.equal(sessionExpiredCalls, 0)

  // Now simulate signed-in request with persistent 401 -> invokes onSessionExpired once (no logout loop)
  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'ds-private',
    datasetVersion: 'v1',
    getFreshToken: async (force) => {
      if (force) refreshCalls += 1
      return force ? 'still-invalid' : 'expired'
    },
    onSessionExpired: () => {
      sessionExpiredCalls += 1
    },
  }))

  globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Expired' }), { status: 401 })
  await assert.rejects(() => api('/analytics/dashboard'), err => err.status === 401)
  assert.equal(refreshCalls, 1)
  assert.equal(sessionExpiredCalls, 1)
})

test('403, 429, and 503 return distinct error metadata and never trigger onSessionExpired', async () => {
  let sessionExpiredCalls = 0
  setApiContextProvider(() => ({
    uid: 'u1',
    activeDatasetId: 'demo',
    datasetVersion: 'demo',
    getFreshToken: async () => 'valid-token',
    onSessionExpired: () => { sessionExpiredCalls += 1 },
  }))

  // 403 email not verified
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Email verification is required' }), { status: 403 })
  await assert.rejects(
    () => api('/datasets/inspect-csv', { method: 'POST', formData: new FormData(), cacheContext: null }),
    err => {
      const info = describeApiError(err)
      assert.equal(err.status, 403)
      assert.equal(info.code, 'EMAIL_NOT_VERIFIED')
      assert.equal(info.actionTo, '/verify-email')
      return true
    },
  )

  // 429 rate limit with Retry-After header and retry_after_seconds body
  globalThis.fetch = async () => new Response(
    JSON.stringify({ detail: 'Compute rate limit exceeded.', retry_after_seconds: 1865 }),
    { status: 429, headers: { 'Retry-After': '1865' } },
  )
  await assert.rejects(
    () => api('/datasets/ds-1/process', { method: 'POST', body: {}, cacheContext: null }),
    err => {
      const info = describeApiError(err)
      assert.equal(err.status, 429)
      assert.equal(err.retryAfterSeconds, 1865)
      assert.equal(info.code, 'RATE_LIMITED')
      assert.match(info.message, /31m 5s/)
      return true
    },
  )

  // 503 backend Firebase Admin not configured
  globalThis.fetch = async () => new Response(
    JSON.stringify({ detail: 'Backend authentication is not configured: firebase-admin SDK is not installed.' }),
    { status: 503 },
  )
  await assert.rejects(
    () => api('/datasets/inspect-csv', { method: 'POST', formData: new FormData(), cacheContext: null }),
    err => {
      const info = describeApiError(err)
      assert.equal(err.status, 503)
      assert.equal(info.code, 'SERVICE_UNAVAILABLE')
      assert.equal(info.actionTo, undefined)
      assert.match(info.message, /service account/i)
      return true
    },
  )

  assert.equal(sessionExpiredCalls, 0)
  assert.equal(formatCooldown(45), '45s')
  assert.equal(formatCooldown(120), '2m')
  assert.equal(formatCooldown(3600), '1h')
  assert.equal(formatCooldown(3900), '1h 5m')
})

test('API base URL and path normalization avoid double /api and default cleanly', () => {
  assert.equal(normalizeApiBaseUrl('https://stockwise-ai-g5gv.onrender.com///', true), 'https://stockwise-ai-g5gv.onrender.com')
  assert.equal(normalizeApiBaseUrl('https://stockwise-ai-g5gv.onrender.com/api/', true), 'https://stockwise-ai-g5gv.onrender.com')
  assert.equal(normalizeApiBaseUrl('', true), 'https://stockwise-ai-g5gv.onrender.com')
  assert.equal(normalizeApiBaseUrl('', false), 'http://localhost:8000')
  assert.equal(normalizeApiPath('/api/health'), '/health')
  assert.equal(normalizeApiPath('health'), '/health')
  assert.equal(normalizeApiPath('/health'), '/health')
  assert.equal(normalizeApiPath('/api/datasets/inspect-csv'), '/datasets/inspect-csv')
  assert.equal(
    buildApiUrl('/api/health', undefined, 'https://stockwise-ai-g5gv.onrender.com/api/'),
    'https://stockwise-ai-g5gv.onrender.com/api/health',
  )
  assert.equal(
    buildApiUrl('analytics/dashboard', { days: 30 }, 'https://stockwise-ai-g5gv.onrender.com///'),
    'https://stockwise-ai-g5gv.onrender.com/api/analytics/dashboard?days=30',
  )
})
