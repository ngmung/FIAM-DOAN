import { Suspense, lazy, useEffect } from "react"
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom"
import AppShell from "@/layouts/AppShell"
import PlatformShell from "@/layouts/PlatformShell"
import { useAuthStore } from "@/stores/authStore"
import TenantAppGate from "@/components/route-guards/TenantAppGate"
import PlatformGate from "@/components/route-guards/PlatformGate"
import SmartDashboardRedirect from "@/components/route-guards/SmartDashboardRedirect"
import AdminLegacyPlatformRedirect from "@/components/route-guards/AdminLegacyPlatformRedirect"
const DashboardHome = lazy(() => import("@/pages/admin/DashboardHome"))
const AdminDashboard = lazy(() => import("@/pages/admin/AdminDashboard"))
const SuperAdminUsersPage = lazy(() => import("@/pages/superadmin/SuperAdminUsersPage"))
const SuperAdminAuditPage = lazy(() => import("@/pages/superadmin/SuperAdminAuditPage"))
const SuperAdminPermissionsHubPage = lazy(() => import("@/pages/superadmin/SuperAdminPermissionsHubPage"))
const SuperAdminSystemConfigPage = lazy(() => import("@/pages/superadmin/SuperAdminSystemConfigPage"))
const SuperAdminBackupGuidePage = lazy(() => import("@/pages/superadmin/SuperAdminBackupGuidePage"))
const SuperAdminPlatformSettingsPage = lazy(() => import("@/pages/superadmin/SuperAdminPlatformSettingsPage"))
const SuperAdminTenantsPage = lazy(() => import("@/pages/superadmin/SuperAdminTenantsPage"))
const SuperAdminTenantDetailPage = lazy(() => import("@/pages/superadmin/SuperAdminTenantDetailPage"))
const SuperAdminCreateTenantWizardPage = lazy(() => import("@/pages/superadmin/SuperAdminCreateTenantWizardPage"))
const SuperAdminCompanyAdminsPage = lazy(() => import("@/pages/superadmin/SuperAdminCompanyAdminsPage"))
const SuperAdminPipelinePage = lazy(() => import("@/pages/superadmin/SuperAdminPipelinePage"))
const SuperAdminUsagePage = lazy(() => import("@/pages/superadmin/SuperAdminUsagePage"))
const SuperAdminHomePage = lazy(() => import("@/pages/superadmin/SuperAdminHomePage"))
const SuperAdminAiPage = lazy(() => import("@/pages/superadmin/SuperAdminAiPage"))
const RiskCustomersPage = lazy(() => import("@/pages/admin/RiskCustomersPage"))
const DataIngestionPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.DataIngestionPage })))
const AnalyticsRevenuePage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AnalyticsRevenuePage })))
const AnalyticsDebtPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AnalyticsDebtPage })))
const AnalyticsPriorityPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AnalyticsPriorityPage })))
const AnalyticsSegmentPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AnalyticsSegmentPage })))
const TasksFullPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.TasksFullPage })))
const SuggestionsFullPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.SuggestionsFullPage })))
const AlertsFullPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AlertsFullPage })))
const CopilotFullPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.CopilotFullPage })))
const AITimelinePage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AITimelinePage })))
const SimulationPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.SimulationPage })))
const AdminUsersPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AdminUsersPage })))
const AdminPermissionsPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AdminPermissionsPage })))
const AdminSettingsPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.AdminSettingsPage })))
const ClientCompaniesPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.ClientCompaniesPage })))
const ProfilePage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.ProfilePage })))
const MonitorInsightsPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.MonitorInsightsPage })))
const CombinedForecastPage = lazy(() => import("@/pages/admin/FeaturePages").then((m) => ({ default: m.CombinedForecastPage })))
const AccountantWorkspaceHome = lazy(() => import("@/pages/admin/accounting").then((m) => ({ default: m.AccountantWorkspaceHome })))
const AccountantReceivablesPage = lazy(() => import("@/pages/admin/accounting").then((m) => ({ default: m.AccountantReceivablesPage })))
const AccountantCustomerCenterPage = lazy(() => import("@/pages/admin/accounting").then((m) => ({ default: m.AccountantCustomerCenterPage })))
const AccountantAiHubPage = lazy(() => import("@/pages/admin/accounting").then((m) => ({ default: m.AccountantAiHubPage })))
const AccountantOpsTimelinePage = lazy(() => import("@/pages/admin/accounting").then((m) => ({ default: m.AccountantOpsTimelinePage })))
const LandingPage = lazy(() => import("@/pages/LandingPage"))
const LoginPage = lazy(() => import("@/pages/auth/LoginPage"))
const PlatformLoginPage = lazy(() => import("@/pages/auth/PlatformLoginPage"))
const RegisterPage = lazy(() => import("@/pages/auth/RegisterPage"))
const AcceptInvitePage = lazy(() => import("@/pages/auth/AcceptInvitePage"))

function RequireAuth({
  children,
  loginPath = "/login",
}: {
  children: React.ReactNode
  loginPath?: string
}) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const user = useAuthStore((s) => s.user)

  if (!isAuthenticated || !user) {
    return <Navigate to={loginPath} replace />
  }

  return <>{children}</>
}

function PublicRoute({ children }: { children: React.ReactNode }) {
  return <>{children}</>
}

/** Một số email/link cũ dùng /accept_invite — chuyển về route chính thức. */
function AcceptInvitePathAlias() {
  const { search } = useLocation()
  return <Navigate to={`/accept-invite${search}`} replace />
}

function RouteTitleManager() {
  const { pathname } = useLocation()

  useEffect(() => {
    const appTitle = "FIAM.VN - Phân tích rủi ro công nợ thông minh"

    if (pathname === "/") {
      document.title = appTitle
      return
    }

    if (pathname === "/login" || pathname === "/platform/login") {
      document.title = "FIAM - Đăng nhập"
      return
    }

    if (pathname === "/register") {
      document.title = "FIAM - Đăng ký"
      return
    }

    // Các trang chính thức sau khi vào hệ thống (SuperAdmin/Admin/Accountant)
    if (pathname.startsWith("/platform") || pathname.startsWith("/admin")) {
      document.title = appTitle
      return
    }

    document.title = appTitle
  }, [pathname])

  return null
}

export default function App() {
  const hydrate = useAuthStore((s) => s.hydrate)

  useEffect(() => {
    hydrate()
  }, [hydrate])

  return (
    <BrowserRouter>
      <RouteTitleManager />
      <Suspense fallback={<div className="min-h-screen grid place-items-center text-sm text-slate-500">Đang tải màn hình…</div>}>
      <Routes>
        <Route path="/" element={<LandingPage />} />

        <Route
          path="/login"
          element={
            <PublicRoute>
              <LoginPage />
            </PublicRoute>
          }
        />

        <Route
          path="/register"
          element={
            <PublicRoute>
              <RegisterPage />
            </PublicRoute>
          }
        />

        <Route
          path="/accept-invite"
          element={
            <PublicRoute>
              <AcceptInvitePage />
            </PublicRoute>
          }
        />

        <Route path="/accept_invite" element={<AcceptInvitePathAlias />} />

        <Route path="/dashboard" element={<SmartDashboardRedirect />} />

        <Route
          path="/platform/login"
          element={
            <PublicRoute>
              <PlatformLoginPage />
            </PublicRoute>
          }
        />

        {/* ── FIAM Platform (Super Admin) ── */}
        <Route
          path="/platform"
          element={
            <RequireAuth loginPath="/platform/login">
              <PlatformGate>
                <PlatformShell />
              </PlatformGate>
            </RequireAuth>
          }
        >
          <Route index element={<Navigate to="/platform/overview" replace />} />
          <Route path="overview" element={<SuperAdminHomePage />} />
          <Route path="tenants" element={<SuperAdminTenantsPage />} />
          <Route path="pending" element={<Navigate to="/platform/tenants?filter=pending_only" replace />} />
          <Route path="tenants/new" element={<SuperAdminCreateTenantWizardPage />} />
          <Route path="tenants/:tenantId" element={<SuperAdminTenantDetailPage />} />
          <Route path="admins" element={<SuperAdminCompanyAdminsPage />} />
          <Route path="pipeline" element={<SuperAdminPipelinePage />} />
          <Route path="usage" element={<SuperAdminUsagePage />} />
          <Route path="audit" element={<SuperAdminAuditPage />} />
          <Route path="settings" element={<SuperAdminPlatformSettingsPage />} />

          <Route path="system/users" element={<SuperAdminUsersPage />} />
          <Route path="system/permissions" element={<SuperAdminPermissionsHubPage />} />

          <Route path="config/system" element={<SuperAdminSystemConfigPage />} />
          <Route path="config/backup" element={<SuperAdminBackupGuidePage />} />

          <Route path="ai" element={<SuperAdminAiPage />} />
          <Route path="profile" element={<ProfilePage />} />
        </Route>

        {/* ── Ứng dụng nghiệp vụ tenant (/admin) ── */}
        <Route
          path="/admin"
          element={
            <RequireAuth>
              <TenantAppGate>
                <AppShell />
              </TenantAppGate>
            </RequireAuth>
          }
        >
          <Route index element={<DashboardHome />} />
          <Route path="overview" element={<Navigate to="/admin" replace />} />
          <Route path="accounting" element={<AccountantWorkspaceHome />} />
          <Route path="accounting/receivables" element={<AccountantReceivablesPage />} />
          <Route path="accounting/customers/:customerId" element={<AccountantCustomerCenterPage />} />
          <Route
            path="accounting/workflow"
            element={<Navigate to="/admin/actions/tasks" replace />}
          />
          <Route path="accounting/ai" element={<AccountantAiHubPage />} />
          <Route path="accounting/timeline" element={<AccountantOpsTimelinePage />} />
          <Route path="workspace" element={<AdminDashboard />} />
          <Route path="workspace/tasks" element={<TasksFullPage />} />
          <Route path="risk-customers" element={<RiskCustomersPage />} />

          <Route path="data/upload" element={<DataIngestionPage />} />
          <Route path="data/status" element={<Navigate to="/admin/data/upload" replace />} />

          <Route path="analytics/revenue" element={<AnalyticsRevenuePage />} />
          <Route path="analytics/debt" element={<AnalyticsDebtPage />} />
          <Route path="analytics/risk" element={<Navigate to="/admin/risk-customers" replace />} />
          <Route path="analytics/priority" element={<AnalyticsPriorityPage />} />
          <Route path="analytics/segment" element={<AnalyticsSegmentPage />} />

          <Route path="ai/copilot" element={<CopilotFullPage />} />
          <Route path="ai/alerts" element={<AlertsFullPage />} />
          <Route path="ai/timeline" element={<AITimelinePage />} />
          <Route path="ai/simulation" element={<SimulationPage />} />

          <Route path="actions/tasks" element={<TasksFullPage />} />
          <Route path="actions/suggestions" element={<SuggestionsFullPage />} />

          <Route path="companies" element={<ClientCompaniesPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="permissions" element={<AdminPermissionsPage />} />
          <Route path="settings" element={<AdminSettingsPage />} />

          <Route path="profile" element={<ProfilePage />} />

          <Route path="monitor/ai" element={<MonitorInsightsPage />} />
          <Route path="monitor/benchmark" element={<CombinedForecastPage />} />
          <Route path="monitor/alerts" element={<AlertsFullPage />} />
          <Route path="monitor/audit" element={<SuperAdminAuditPage />} />

          {/* Đường cũ → /platform/* */}
          <Route path="platform/*" element={<AdminLegacyPlatformRedirect />} />
          <Route path="system/registrations" element={<Navigate to="/platform/tenants?filter=pending_only" replace />} />
          <Route path="system/companies" element={<Navigate to="/platform/tenants" replace />} />
          <Route path="system/users" element={<Navigate to="/platform/system/users" replace />} />
          <Route path="system/permissions" element={<Navigate to="/platform/system/permissions" replace />} />
          <Route path="config/system" element={<Navigate to="/platform/config/system" replace />} />
          <Route path="config/backup" element={<Navigate to="/platform/config/backup" replace />} />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
    </BrowserRouter>
  )
}
