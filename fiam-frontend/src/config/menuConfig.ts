import {
  LayoutDashboard,
  Upload,
  TrendingUp,
  Wallet,
  AlertTriangle,
  Target,
  Users,
  Bot,
  Bell,
  Clock,
  GitBranch,
  CheckSquare,
  Lightbulb,
  UserCog,
  Shield,
  Settings,
  User,
  Building2,
  Database,
  CalendarClock,
  LayoutGrid,
  ScrollText,
  Wrench,
} from "lucide-react"
import type { UserRole } from "@/stores/authStore"
import { useSuperAdminWorkspaceStore } from "@/stores/superAdminWorkspaceStore"

export type MenuItem = {
  label: string
  icon: React.ComponentType<{ className?: string }>
  href: string
  /** Gọi khi điều hướng (vd: thoát workspace SA). */
  onNavigate?: () => void
  /** Badge số liệu động ở sidebar (nếu có dữ liệu). */
  menuBadge?: "tasks_open" | "alerts" | "notifications" | "timeline_open" | "platform_pending_tenants"
}

export type MenuGroup = {
  label?: string
  items: MenuItem[]
}

// ═══════════════ ADMIN CÔNG TY (shell /admin — dùng lại cho SuperAdmin khi vào workspace) ═══════════════
export const companyAdminShellMenu: MenuGroup[] = [
  {
    items: [
      { label: "AI Command Center", icon: LayoutDashboard, href: "/admin" },
    ],
  },
  {
    label: "DỮ LIỆU",
    items: [
      { label: "Upload & Xử lý dữ liệu", icon: Upload, href: "/admin/data/upload" },
    ],
  },
  {
    label: "PHÂN TÍCH",
    items: [
      { label: "Phân tích doanh thu", icon: TrendingUp, href: "/admin/analytics/revenue" },
      { label: "Công nợ phải thu", icon: Wallet, href: "/admin/analytics/debt" },
      { label: "Rủi ro khách hàng", icon: AlertTriangle, href: "/admin/risk-customers" },
      { label: "Follow-up", icon: Target, href: "/admin/analytics/priority" },
      { label: "Phân khúc khách hàng", icon: Users, href: "/admin/analytics/segment" },
    ],
  },
  {
    label: "AI",
    items: [
      { label: "AI Copilot", icon: Bot, href: "/admin/ai/copilot" },
      { label: "Cảnh báo & khuyến nghị", icon: Bell, href: "/admin/ai/alerts", menuBadge: "alerts" },
      { label: "AI Timeline", icon: Clock, href: "/admin/ai/timeline", menuBadge: "timeline_open" },
      { label: "Simulation", icon: GitBranch, href: "/admin/ai/simulation" },
    ],
  },
  {
    label: "HÀNH ĐỘNG",
    items: [
      { label: "Danh sách việc cần làm", icon: CheckSquare, href: "/admin/actions/tasks", menuBadge: "tasks_open" },
      { label: "Gợi ý thu hồi", icon: Lightbulb, href: "/admin/actions/suggestions" },
    ],
  },
  {
    label: "QUẢN TRỊ",
    items: [
      { label: "Công ty khách hàng", icon: Building2, href: "/admin/companies" },
      { label: "Nhân viên", icon: UserCog, href: "/admin/users" },
      { label: "Phân quyền", icon: Shield, href: "/admin/permissions" },
      { label: "Cấu hình công ty", icon: Settings, href: "/admin/settings" },
    ],
  },
  {
    label: "CÁ NHÂN",
    items: [
      { label: "Thông tin cá nhân", icon: User, href: "/admin/profile" },
    ],
  },
]

/** Hồ sơ SuperAdmin: mở trong cổng Platform (không dùng shell tenant /admin). */
export const SA_PROFILE_HREF = "/platform/profile"

// ═══════════════ FIAM PLATFORM (Super Admin — /platform/*) ═══════════════
export const getPlatformMenu = (): MenuGroup[] => [
  {
    label: "HỆ THỐNG",
    items: [
      { label: "Tổng quan hệ thống", icon: LayoutDashboard, href: "/platform/overview" },
      { label: "AI Platform", icon: Bot, href: "/platform/ai" },
    ],
  },
  {
    label: "TENANT",
    items: [
      {
        label: "Công ty / Tenant",
        icon: Building2,
        href: "/platform/tenants",
        menuBadge: "platform_pending_tenants",
      },
      { label: "Admin công ty", icon: UserCog, href: "/platform/admins" },
    ],
  },
  {
    label: "PIPELINE & ETL",
    items: [
      { label: "Pipeline & dữ liệu", icon: GitBranch, href: "/platform/pipeline" },
    ],
  },
  {
    label: "GIÁM SÁT & KIỂM TOÁN",
    items: [
      { label: "Nhật ký hệ thống", icon: ScrollText, href: "/platform/audit" },
      { label: "Người dùng hệ thống", icon: Users, href: "/platform/system/users" },
      { label: "Phân quyền hub", icon: Shield, href: "/platform/system/permissions" },
    ],
  },
  {
    label: "CÀI ĐẶT",
    items: [
      { label: "Cấu hình hệ thống", icon: Wrench, href: "/platform/config/system" },
      { label: "Sao lưu dữ liệu", icon: Database, href: "/platform/config/backup" },
    ],
  },
  {
    label: "CÁ NHÂN",
    items: [{ label: "Thông tin cá nhân", icon: User, href: SA_PROFILE_HREF }],
  },
]

function withSuperAdminProfileHref(groups: MenuGroup[]): MenuGroup[] {
  return groups.map((g) => ({
    ...g,
    items: g.items.map((it) =>
      it.href === "/admin/profile" ? { ...it, href: SA_PROFILE_HREF } : it
    ),
  }))
}

/** SuperAdmin đang “vào workspace” tenant: menu giống Admin công ty + liên kết thoát. */
export function getSuperAdminTenantWorkspaceMenu(): MenuGroup[] {
  const exit = () => useSuperAdminWorkspaceStore.getState().exitWorkspace()
  return [
    {
      label: "SUPERADMIN — WORKSPACE",
      items: [
        {
          label: "← Thoát workspace tenant",
          icon: Building2,
          href: "/platform/tenants",
          onNavigate: exit,
        },
        {
          label: "Tổng quan platform",
          icon: LayoutDashboard,
          href: "/platform/overview",
        },
      ],
    },
    ...withSuperAdminProfileHref(companyAdminShellMenu),
  ]
}

// ═══════════════ KẾ TOÁN — 4 nhóm lớn (điều hướng rõ, không trộn cấp) ═══════════════
const accountantMenu: MenuGroup[] = [
  {
    items: [{ label: "Tổng quan", icon: LayoutGrid, href: "/admin/accounting" }],
  },
  {
  label: "CÔNG VIỆC",
  items: [
    {
      label: "Việc cần làm",
      icon: CheckSquare,
      href: "/admin/actions/tasks",
      menuBadge: "tasks_open",
    },
    {
      label: "Follow-up",
      icon: CalendarClock,
      href: "/admin/analytics/priority",
    },
    {
      label: "Lịch nhắc việc",
      icon: Clock,
      href: "/admin/ai/timeline",
      menuBadge: "timeline_open",
    },
  ],
},
  {
    label: "CÔNG NỢ & KHÁCH HÀNG",
    items: [
      { label: "Danh sách khách hàng", icon: Users, href: "/admin/accounting/receivables" },
      { label: "Công nợ phải thu", icon: Wallet, href: "/admin/analytics/debt" },
      { label: "Rủi ro khách hàng", icon: AlertTriangle, href: "/admin/risk-customers" },
    ],
  },
  {
    label: "AI HỖ TRỢ",
    items: [
      { label: "AI Copilot", icon: Bot, href: "/admin/ai/copilot" },
      { label: "Gợi ý ưu tiên", icon: Lightbulb, href: "/admin/actions/suggestions" },
      { label: "Cảnh báo & khuyến nghị", icon: Bell, href: "/admin/ai/alerts", menuBadge: "alerts" },
    ],
  },
  {
    label: "DỮ LIỆU",
    items: [
      { label: "Upload & Xử lý dữ liệu", icon: Upload, href: "/admin/data/upload" },
    ],
  },
  {
    label: "CÁ NHÂN",
    items: [{ label: "Thông tin cá nhân", icon: User, href: "/admin/profile" }],
  },
]

// ═══════════════ QUẢN LÝ (Manager) — tập trung vận hành, không CRUD nhân sự ═══════════════
const managerMenu: MenuGroup[] = [
  {
    items: [
      { label: "AI Command Center", icon: LayoutDashboard, href: "/admin" },
    ],
  },
  {
    label: "DỮ LIỆU",
    items: [
      { label: "Upload & Xử lý dữ liệu", icon: Upload, href: "/admin/data/upload" },
    ],
  },
  {
    label: "PHÂN TÍCH",
    items: [
      { label: "Phân tích doanh thu", icon: TrendingUp, href: "/admin/analytics/revenue" },
      { label: "Công nợ phải thu", icon: Wallet, href: "/admin/analytics/debt" },
      { label: "Rủi ro khách hàng", icon: AlertTriangle, href: "/admin/risk-customers" },
      { label: "Follow-up", icon: Target, href: "/admin/analytics/priority" },
      { label: "Phân khúc khách hàng", icon: Users, href: "/admin/analytics/segment" },
    ],
  },
  {
    label: "AI",
    items: [
      { label: "AI Copilot", icon: Bot, href: "/admin/ai/copilot" },
      { label: "Cảnh báo & khuyến nghị", icon: Bell, href: "/admin/ai/alerts", menuBadge: "alerts" },
      { label: "AI Timeline", icon: Clock, href: "/admin/ai/timeline", menuBadge: "timeline_open" },
      { label: "Simulation", icon: GitBranch, href: "/admin/ai/simulation" },
    ],
  },
  {
    label: "HÀNH ĐỘNG",
    items: [
      { label: "Danh sách việc cần làm", icon: CheckSquare, href: "/admin/actions/tasks", menuBadge: "tasks_open" },
      { label: "Gợi ý thu hồi", icon: Lightbulb, href: "/admin/actions/suggestions" },
    ],
  },
  {
    label: "CÔNG TY",
    items: [
      { label: "Cấu hình công ty", icon: Settings, href: "/admin/settings" },
    ],
  },
  {
    label: "CÁ NHÂN",
    items: [
      { label: "Thông tin cá nhân", icon: User, href: "/admin/profile" },
    ],
  },
]

/** Menu khi Super Admin vào /admin (chỉ demo mart, phân quyền tenant, hồ sơ) */
const superAdminTenantBridgeMenu: MenuGroup[] = [
  {
    label: "FIAM PLATFORM",
    items: [
      { label: "← Tổng quan platform", icon: LayoutDashboard, href: "/platform/overview" },
    ],
  },
  {
    label: "TENANT (HỖ TRỢ)",
    items: [
      { label: "Demo Command Center", icon: LayoutGrid, href: "/admin/workspace" },
      { label: "Phân quyền tenant…", icon: Shield, href: "/admin/permissions" },
      { label: "Thông tin cá nhân", icon: User, href: SA_PROFILE_HREF },
    ],
  },
]

// ═══════════════ MAIN EXPORT ═══════════════
export const getMenuByRole = (role: UserRole): MenuGroup[] => {
  switch (role) {
    case "SuperAdmin":
      return superAdminTenantBridgeMenu
    case "CompanyAdmin":
      return companyAdminShellMenu
    case "Accountant":
      return accountantMenu
    case "Manager":
      return managerMenu
    default:
      return []
  }
}