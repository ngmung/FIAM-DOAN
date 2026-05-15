import { useEffect, useState } from "react"
import { Link, useSearchParams, useNavigate } from "react-router-dom"
import { Building2, CheckCircle2, Shield } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { invitePublicService } from "@/services/employees.service"
import { normalizeRole } from "@/lib/authUser"
import type { UserRole } from "@/stores/authStore"

const ROLE_VI: Record<UserRole, string> = {
  SuperAdmin: "Quản trị hệ thống",
  CompanyAdmin: "Admin công ty",
  Accountant: "Kế toán",
  Manager: "Quản lý",
}

export default function AcceptInvitePage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const token = (params.get("token") || params.get("invite_token") || "").trim()

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [companyName, setCompanyName] = useState("")
  const [fullName, setFullName] = useState("")
  const [email, setEmail] = useState("")
  const [roleKey, setRoleKey] = useState<string>("")
  const [pw, setPw] = useState("")
  const [pw2, setPw2] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [doneUser, setDoneUser] = useState<string | null>(null)

  useEffect(() => {
    if (!token) {
      setLoading(false)
      setError("Thiếu token trong đường dẫn.")
      return
    }
    let cancelled = false
    ;(async () => {
      try {
        const p = await invitePublicService.preview(token)
        if (cancelled) return
        setCompanyName(p.company_name ?? "")
        setFullName(p.full_name)
        setEmail(p.email)
        setRoleKey(p.role)
        setError(null)
      } catch (e: unknown) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Không tải được lời mời.")
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [token])

  const roleNorm = normalizeRole(roleKey || "Manager")
  const roleLabel = ROLE_VI[roleNorm] ?? roleKey

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (pw.length < 8) {
      setError("Mật khẩu ít nhất 8 ký tự.")
      return
    }
    if (pw !== pw2) {
      setError("Mật khẩu xác nhận không khớp.")
      return
    }
    setSubmitting(true)
    try {
      const u = await invitePublicService.accept(token, pw)
      setDoneUser(u)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Không kích hoạt được.")
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-b from-emerald-50 to-white flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-emerald-100 bg-white shadow-xl overflow-hidden">
        <div className="bg-gradient-to-r from-[#078a63] to-[#0bbf8a] text-white px-6 py-8 text-center">
          <div className="text-2xl font-black tracking-widest">FIAM</div>
          <div className="text-xs opacity-90 mt-1 uppercase tracking-wide">
            Financial Risk Intelligence Platform
          </div>
        </div>

        <div className="p-6">
          {loading ? (
            <p className="text-sm text-gray-600 text-center">Đang tải lời mời…</p>
          ) : doneUser ? (
            <div className="text-center space-y-4">
              <CheckCircle2 className="size-12 text-emerald-600 mx-auto" />
              <h1 className="text-lg font-bold text-gray-900">Đã kích hoạt tài khoản</h1>
              <p className="text-sm text-gray-600">
                Đăng nhập bằng username <span className="font-mono font-semibold">{doneUser}</span>
              </p>
              <Button
                type="button"
                className="w-full bg-violet-600 hover:bg-violet-700"
                onClick={() => navigate("/login")}
              >
                Đăng nhập FIAM
              </Button>
            </div>
          ) : error && !companyName && !email ? (
            <div className="text-center text-red-700 text-sm">{error}</div>
          ) : (
            <>
              <h1 className="text-lg font-bold text-gray-900">Chấp nhận lời mời</h1>
              <p className="text-sm text-gray-500 mt-1">
                Bạn được mời tham gia hệ thống. Đặt mật khẩu để hoàn tất.
              </p>
              <div className="mt-4 rounded-xl border border-emerald-100 bg-emerald-50/50 p-3 space-y-2 text-sm">
                <div className="flex items-start gap-2">
                  <Building2 className="size-4 text-emerald-700 mt-0.5" />
                  <div>
                    <div className="text-[11px] font-semibold text-gray-500 uppercase">Công ty</div>
                    <div className="font-semibold text-gray-900">{companyName || "—"}</div>
                  </div>
                </div>
                <div className="flex items-start gap-2">
                  <Shield className="size-4 text-emerald-700 mt-0.5" />
                  <div>
                    <div className="text-[11px] font-semibold text-gray-500 uppercase">Vai trò</div>
                    <div className="font-semibold text-gray-900">{roleLabel}</div>
                  </div>
                </div>
                <div className="text-xs text-gray-600">
                  <b>{fullName}</b> · {email}
                </div>
              </div>

              <form onSubmit={submit} className="mt-6 space-y-4">
                {error ? (
                  <p className="text-xs text-red-700 bg-red-50 border border-red-100 rounded px-2 py-1.5">
                    {error}
                  </p>
                ) : null}
                <div className="space-y-1.5">
                  <Label htmlFor="pw">Tạo mật khẩu</Label>
                  <Input
                    id="pw"
                    type="password"
                    autoComplete="new-password"
                    value={pw}
                    onChange={(e) => setPw(e.target.value)}
                    className="rounded border-gray-300"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pw2">Xác nhận mật khẩu</Label>
                  <Input
                    id="pw2"
                    type="password"
                    autoComplete="new-password"
                    value={pw2}
                    onChange={(e) => setPw2(e.target.value)}
                    className="rounded border-gray-300"
                  />
                </div>
                <Button
                  type="submit"
                  disabled={submitting}
                  className="w-full bg-emerald-600 hover:bg-emerald-700"
                >
                  {submitting ? "Đang xử lý…" : "Xác nhận tham gia"}
                </Button>
              </form>
              <p className="mt-4 text-center text-xs text-gray-500">
                <Link to="/login" className="text-violet-700 font-medium hover:underline">
                  Đã có tài khoản? Đăng nhập
                </Link>
              </p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
