import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react"
import { Link, useLocation } from "react-router-dom"
import {
  Building2,
  Camera,
  ChevronRight,
  ClipboardList,
  KeyRound,
  LayoutDashboard,
  Mail,
  MonitorSmartphone,
  Phone,
  Shield,
  ShieldCheck,
  User,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { useAuthStore } from "@/stores/authStore"
import { useSuperAdminWorkspaceStore } from "@/stores/superAdminWorkspaceStore"
import { authService } from "@/services/auth.service"
import { permissionLabelsForRole } from "@/lib/fiamRolePermissions"
import { SA_PROFILE_HREF } from "@/config/menuConfig"
import { cn } from "@/lib/utils"

function fmtViDateTime(iso?: string | null) {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

function fmtViDateOnly(iso?: string | null) {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString("vi-VN")
}

/** Gọn nhãn thiết bị từ User-Agent (chỉ phía client, không có IP trong DB mặc định). */
function clientDeviceSummary(ua: string): string {
  const u = ua.toLowerCase()
  const isIPhone = /iphone|ipad|ipod/.test(u)
  const isAndroid = /android/.test(u)
  const isMac = /mac os x/.test(u)
  const isWin = /windows/.test(u)

  let os = "Thiết bị"
  if (isWin) os = "Windows"
  else if (isMac) os = "macOS"
  else if (isIPhone) os = "iPhone / iPad"
  else if (isAndroid) os = "Android"

  let browser = "Trình duyệt"
  if (u.includes("edg/")) browser = "Edge"
  else if (u.includes("chrome") && !u.includes("chromium")) browser = "Chrome"
  else if (u.includes("safari") && !u.includes("chrome")) browser = "Safari"
  else if (u.includes("firefox")) browser = "Firefox"

  return `${os} · ${browser}`
}

function InfoRow({
  icon: Icon,
  label,
  value,
  extra,
}: {
  icon: typeof User
  label: string
  value: ReactNode
  extra?: ReactNode
}) {
  return (
    <div className="flex gap-3 py-3 border-b border-gray-100 last:border-b-0">
      <span className="mt-0.5 text-gray-400">
        <Icon className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
          {label}
        </div>
        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900">
          {value}
          {extra}
        </div>
      </div>
    </div>
  )
}

export function ProfilePage() {
  const location = useLocation()
  const isPlatformProfile = location.pathname.startsWith("/platform/profile")
  const saWorkspaceId = useSuperAdminWorkspaceStore((s) => s.companyId)
  const user = useAuthStore((s) => s.user)
  const mergeUser = useAuthStore((s) => s.mergeUser)
  const [sessions, setSessions] = useState<
    { is_current: boolean; expires_at: string | null }[]
  >([])
  const [deviceLine, setDeviceLine] = useState("—")
  const [securityMsg, setSecurityMsg] = useState<string | null>(null)
  const [logoutOthersBusy, setLogoutOthersBusy] = useState(false)

  const loadSessions = useCallback(async () => {
    const list = await authService.listMySessions()
    setSessions(list)
  }, [])

  useEffect(() => {
    if (typeof navigator !== "undefined") {
      setDeviceLine(clientDeviceSummary(navigator.userAgent))
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      const fresh = await authService.getMe()
      if (!cancelled && fresh) {
        mergeUser(fresh)
      }
      if (!cancelled) await loadSessions()
    })()
    return () => {
      cancelled = true
    }
  }, [mergeUser, loadSessions])

  const permissions = useMemo(
    () => (user ? permissionLabelsForRole(user.role) : []),
    [user]
  )
  const permissionPreview = permissions.slice(0, 8)

  const sortedSessions = useMemo(() => {
    const copy = [...sessions]
    copy.sort((a, b) => Number(b.is_current) - Number(a.is_current))
    return copy
  }, [sessions])

  if (!user) {
    return null
  }

  const email = user.email ?? null
  const phone = user.phone ?? null
  const companyName =
    user.role === "SuperAdmin" ? "— (tài khoản nền tảng, không gán tenant)" : user.company ?? "—"

  const profileSubtitle =
    user.role === "SuperAdmin"
      ? "Đây là hồ sơ SuperAdmin — không phải hồ sơ nhân viên doanh nghiệp. Trường “Công ty” để trống/“—” là đúng. Dữ liệu từ MySQL (API /api/me), phiên từ login_sessions."
      : "Quản lý thông tin tài khoản và bảo mật — dữ liệu user từ MySQL (API /api/me), phiên từ login_sessions."

  return (
    <ErpWorkbenchShell
      shellHome={
        isPlatformProfile ? { to: "/platform/overview", label: "FIAM Platform" } : undefined
      }
      breadcrumbs={
        isPlatformProfile
          ? [{ label: "Thông tin cá nhân" }]
          : [{ label: "Quản trị" }, { label: "Thông tin cá nhân" }]
      }
      title="Thông tin cá nhân"
      subtitle={profileSubtitle}
      actions={
        <div className="flex flex-wrap gap-2">
          {isPlatformProfile ? (
            <>
              {saWorkspaceId ? (
                <Link to="/admin">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="rounded border-gray-300 text-xs normal-case"
                  >
                    Vào workspace · {saWorkspaceId}
                  </Button>
                </Link>
              ) : null}
              <Link to="/platform/overview">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="rounded border-gray-300 text-xs normal-case"
                >
                  Tổng quan platform
                </Button>
              </Link>
            </>
          ) : (
            <>
              {user.role === "SuperAdmin" ? (
                <Link to={SA_PROFILE_HREF}>
                  <Button
                    type="button"
                    size="sm"
                    className="rounded bg-indigo-600 hover:bg-indigo-700 text-white text-xs normal-case"
                  >
                    Mở hồ sơ trên Platform
                  </Button>
                </Link>
              ) : null}
              <Link to="/admin">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="rounded border-gray-300 text-xs normal-case"
                >
                  Command Center
                </Button>
              </Link>
            </>
          )}
        </div>
      }
    >
      <div className="max-w-6xl space-y-4">
        {user.role === "SuperAdmin" && !isPlatformProfile ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-950">
            <strong>Giao diện tenant (/admin):</strong> Bạn đang xem hồ sơ trong shell vận hành doanh
            nghiệp{saWorkspaceId ? ` (workspace ${saWorkspaceId})` : ""}. Nội dung vẫn là tài khoản
            SuperAdmin của bạn. Để đồng bộ menu với cổng nền tảng, dùng{" "}
            <Link to={SA_PROFILE_HREF} className="font-semibold underline">
              Thông tin cá nhân trên Platform
            </Link>
            .
          </div>
        ) : null}
        {user.role === "SuperAdmin" && isPlatformProfile && saWorkspaceId ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-[11px] text-slate-700">
            Workspace tenant <span className="font-mono font-semibold">{saWorkspaceId}</span> vẫn đang
            bật — API dashboard có thể đang scoped theo tenant đó; hồ sơ này không đổi.
          </div>
        ) : null}
        {/* Header card */}
        <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
              <div className="relative shrink-0">
                <Avatar className="size-20 rounded-full border-2 border-gray-100">
                  <AvatarFallback className="rounded-full bg-violet-100 text-violet-800 text-xl font-semibold">
                    {user.initials}
                  </AvatarFallback>
                </Avatar>
                <span
                  className="absolute bottom-0 right-0 flex size-7 items-center justify-center rounded-full border border-gray-200 bg-white text-gray-500 shadow-sm"
                  aria-hidden
                >
                  <Camera className="size-3.5" />
                </span>
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold text-gray-900">{user.name}</h2>
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 border border-emerald-200/80">
                    {user.roleLabel}
                  </span>
                </div>
                <p className="mt-1 text-sm text-gray-600">
                  {email ?? "—"}{" "}
                  {phone ? (
                    <span className="text-gray-400">· {phone}</span>
                  ) : null}
                </p>
              </div>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded border-gray-300 normal-case shrink-0"
              onClick={() =>
                setSecurityMsg(
                  "Chỉnh sửa hồ sơ đầy đủ sẽ qua form quản trị / API cập nhật user — luồn Streamlit hoặc endpoint PATCH /api/me (bổ sung sau)."
                )
              }
            >
              Chỉnh sửa hồ sơ
            </Button>
          </div>

          <div className="mt-6 grid gap-4 border-t border-gray-100 pt-5 text-sm sm:grid-cols-2">
            <div className="space-y-2">
              <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
                Công ty
              </div>
              <div className="font-medium text-gray-900 leading-snug">{companyName}</div>
            </div>
            <div className="space-y-2">
              <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
                Vai trò
              </div>
              <div className="font-medium text-gray-900">{user.roleLabel}</div>
            </div>
            <div className="space-y-2">
              <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
                Tên đăng nhập
              </div>
              <div className="font-medium text-gray-900 font-mono text-[13px]">
                {user.username}
              </div>
            </div>
            <div className="space-y-2">
              <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
                Tham gia từ
              </div>
              <div className="font-medium text-gray-900">
                {fmtViDateOnly(user.created_at)}
              </div>
            </div>
          </div>
        </div>

        {securityMsg ? (
          <p className="text-xs text-sky-900 bg-sky-50 border border-sky-200 rounded-lg px-3 py-2">
            {securityMsg}
            <button
              type="button"
              className="ml-2 underline font-medium"
              onClick={() => setSecurityMsg(null)}
            >
              Đóng
            </button>
          </p>
        ) : null}

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* Account */}
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <div className="border-b border-gray-100 px-4 py-3">
              <h3 className="text-sm font-semibold text-gray-900">Thông tin tài khoản</h3>
            </div>
            <div className="px-4">
              <InfoRow icon={User} label="Họ tên" value={user.name} />
              <InfoRow
                icon={Mail}
                label="Email"
                value={email ?? "—"}
                extra={
                  email ? (
                    <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-emerald-800 border border-emerald-200/80">
                      Đã xác thực
                    </span>
                  ) : null
                }
              />
              <InfoRow icon={Phone} label="Số điện thoại" value={phone ?? "—"} />
              <InfoRow
                icon={User}
                label="Tên đăng nhập"
                value={<span className="font-mono text-[13px]">{user.username}</span>}
              />
              <InfoRow icon={Shield} label="Vai trò" value={user.roleLabel} />
              <InfoRow icon={Building2} label="Công ty" value={companyName} />
            </div>
          </div>

          {/* Security */}
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <div className="border-b border-gray-100 px-4 py-3">
              <h3 className="text-sm font-semibold text-gray-900">Bảo mật</h3>
            </div>
            <div className="divide-y divide-gray-100">
              <div className="flex flex-col gap-2 px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="text-sm font-medium text-gray-900">Đổi mật khẩu</div>
                  <p className="mt-0.5 text-xs text-gray-500">
                    Cập nhật mật khẩu đăng nhập của bạn (qua quản trị DB / form Streamlit, API đổi mật khẩu bổ sung sau).
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="rounded border-gray-300 normal-case shrink-0"
                  onClick={() =>
                    setSecurityMsg(
                      "Đổi mật khẩu trong đồ án hiện dùng bảng users (DEV có thể cập nhật trực tiếp); endpoint React sẽ nối sau."
                    )
                  }
                >
                  <KeyRound className="size-3.5 mr-1.5" />
                  Đổi mật khẩu
                </Button>
              </div>
              <div className="flex flex-col gap-2 px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="text-sm font-medium text-gray-900">Xác thực 2 lớp (2FA)</div>
                  <p className="mt-0.5 text-xs text-gray-500">
                    Tăng cường bảo mật cho tài khoản FIAM (chưa triển khai trong phiên bản đồ án).
                  </p>
                  <span className="mt-1 inline-block text-[11px] font-semibold text-amber-800">
                    Chưa bật
                  </span>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="rounded border-gray-300 normal-case shrink-0 opacity-60"
                  disabled
                >
                  Bật ngay
                </Button>
              </div>
              <div className="flex flex-col gap-2 px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="text-sm font-medium text-gray-900">
                    Đăng xuất tất cả thiết bị khác
                  </div>
                  <p className="mt-0.5 text-xs text-gray-500">
                    Xóa các phiên khác trong bảng <code className="text-[11px]">login_sessions</code>{" "}
                    (giữ phiên trình duyệt này).
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="rounded border-gray-300 normal-case shrink-0 text-red-700 border-red-200 hover:bg-red-50"
                  disabled={logoutOthersBusy}
                  onClick={async () => {
                    setLogoutOthersBusy(true)
                    const r = await authService.logoutOtherSessions()
                    setLogoutOthersBusy(false)
                    if (r.ok) {
                      setSecurityMsg(
                        r.removed != null && r.removed > 0
                          ? `Đã đăng xuất ${r.removed} phiên khác.`
                          : "Không còn phiên khác hoặc đã xóa xong."
                      )
                      await loadSessions()
                    } else {
                      setSecurityMsg(r.message ?? "Không thực hiện được.")
                    }
                  }}
                >
                  {logoutOthersBusy ? "Đang xử lý…" : "Đăng xuất"}
                </Button>
              </div>
            </div>
          </div>

          {/* Permissions */}
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <div className="border-b border-gray-100 px-4 py-3">
              <h3 className="text-sm font-semibold text-gray-900">Quyền hiện tại</h3>
              <p className="text-[11px] text-gray-500 mt-0.5">
                Gán theo vai trò FIAM trong đồ án (khớp ma trận phân quyền).
              </p>
            </div>
            <div className="p-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {permissionPreview.map((p) => (
                  <div
                    key={p.key}
                    className="flex items-start gap-2 rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2"
                  >
                    <ShieldCheck className="size-4 text-emerald-600 shrink-0 mt-0.5" />
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-medium text-gray-900 leading-tight">
                        {p.label}
                      </div>
                      <span className="mt-1 inline-block rounded-full bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 border border-emerald-200/70">
                        Được cấp
                      </span>
                    </div>
                  </div>
                ))}
              </div>
              <Link
                to="/admin/permissions"
                className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-violet-700 hover:underline"
              >
                Xem tất cả quyền
                <ChevronRight className="size-3.5" />
              </Link>
            </div>
          </div>

          {user.role === "Accountant" ? (
            <div className="rounded-xl border border-teal-100 bg-teal-50/40 shadow-sm overflow-hidden lg:col-span-2">
              <div className="border-b border-teal-100 px-4 py-3">
                <h3 className="text-sm font-semibold text-gray-900">Khu vực làm việc kế toán</h3>
                <p className="text-[11px] text-gray-600 mt-0.5">
                  Thu hồi nợ và vận hành — cùng shell với admin công ty, tập trung task và khách hàng.
                </p>
              </div>
              <div className="p-4 flex flex-wrap gap-3">
                <Link
                  to="/admin/accounting"
                  className="inline-flex items-center gap-2 rounded-lg border border-teal-200 bg-white px-3 py-2 text-xs font-semibold text-teal-900 hover:bg-teal-50"
                >
                  <LayoutDashboard className="size-4 shrink-0" />
                  Dashboard công việc
                </Link>
                <Link
                  to="/admin/actions/tasks"
                  className="inline-flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs font-semibold text-gray-800 hover:bg-gray-50"
                >
                  <ClipboardList className="size-4 shrink-0" />
                  Việc cần làm
                </Link>
                <Link
                  to="/admin/accounting/timeline"
                  className="inline-flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs font-semibold text-gray-800 hover:bg-gray-50"
                >
                  Timeline hoạt động
                </Link>
              </div>
              <p className="px-4 pb-4 text-[11px] text-gray-500">
                Hiệu suất xử lý / task đã hoàn thành: bản demo chưa nối KPI cá nhân — sẽ bổ sung khi có API.
              </p>
            </div>
          ) : null}

          {/* Sessions */}
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <div className="border-b border-gray-100 px-4 py-3">
              <h3 className="text-sm font-semibold text-gray-900">
                Phiên đăng nhập gần đây
              </h3>
              <p className="text-[11px] text-gray-500 mt-0.5">
                Các phiên còn hiệu lực trong CSDL; thiết bị hiện tại lấy từ trình duyệt.
              </p>
            </div>
            <div className="divide-y divide-gray-100">
              {sortedSessions.length === 0 ? (
                <div className="px-4 py-6 text-sm text-gray-500 text-center">
                  Chưa tải được phiên hoặc token hết hạn — thử tải lại trang.
                </div>
              ) : (
                sortedSessions.map((s, idx) => (
                  <div key={`${s.is_current}-${idx}-${s.expires_at}`} className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <MonitorSmartphone className="size-4 text-gray-400" />
                      <span className="text-sm font-medium text-gray-900">
                        {s.is_current ? "Thiết bị hiện tại" : "Phiên khác"}
                      </span>
                      {s.is_current ? (
                        <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-800 border border-sky-200/80">
                          Hiện tại
                        </span>
                      ) : null}
                    </div>
                    <div className="mt-1 text-xs text-gray-600 space-y-0.5">
                      <div>
                        {s.is_current ? deviceLine : "Thiết bị / trình duyệt — không lưu trong phiên"}
                      </div>
                      <div className="text-gray-400">
                        IP & địa lý: không thu thập trên phiên bản đồ án (thiếu cột trong{" "}
                        <code className="text-[10px]">login_sessions</code>).
                      </div>
                      <div>
                        Hết hạn phiên:{" "}
                        <span className="text-gray-700 font-medium">
                          {fmtViDateTime(s.expires_at)}
                        </span>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
            <div className="border-t border-gray-100 px-4 py-3">
              <button
                type="button"
                className={cn(
                  "text-xs font-medium text-violet-700 hover:underline inline-flex items-center gap-1"
                )}
                onClick={() => void loadSessions()}
              >
                Làm mới danh sách phiên
                <ChevronRight className="size-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
