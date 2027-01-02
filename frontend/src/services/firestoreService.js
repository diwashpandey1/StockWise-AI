import {
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  serverTimestamp,
  setDoc,
} from 'firebase/firestore'
import { db } from './firebase'

// Fields reserved for server/admin control — client code must never write these.
const FORBIDDEN_USER_FIELDS = new Set(['role', 'exemptFromRateLimit', 'lastComputeAt'])

const DEMO_METADATA = {
  id: 'demo',
  label: 'Demo Dataset',
  source: 'demo',
  filename: null,
  rowCount: null,
  skuCount: null,
  dateMin: null,
  dateMax: null,
  modelName: null,
  metricsSummary: null,
  columnMapping: null,
  computeMode: 'standard',
  resolvedMode: 'standard',
  routingReasons: ['Preloaded retail benchmark dataset.'],
  estimatedFields: [],
  status: 'ready',
  datasetVersion: 'demo',
}

function userDocRef(uid) {
  return doc(db, 'users', uid)
}

function preferencesDocRef(uid) {
  return doc(db, 'users', uid, 'preferences', 'workspace')
}

function datasetDocRef(uid, datasetId) {
  return doc(db, 'users', uid, 'datasets', datasetId)
}

function stripForbiddenUserFields(payload) {
  const clean = {}
  for (const [key, value] of Object.entries(payload)) {
    if (!FORBIDDEN_USER_FIELDS.has(key)) clean[key] = value
  }
  return clean
}

function normalizePreferencesPayload(preferences = {}) {
  return {
    currency: preferences.currency || 'USD',
    defaultServiceLevel: preferences.defaultServiceLevel ?? 0.95,
    defaultLeadTimeShift: preferences.defaultLeadTimeShift ?? 0,
    defaultHoldingCostRate: preferences.defaultHoldingCostRate ?? null,
    visiblePanels: preferences.visiblePanels && typeof preferences.visiblePanels === 'object'
      ? preferences.visiblePanels
      : {},
    panelOrder: Array.isArray(preferences.panelOrder) ? preferences.panelOrder : [],
    savedFilters: Array.isArray(preferences.savedFilters) ? preferences.savedFilters : [],
  }
}

export async function ensureUserProfile(user, { displayNameOverride } = {}) {
  if (!db || !user?.uid) return null
  const ref = userDocRef(user.uid)
  const snap = await getDoc(ref)
  const resolvedDisplayName =
    displayNameOverride !== undefined ? String(displayNameOverride || '').trim() : String(user.displayName || '').trim()
  const resolvedEmail = String(user.email || '').trim()
  const resolvedVerified = Boolean(user.emailVerified)

  if (!snap.exists()) {
    const profile = stripForbiddenUserFields({
      email: resolvedEmail,
      displayName: resolvedDisplayName,
      emailVerified: resolvedVerified,
      activeDatasetId: 'demo',
      createdAt: serverTimestamp(),
      updatedAt: serverTimestamp(),
    })
    await setDoc(ref, profile, { merge: true })
    return {
      email: resolvedEmail,
      displayName: resolvedDisplayName,
      emailVerified: resolvedVerified,
      activeDatasetId: 'demo',
    }
  }

  const data = snap.data()
  const patch = { updatedAt: serverTimestamp() }
  if (resolvedVerified !== Boolean(data.emailVerified)) {
    patch.emailVerified = resolvedVerified
  }
  if (resolvedEmail && resolvedEmail !== data.email) {
    patch.email = resolvedEmail
  }
  if (resolvedDisplayName && resolvedDisplayName !== data.displayName) {
    patch.displayName = resolvedDisplayName
  }
  await setDoc(ref, stripForbiddenUserFields(patch), { merge: true })
  return { ...data, ...stripForbiddenUserFields(patch) }
}

export async function seedWorkspacePreferences(uid, initialPreferences = {}) {
  if (!db || !uid) return null
  const ref = preferencesDocRef(uid)
  const snap = await getDoc(ref)
  if (snap.exists()) return snap.data()
  const payload = normalizePreferencesPayload(initialPreferences)
  await setDoc(ref, { ...payload, updatedAt: serverTimestamp() }, { merge: true })
  return payload
}

export async function seedDemoDataset(uid) {
  if (!db || !uid) return
  const ref = datasetDocRef(uid, 'demo')
  const snap = await getDoc(ref)
  if (!snap.exists()) {
    await setDoc(ref, { ...DEMO_METADATA, updatedAt: serverTimestamp() }, { merge: true })
  }
}

export async function setActiveDatasetId(uid, datasetId) {
  if (!db || !uid) return
  await setDoc(
    userDocRef(uid),
    stripForbiddenUserFields({ activeDatasetId: datasetId, updatedAt: serverTimestamp() }),
    { merge: true },
  )
}

export async function loadWorkspacePreferences(uid) {
  if (!db || !uid) return null
  const snap = await getDoc(preferencesDocRef(uid))
  return snap.exists() ? snap.data() : null
}

export async function saveWorkspacePreferences(uid, preferences) {
  if (!db || !uid) return
  await setDoc(
    preferencesDocRef(uid),
    {
      ...normalizePreferencesPayload(preferences),
      updatedAt: serverTimestamp(),
    },
    { merge: true },
  )
}

export async function listDatasetMetadata(uid) {
  if (!db || !uid) return [DEMO_METADATA]
  const snap = await getDocs(collection(db, 'users', uid, 'datasets'))
  const items = snap.docs.map(d => ({ id: d.id, ...d.data() }))
  if (!items.some(item => item.id === 'demo')) items.unshift(DEMO_METADATA)
  return items
}

export async function saveDatasetMetadata(uid, datasetId, metadata) {
  if (!db || !uid || !datasetId) return
  // Strictly metadata only — never store forecast arrays, sales rows, or SKU recommendation lists.
  const payload = {
    id: datasetId,
    label: metadata.label || datasetId,
    source: metadata.source || 'upload',
    filename: metadata.filename || null,
    rowCount: metadata.rowCount ?? null,
    skuCount: metadata.skuCount ?? null,
    dateMin: metadata.dateMin || null,
    dateMax: metadata.dateMax || null,
    modelName: metadata.modelName || null,
    metricsSummary: metadata.metricsSummary || null,
    columnMapping: metadata.columnMapping || null,
    computeMode: metadata.computeMode || 'auto',
    resolvedMode: metadata.resolvedMode || null,
    routingReasons: Array.isArray(metadata.routingReasons) ? metadata.routingReasons : [],
    estimatedFields: Array.isArray(metadata.estimatedFields) ? metadata.estimatedFields : [],
    status: metadata.status || 'ready',
    datasetVersion: metadata.datasetVersion || String(Date.now()),
    updatedAt: serverTimestamp(),
  }
  await setDoc(datasetDocRef(uid, datasetId), payload, { merge: true })
}

export async function deleteDatasetMetadata(uid, datasetId) {
  if (!db || !uid || !datasetId || datasetId === 'demo') return
  await deleteDoc(datasetDocRef(uid, datasetId))
}
