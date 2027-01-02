import 'fake-indexeddb/auto'
import test from 'node:test'
import assert from 'node:assert/strict'
import { clearUserCache, getCached, getCacheStats, invalidateDatasetCache, setCached } from '../src/services/localCache.js'

test('cache entries are versioned and invalidation is limited to the requested prefix', async () => {
  const key = { uid: 'user', datasetId: 'demo', datasetVersion: '1', cacheKey: '/products' }
  const next = { ...key, datasetVersion: '2' }
  const otherDataset = { ...key, datasetId: 'demo2' }
  const otherUser = { ...key, uid: 'user2' }
  for (const parts of [key, next, otherDataset, otherUser]) await setCached(parts, { rows: [1, 2] })
  assert.deepEqual(await getCached(key), { rows: [1, 2] })
  const stats = await getCacheStats('user')
  assert.equal(stats.entryCount, 3)
  assert.ok(stats.byteSize > 0)
  await invalidateDatasetCache('user', 'demo')
  assert.equal(await getCached(key), undefined)
  assert.equal(await getCached(next), undefined)
  assert.ok(await getCached(otherDataset))
  await clearUserCache('user')
  assert.equal((await getCacheStats('user')).entryCount, 0)
  assert.ok(await getCached(otherUser))
  await clearUserCache('user2')
})

test('incomplete cache keys are rejected', () => {
  assert.throws(() => getCached({ uid: 'user', datasetId: 'demo', cacheKey: '/products' }))
})
