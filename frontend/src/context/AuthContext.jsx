import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import {
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  reload,
  sendEmailVerification,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signOut,
  updateProfile,
} from 'firebase/auth'
import { api, setApiContextProvider } from '../services/api'
import { auth } from '../services/firebase'
import {
  deleteDatasetMetadata,
  ensureUserProfile,
  listDatasetMetadata,
  saveDatasetMetadata,
  saveWorkspacePreferences,
  seedDemoDataset,
  seedWorkspacePreferences,
  setActiveDatasetId,
} from '../services/firestoreService'
import { clearUserCache, invalidateDatasetCache } from '../services/localCache'
import { getWorkspaceSettings, updateWorkspaceSettings } from '../services/workspaceSettings'

const AuthContext = createContext(null)

const DEMO_ENTRY = {
  id: 'demo',
  dataset_id: 'demo',
  label: 'Demo Dataset',
  source: 'demo',
  status: 'ready',
  datasetVersion: 'demo',
}

function cloneFirebaseUser(firebaseUser) {
  if (!firebaseUser) return null
  return Object.assign(Object.create(Object.getPrototypeOf(firebaseUser)), firebaseUser)
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [authLoading, setAuthLoading] = useState(Boolean(auth))
  const [sessionExpired, setSessionExpired] = useState(false)
  const [activeDatasetId, setActiveDatasetIdState] = useState('demo')
  const [datasets, setDatasets] = useState([DEMO_ENTRY])
  const [resendCooldown, setResendCooldown] = useState(0)

  const userRef = useRef(null)
  const activeDatasetRef = useRef('demo')
  const datasetsRef = useRef(datasets)
  const [authReady] = useState(() => {
    if (!auth) return { promise: Promise.resolve(), resolve: null }
    let resolveFn = null
    const promise = new Promise(resolve => {
      resolveFn = resolve
    })
    return { promise, resolve: resolveFn }
  })
  const authReadyRef = useRef(authReady)

  useEffect(() => {
    userRef.current = user
    activeDatasetRef.current = activeDatasetId
    datasetsRef.current = datasets
  }, [user, activeDatasetId, datasets])

  useEffect(() => {
    if (resendCooldown <= 0) return undefined
    const timer = setTimeout(() => setResendCooldown(c => Math.max(0, c - 1)), 1000)
    return () => clearTimeout(timer)
  }, [resendCooldown])

  const getFreshToken = useCallback(async (forceRefresh = false) => {
    const current = auth?.currentUser || (typeof userRef.current?.getIdToken === 'function' ? userRef.current : null)
    if (!current) return null
    const token = await current.getIdToken(forceRefresh)
    if (token && forceRefresh) setSessionExpired(false)
    return token
  }, [])

  const logout = useCallback(async ({ purgeCache = false } = {}) => {
    const uid = userRef.current?.uid
    if (purgeCache && uid) {
      await clearUserCache(uid).catch(() => {})
    }
    userRef.current = null
    activeDatasetRef.current = 'demo'
    datasetsRef.current = [DEMO_ENTRY]
    setUser(null)
    setSessionExpired(false)
    setActiveDatasetIdState('demo')
    setDatasets([DEMO_ENTRY])
    if (auth) await signOut(auth).catch(() => {})
  }, [])

  const refreshDatasets = useCallback(async (uidOverride) => {
    const uid = uidOverride || userRef.current?.uid
    if (!uid) {
      datasetsRef.current = [DEMO_ENTRY]
      setDatasets([DEMO_ENTRY])
      return [DEMO_ENTRY]
    }
    const [fsList, backendResp] = await Promise.all([
      listDatasetMetadata(uid).catch(() => []),
      api('/datasets', { cacheContext: null }).catch(() => ({ datasets: [] })),
    ])
    const fsById = new Map(fsList.map(item => [item.id || item.dataset_id, item]))
    const backendList = Array.isArray(backendResp?.datasets) ? backendResp.datasets : []
    const merged = []
    const seen = new Set()

    for (const item of backendList) {
      const id = item.dataset_id
      seen.add(id)
      const meta = fsById.get(id) || {}
      merged.push({
        ...meta,
        id,
        dataset_id: id,
        label: meta.label || item.name || id,
        source: item.is_demo ? 'demo' : meta.source || 'upload',
        status: item.status || meta.status || 'ready',
        stage: item.stage || null,
        rowCount: item.row_count ?? meta.rowCount ?? null,
        datasetVersion: item.updated_at || meta.datasetVersion || id,
      })
    }
    for (const meta of fsList) {
      const id = meta.id || meta.dataset_id
      if (!seen.has(id)) {
        merged.push({ ...meta, id, dataset_id: id })
      }
    }
    if (!merged.some(d => d.id === 'demo')) {
      merged.unshift(DEMO_ENTRY)
    }
    datasetsRef.current = merged
    setDatasets(merged)
    return merged
  }, [])

  const hydrateUserWorkspace = useCallback(async (firebaseUser) => {
    if (!firebaseUser || !firebaseUser.emailVerified) return
    const profile = await ensureUserProfile(firebaseUser).catch(() => null)
    const [prefs] = await Promise.all([
      seedWorkspacePreferences(firebaseUser.uid, getWorkspaceSettings()).catch(() => null),
      seedDemoDataset(firebaseUser.uid).catch(() => {}),
    ])
    if (prefs) {
      updateWorkspaceSettings(old => ({
        ...old,
        ...prefs,
        visiblePanels: { ...old.visiblePanels, ...(prefs.visiblePanels || {}) },
        panelOrder: Array.isArray(prefs.panelOrder) && prefs.panelOrder.length ? prefs.panelOrder : old.panelOrder,
        savedFilters: Array.isArray(prefs.savedFilters) ? prefs.savedFilters : old.savedFilters,
      }))
    }
    const list = await refreshDatasets(firebaseUser.uid)
    const preferred = profile?.activeDatasetId || 'demo'
    const exists = list.some(d => d.id === preferred && d.status === 'ready')
    const nextActive = exists ? preferred : 'demo'
    activeDatasetRef.current = nextActive
    setActiveDatasetIdState(nextActive)
  }, [refreshDatasets])

  useEffect(() => {
    setApiContextProvider(() => {
      const current = userRef.current
      const activeId = activeDatasetRef.current || 'demo'
      const activeMeta = datasetsRef.current.find(d => d.id === activeId)
      return {
        uid: current?.uid || 'guest',
        activeDatasetId: activeId,
        datasetVersion: activeMeta?.datasetVersion || (activeId === 'demo' ? 'demo' : activeId),
        waitForAuth: () => authReadyRef.current.promise,
        getFreshToken,
        onSessionExpired: () => {
          if (userRef.current) setSessionExpired(true)
        },
      }
    })
    return () => setApiContextProvider(null)
  }, [getFreshToken])

  useEffect(() => {
    if (!auth) return undefined
    const unsubscribe = onAuthStateChanged(auth, async (firebaseUser) => {
      setUser(firebaseUser)
      userRef.current = firebaseUser
      if (authReadyRef.current.resolve) {
        authReadyRef.current.resolve()
        authReadyRef.current.resolve = null
      }
      if (firebaseUser && firebaseUser.emailVerified) {
        setSessionExpired(false)
        await hydrateUserWorkspace(firebaseUser)
      } else if (firebaseUser) {
        await ensureUserProfile(firebaseUser).catch(() => {})
      } else {
        activeDatasetRef.current = 'demo'
        datasetsRef.current = [DEMO_ENTRY]
        setActiveDatasetIdState('demo')
        setDatasets([DEMO_ENTRY])
      }
      setAuthLoading(false)
    })
    return () => unsubscribe()
  }, [hydrateUserWorkspace])

  const register = useCallback(async (email, password, displayName) => {
    if (!auth) throw new Error('Firebase is not configured.')
    const cred = await createUserWithEmailAndPassword(auth, email.trim(), password)
    const trimmedName = displayName?.trim() || ''
    if (trimmedName) {
      await updateProfile(cred.user, { displayName: trimmedName })
    }
    // Create the initial users/{uid} document immediately before email verification.
    await ensureUserProfile(cred.user, { displayNameOverride: trimmedName }).catch(() => {})
    setSessionExpired(false)
    const nextUser = cloneFirebaseUser(cred.user)
    userRef.current = nextUser
    setUser(nextUser)
    await sendEmailVerification(cred.user)
    setResendCooldown(60)
    return cred.user
  }, [])

  const login = useCallback(async (email, password) => {
    if (!auth) throw new Error('Firebase is not configured.')
    const cred = await signInWithEmailAndPassword(auth, email.trim(), password)
    setSessionExpired(false)
    return cred.user
  }, [])

  const sendPasswordReset = useCallback(async (email) => {
    if (!auth) throw new Error('Firebase is not configured.')
    await sendPasswordResetEmail(auth, email.trim())
  }, [])

  const resendVerification = useCallback(async () => {
    if (!auth?.currentUser) throw new Error('No signed-in user.')
    if (resendCooldown > 0) return
    await sendEmailVerification(auth.currentUser)
    setResendCooldown(60)
  }, [resendCooldown])

  const refreshVerificationStatus = useCallback(async () => {
    if (!auth?.currentUser) return false
    await reload(auth.currentUser)
    await auth.currentUser.getIdToken(true)
    const refreshed = cloneFirebaseUser(auth.currentUser)
    userRef.current = refreshed
    setUser(refreshed)
    if (refreshed?.emailVerified) {
      setSessionExpired(false)
      await hydrateUserWorkspace(refreshed)
      return true
    }
    return false
  }, [hydrateUserWorkspace])

  const selectDataset = useCallback(async (datasetId) => {
    activeDatasetRef.current = datasetId
    setActiveDatasetIdState(datasetId)
    if (userRef.current?.uid && userRef.current?.emailVerified) {
      await setActiveDatasetId(userRef.current.uid, datasetId).catch(() => {})
    }
  }, [])

  const registerDataset = useCallback(async (datasetId, metadata) => {
    const uid = userRef.current?.uid
    if (!uid || !userRef.current?.emailVerified) return
    await invalidateDatasetCache(uid, datasetId).catch(() => {})
    await saveDatasetMetadata(uid, datasetId, metadata).catch(() => {})
    await refreshDatasets(uid)
  }, [refreshDatasets])

  const removeDataset = useCallback(async (datasetId) => {
    await authReadyRef.current.promise
    const uid = userRef.current?.uid
    if (!uid || !userRef.current?.emailVerified || datasetId === 'demo') return
    await api(`/datasets/${encodeURIComponent(datasetId)}`, { method: 'DELETE' })
    await invalidateDatasetCache(uid, datasetId).catch(() => {})
    await deleteDatasetMetadata(uid, datasetId).catch(() => {})
    if (activeDatasetRef.current === datasetId) {
      await selectDataset('demo')
    }
    await refreshDatasets(uid)
  }, [refreshDatasets, selectDataset])

  const updatePreferences = useCallback(async (patchOrUpdater) => {
    updateWorkspaceSettings(patchOrUpdater)
    const latest = getWorkspaceSettings()
    if (userRef.current?.uid && userRef.current?.emailVerified) {
      await saveWorkspacePreferences(userRef.current.uid, latest).catch(() => {})
    }
  }, [])

  const activeDataset = useMemo(
    () => datasets.find(d => d.id === activeDatasetId) || datasets[0],
    [datasets, activeDatasetId],
  )

  const dismissSessionExpired = useCallback(() => setSessionExpired(false), [])

  const value = useMemo(
    () => ({
      user,
      authLoading,
      sessionExpired,
      dismissSessionExpired,
      isAuthenticated: Boolean(user),
      isVerified: Boolean(user?.emailVerified),
      activeDatasetId,
      activeDataset,
      datasetVersion: activeDataset?.datasetVersion || (activeDatasetId === 'demo' ? 'demo' : activeDatasetId),
      datasets,
      resendCooldown,
      register,
      login,
      logout,
      sendPasswordReset,
      resendVerification,
      refreshVerificationStatus,
      getFreshToken,
      selectDataset,
      refreshDatasets,
      registerDataset,
      removeDataset,
      updatePreferences,
    }),
    [
      user,
      authLoading,
      sessionExpired,
      dismissSessionExpired,
      activeDatasetId,
      activeDataset,
      datasets,
      resendCooldown,
      register,
      login,
      logout,
      sendPasswordReset,
      resendVerification,
      refreshVerificationStatus,
      getFreshToken,
      selectDataset,
      refreshDatasets,
      registerDataset,
      removeDataset,
      updatePreferences,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
