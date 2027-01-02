import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import StateFeedback from './components/StateFeedback'
import { AuthProvider, useAuth } from './context/AuthContext'
import { ForgotPasswordPage, LoginPage, RegisterPage, VerifyEmailPage } from './pages/AuthPages'
const InventoryPage = lazy(() => import('./pages/InventoryPage'))
const OverviewPage = lazy(() => import('./pages/OverviewPage'))
const RiskCenterPage = lazy(() => import('./pages/RiskCenterPage'))

const ForecastPage = lazy(() => import('./pages/ForecastPage'))
const AbcAnalysisPage = lazy(() => import('./pages/AbcAnalysisPage'))
const ScenarioPage = lazy(() => import('./pages/ScenarioPage'))
const DatasetsPage = lazy(() => import('./pages/DatasetsPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const InsightsPage = lazy(() => import('./pages/InsightsPage'))

function PublicOnlyAuth({ children }) {
  const { authLoading, isAuthenticated, isVerified } = useAuth()
  if (authLoading) return <StateFeedback loading />
  if (isAuthenticated && isVerified) return <Navigate to="/" replace />
  if (isAuthenticated && !isVerified) return <Navigate to="/verify-email" replace />
  return children
}

function VerifyRouteGuard({ children }) {
  const { authLoading, isAuthenticated, isVerified } = useAuth()
  if (authLoading) return <StateFeedback loading />
  if (!isAuthenticated) return <Navigate to="/login" replace />
  if (isVerified) return <Navigate to="/" replace />
  return children
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense fallback={<StateFeedback loading />}>
          <Routes>
            <Route path="/login" element={<PublicOnlyAuth><LoginPage /></PublicOnlyAuth>} />
            <Route path="/register" element={<PublicOnlyAuth><RegisterPage /></PublicOnlyAuth>} />
            <Route path="/forgot-password" element={<PublicOnlyAuth><ForgotPasswordPage /></PublicOnlyAuth>} />
            <Route path="/verify-email" element={<VerifyRouteGuard><VerifyEmailPage /></VerifyRouteGuard>} />
            <Route element={<Layout />}>
              <Route index element={<OverviewPage />} />
              <Route path="inventory" element={<InventoryPage />} />
              <Route path="forecast" element={<ForecastPage />} />
              <Route path="forecast/:skuKey" element={<ForecastPage />} />
              <Route path="abc" element={<AbcAnalysisPage />} />
              <Route path="risk" element={<RiskCenterPage />} />
              <Route path="scenario" element={<ScenarioPage />} />
              <Route path="datasets" element={<DatasetsPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="insights" element={<InsightsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  )
}
