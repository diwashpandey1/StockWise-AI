const DATABASE = 'stockwise_cache'
const STORE = 'api_cache'
let databasePromise

function openDatabase() {
  if (!databasePromise) {
    databasePromise = new Promise((resolve, reject) => {
      if (!globalThis.indexedDB) {
        reject(new Error('IndexedDB is unavailable'))
        return
      }
      const request = indexedDB.open(DATABASE, 1)
      request.onupgradeneeded = () => {
        if (!request.result.objectStoreNames.contains(STORE)) {
          request.result.createObjectStore(STORE)
        }
      }
      request.onerror = () => reject(request.error)
      request.onsuccess = () => {
        const db = request.result
        db.onversionchange = () => { db.close(); databasePromise = undefined }
        resolve(db)
      }
    }).catch(error => {
      databasePromise = undefined
      throw error
    })
  }
  return databasePromise
}

function part(value) {
  if (value === undefined || value === null || String(value) === '') {
    throw new Error('Cache key parts are required')
  }
  return encodeURIComponent(String(value))
}

function keyFor({ uid, datasetId, datasetVersion, cacheKey }) {
  if (typeof cacheKey !== 'string' || !cacheKey) throw new Error('Cache key is required')
  return `${part(uid)}::${part(datasetId)}::${part(datasetVersion)}::${cacheKey}`
}

async function transact(mode, action) {
  const db = await openDatabase()
  return new Promise((resolve, reject) => {
    const transaction = db.transaction(STORE, mode)
    const store = transaction.objectStore(STORE)
    let result
    transaction.oncomplete = () => resolve(result)
    transaction.onerror = () => reject(transaction.error || new Error('Cache transaction failed'))
    transaction.onabort = () => reject(transaction.error || new Error('Cache transaction aborted'))
    action(store, value => { result = value })
  })
}

export function getCached(keyParts) {
  const key = keyFor(keyParts)
  return transact('readonly', (store, setResult) => {
    const request = store.get(key)
    request.onsuccess = () => setResult(request.result?.value)
  })
}

export function setCached(keyParts, value) {
  const key = keyFor(keyParts)
  const byteSize = new TextEncoder().encode(JSON.stringify(value)).byteLength
  return transact('readwrite', store => {
    store.put({ value, cachedAt: Date.now(), byteSize }, key)
  })
}

function removePrefix(prefix) {
  return transact('readwrite', store => {
    const range = IDBKeyRange.bound(prefix, prefix + '\uffff')
    const request = store.openCursor(range)
    request.onsuccess = () => {
      const cursor = request.result
      if (cursor) { cursor.delete(); cursor.continue() }
    }
  })
}

export function invalidateDatasetCache(uid, datasetId) {
  return removePrefix(`${part(uid)}::${part(datasetId)}::`)
}

export function clearUserCache(uid) {
  return removePrefix(`${part(uid)}::`)
}

export function getCacheStats(uid) {
  const prefix = uid === undefined ? '' : `${part(uid)}::`
  return transact('readonly', (store, setResult) => {
    const stats = { entryCount: 0, byteSize: 0 }
    const request = store.openCursor(IDBKeyRange.bound(prefix, prefix + '\uffff'))
    request.onsuccess = () => {
      const cursor = request.result
      if (!cursor) {
        setResult({ ...stats, kilobytes: stats.byteSize / 1024, megabytes: stats.byteSize / 1048576 })
        return
      }
      stats.entryCount += 1
      stats.byteSize += cursor.value.byteSize || 0
      cursor.continue()
    }
  })
}

export function clearAllCache() {
  return transact('readwrite', store => { store.clear() })
}
