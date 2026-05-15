# FRONTEND_AUDIT.md

> Audit toàn bộ frontend React (fiam-frontend/) của FIAM.
> Dựa trên: codebase thực tế + ARCHITECTURE.md + BUSINESS_RULES.md + API_CONTRACTS.md
> Mục tiêu: liệt kê những gì còn thiếu, chưa hoàn chỉnh, inconsistent — và đề xuất roadmap hoàn thiện.

---

## Tóm tắt nhanh

| Hạng mục | Số lượng |
|---|---|
| Pages hiện có | 35+ |
| Components | 50+ |
| Services | 7 |
| Custom hook collections | 3 (`useDashboard` 31 hooks, `useSuperAdmin` 14 hooks, `useTenantStatus`) |
| Routes định nghĩa | ~100 |
| Flows **hoàn chỉnh** | ~60% |
| Flows **chưa hoàn chỉnh** | ~40% |

---

## 1. Inventory: Những gì đã có

### Auth Pages

| Page | Route | Status | Ghi chú |
|---|---|---|---|
| LoginPage | `/login` | ✅ Hoạt động | Placeholder "Quên mật khẩu?", hardcoded Google Client ID |
| RegisterPage | `/register` | ✅ Hoạt động | Microsoft OAuth stub không wired |
| AcceptInvitePage | `/accept-invite` | ✅ Hoạt động | Flow đầy đủ |
| PlatformLoginPage | `/platform/login` | ✅ Hoạt động | SuperAdmin handoff từ sessionStorage |

### Admin Pages (CompanyAdmin / Manager / Accountant)

| Page | Route | Status |
|---|---|---|
| DashboardHome → AdminDashboard | `/admin` | ✅ |
| RevenueAnalysisPage | `/admin/analytics/revenue` | ✅ |
| DebtAnalysisPage | `/admin/analytics/debt` | ✅ |
| PriorityAnalysisPage | `/admin/analytics/priority` | ✅ |
| SegmentAnalysisPage | `/admin/analytics/segment` | ✅ |
| RiskCustomersPage | `/admin/risk-customers` | ✅ |
| TasksFullPage | `/admin/actions/tasks` | ✅ |
| AlertsFullPage | `/admin/alerts` | ✅ |
| CopilotFullPage | `/admin/ai/copilot` | ✅ |
| MonitorInsightsPage | `/admin/ai/monitor` | ✅ |
| CombinedForecastPage | `/admin/ai/forecast` | ✅ |
| DataUploadPage | `/admin/data/upload` | ✅ |
| DataStatusPage | `/admin/data/status` | ✅ |
| AdminUsersPage | `/admin/users` | ✅ |
| AdminPermissionsPage | `/admin/permissions` | ✅ |
| AdminSettingsPage | `/admin/settings` | ✅ |
| ProfilePage | `/admin/profile` | ✅ |
| PrioritySuggestionsPage | `/admin/priority` | ✅ |
| ReminderCalendarPage | `/admin/calendar` | ✅ |
| InvitationsPanel | `/admin/invitations` | ✅ |
| CommandOverviewPage | `/admin/command` | ✅ |

### Accountant Pages

| Page | Route | Status |
|---|---|---|
| AccountantWorkspaceHome | `/admin/accounting` | ✅ |
| AccountantReceivablesPage | `/admin/accounting/receivables` | ✅ |
| AccountantCustomerCenterPage | `/admin/accounting/customers` | ✅ |
| AccountantAiHubPage | `/admin/accounting/ai-hub` | ✅ |
| AccountantOpsTimelinePage | `/admin/accounting/timeline` | ✅ |

### SuperAdmin Pages (Platform)

| Page | Route | Status |
|---|---|---|
| SuperAdminHomePage | `/platform/overview` | ✅ |
| SuperAdminTenantsPage | `/platform/tenants` | ✅ |
| SuperAdminTenantDetailPage | `/platform/tenants/:id` | ✅ |
| SuperAdminCreateTenantWizardPage | `/platform/tenants/create` | ✅ |
| SuperAdminCompanyAdminsPage | `/platform/company-admins` | ✅ |
| SuperAdminUsersPage | `/platform/users` | ✅ |
| SuperAdminAuditPage | `/platform/audit` | ✅ |
| SuperAdminPermissionsHubPage | `/platform/permissions` | ✅ |
| SuperAdminPlatformSettingsPage | `/platform/settings` | ✅ |
| SuperAdminSystemConfigPage | `/platform/system` | ✅ |
| SuperAdminBackupGuidePage | `/platform/backup` | ✅ |
| SuperAdminPipelinePage | `/platform/pipeline` | ✅ |
| SuperAdminUsagePage | `/platform/usage` | ✅ |

---

## 2. Pages còn thiếu

### 2.1 Auth & Account

| Page thiếu | Lý do cần | Priority |
|---|---|---|
| **Forgot Password** | "Quên mật khẩu?" là placeholder trong LoginPage — không có flow, không có endpoint | 🔴 HIGH |
| **Reset Password** | Không có route `/reset-password?token=` | 🔴 HIGH |
| **Email Verification** | Sau đăng ký, không có verify email flow | 🟡 MEDIUM |
| **Session Management** | `GET /api/me/sessions` + `POST /api/logout-others` đã có API, nhưng ProfilePage không có UI cho "đăng xuất các thiết bị khác" | 🟡 MEDIUM |
| **Change Password (dedicated)** | Chỉ có trong ProfilePage như 1 form nhỏ, không có flow riêng | 🟢 LOW |

### 2.2 CompanyAdmin flows thiếu

| Page thiếu | Lý do cần | Priority |
|---|---|---|
| **Onboarding Wizard** | Sau khi công ty được duyệt, không có hướng dẫn upload data lần đầu. User thấy empty state nhưng không biết làm gì | 🔴 HIGH |
| **Company Approval Pending Screen** | Sau đăng ký, user thấy "success" nhưng không có page theo dõi status duyệt. Phải login và... chờ email | 🟡 MEDIUM |
| **Invitation Preview** | Trước khi gửi invite, không có preview email sẽ gửi | 🟢 LOW |
| **Notification Preferences** | Không có page config thông báo (email alert, risk spike, ...) | 🟢 LOW |

### 2.3 Accountant flows thiếu

| Page thiếu | Lý do cần | Priority |
|---|---|---|
| **Payment Recording inline** | Trong AccountantReceivablesPage, để record payment phải navigate qua nhiều steps. Không có quick-action | 🟡 MEDIUM |
| **Bulk Task Completion** | Chỉ có thể complete 1 task tại một thời điểm, không có "select all + complete" | 🟡 MEDIUM |
| **Customer Communication Log** | Không có nơi ghi chú cuộc gọi / liên lạc với khách hàng (chỉ có activity timeline từ ML) | 🟡 MEDIUM |

### 2.4 SuperAdmin flows thiếu

| Page thiếu | Lý do cần | Priority |
|---|---|---|
| **Bulk Company Actions** | Approve/reject nhiều companies cùng lúc — phải xử lý từng cái | 🟡 MEDIUM |
| **Tenant Health Dashboard** | `SuperAdminSystemConfigPage` có health info nhưng không có real-time alerting khi tenant bị lỗi | 🟡 MEDIUM |
| **Global Search** | Không có search nhanh qua tất cả companies/users | 🟢 LOW |

---

## 3. Flows chưa hoàn chỉnh

### 3.1 Forgot Password — **Hoàn toàn thiếu**

```
Hiện tại:
  LoginPage → click "Quên mật khẩu?" → ...không có gì (placeholder link)

Cần có:
  LoginPage → click → ForgotPasswordPage
    → nhập email → POST /api/forgot-password
    → email với reset link
  ResetPasswordPage (route: /reset-password?token=)
    → nhập mật khẩu mới → POST /api/reset-password
    → redirect /login
```

**Backend endpoint chưa tồn tại** — cần cả backend + frontend.

---

### 3.2 Microsoft OAuth — **UI stub, chưa implement**

```
Hiện tại:
  RegisterPage + LoginPage → có nút "Đăng nhập với Microsoft"
  → click → không có action (UI-only)

Cần có:
  → MSAL integration hoặc OAuth redirect flow
  → POST /api/microsoft-login endpoint trên backend
```

---

### 3.3 Batch Email — **alert("will implement")**

```
File: FeaturePages.tsx
Hiện tại:
  "Gửi email hàng loạt" button → alert("will implement")

Cần có:
  → Chọn danh sách customers theo risk level
  → Preview email template
  → POST /api/dashboard/batch-email
  → Tracking sent/failed
```

---

### 3.4 Excel Export — **alert("will implement")**

```
File: FeaturePages.tsx
Hiện tại:
  "Xuất Excel" button → alert("will implement")

Đã có:
  GET /api/dashboard/export/summary?format=csv → blob download (CSV)

Cần làm:
  → Wire "Xuất Excel" button vào useExportSummaryCsv() hook (đã có trong useDashboard!)
  → Thêm format=xlsx nếu cần
  → Không cần backend mới, chỉ cần frontend wiring
```

---

### 3.5 Session Device Management — **API có, UI thiếu**

```
Đã có API:
  GET /api/me/sessions → danh sách sessions đang active
  POST /api/logout-others → revoke tất cả devices khác

Hiện tại:
  ProfilePage không hiển thị danh sách sessions
  Không có "đăng xuất khỏi tất cả thiết bị" button

Cần thêm vào ProfilePage:
  → Section "Thiết bị đang đăng nhập"
  → Danh sách sessions với is_current, expires_at
  → Button "Đăng xuất khỏi tất cả thiết bị khác"
```

---

### 3.6 Company Approval Status Polling — **flow bị đứt**

```
Flow hiện tại:
  RegisterPage submit → success screen → "Vui lòng chờ email xác nhận"
  User đóng tab và... chờ email

Vấn đề:
  Không có page để user check status pending/approved/rejected
  Sau khi login với role=NULL → không có UI guidance
  Nếu bị rejected → chỉ biết qua email, không thể xem lý do trong app

Cần thêm:
  PendingApprovalPage (route: /pending-approval)
    → Hiển thị status công ty (pending/approved/rejected)
    → Nếu rejected: hiển thị reason
    → Polling /api/companies?my=true mỗi 30s
```

---

### 3.7 First-time Data Onboarding — **empty state không có action**

```
Hiện tại:
  Tenant status = EMPTY → TenantActivationEmptyState component render
  Component hiển thị "Chưa có dữ liệu" nhưng không có clear CTA

Cần:
  OnboardingWizard (route: /admin/onboarding)
    Step 1: Upload sales file → category: "sales"
    Step 2: Upload payment file → category: "payment"
    Step 3: Upload master file (customers) → category: "master"
    Step 4: Run ETL → polling /api/data/jobs
    Step 5: Success → navigate /admin
```

---

## 4. UI Inconsistencies

### 4.1 API path mismatch: API_CONTRACTS vs actual services

| Endpoint trong API_CONTRACTS.md | Endpoint thực tế trong service | Vấn đề |
|---|---|---|
| `POST /api/me` (verify token) | `GET /api/me` trong auth.service.ts | API_CONTRACTS ghi sai — service dùng GET là đúng |
| `/api/companies/superadmin` | `/system/companies` trong systemAdmin.service.ts | Khác hoàn toàn — backend có 2 path song song? |
| `/api/users/superadmin` | `/system/users` trong systemAdmin.service.ts | Tương tự trên |
| `/api/audit` | `/system/audit-log` trong systemAdmin.service.ts | Backend route có thể đã rename |
| `/api/tenants/directory` | `/system/tenants-directory` | Khác |
| `/api/pipeline/jobs` | `/system/pipeline-jobs` | Khác |

> **Kết luận:** Backend có 2 endpoint systems — `/api/*` (documented) và `/system/*` (undocumented, newer). Frontend dùng `/system/*`. API_CONTRACTS.md cần update.

---

### 4.2 Fragmented state management

| State | Nơi lưu | Vẫn đề |
|---|---|---|
| Auth token + user | `authStore` (Zustand) + localStorage `fiam_token` | Consistent ✅ |
| SuperAdmin workspace | `superAdminWorkspaceStore` (Zustand) + localStorage | Consistent ✅ |
| Alert statuses | `lib/alertStatusStore.ts` (localStorage `fiam-alert-status-v1`) | **Không phải Zustand store** — pattern khác biệt |
| Google Auth handoff | sessionStorage (`__fiam_superadmin_handoff_v1`) | Temporary, xóa sau dùng |
| Dashboard year scope | `config/dashboardDataScope.ts` (env vars) | **Không reactive** — config tĩnh, không thể đổi runtime |

---

### 4.3 CSS approach inconsistent

| Page | CSS approach |
|---|---|
| LoginPage | `LoginPage.css` riêng biệt |
| RegisterPage | `RegisterPage.css` riêng biệt |
| PlatformLoginPage | `PlatformLoginPage.css` riêng biệt |
| SuperAdmin pages | `SuperAdmin*.css` riêng biệt |
| Admin/Dashboard pages | Tailwind inline (consistent với design system) |
| LandingPage | `LandingPage.css` riêng biệt |

> **Hậu quả:** Auth pages dùng CSS files riêng → khó maintain teal theme system-wide, không tận dụng Tailwind config.

---

### 4.4 Accountant có 2 entry points, behavior không rõ

```
menuConfig.ts:
  accountantMenu → home route: "/admin/accounting"

App.tsx + DashboardHome.tsx:
  Accountant role → redirect to "/admin/actions/tasks"

postLoginRedirect.ts:
  Accountant → "/admin/actions/tasks"
```

> **Vấn đề:** Sau login, Accountant vào `/admin/actions/tasks`. Nhưng menu config chỉ `/admin/accounting`. Khi Accountant click "Trang chủ" trong menu — về `/admin/accounting`, khác với trang đầu tiên sau login. Inconsistent mental model.

---

### 4.5 PlaceholderPage không rõ được dùng ở đâu

```
File: src/pages/common/PlaceholderPage.tsx
```

Không rõ route nào đang dùng PlaceholderPage. Nếu menu có link tới routes chưa implement, user sẽ thấy placeholder mà không có context.

---

### 4.6 Google Client ID hardcoded trong LoginPage

```typescript
// LoginPage.tsx
const CLIENT_ID = "123456789-xxxxx.apps.googleusercontent.com"  // hardcoded
```

Nên là `import.meta.env.VITE_GOOGLE_CLIENT_ID` và documented trong `.env.example`.

---

### 4.7 `POST /api/register` vs `POST /api/register-company`

```
API_CONTRACTS.md:  POST /api/register
RegisterPage.tsx:  POST /api/register-company
```

Hai endpoint khác nhau — RegisterPage gọi `/register-company` (multi-step company registration), nhưng API_CONTRACTS chỉ document `/register` đơn giản. Backend có thể có 2 endpoints khác nhau với payload khác nhau.

---

## 5. Components nên Reusable (hiện đang bị duplicate)

Các pattern này xuất hiện ở nhiều nơi nhưng chưa được extract thành shared component:

### 5.1 `<StatusBadge>` — cần unify

Hiện tại mỗi nơi tự render badge với màu khác nhau:

```typescript
// Cần 1 component duy nhất:
<StatusBadge variant="risk" value="HIGH" />      // → đỏ
<StatusBadge variant="risk" value="MEDIUM" />    // → vàng
<StatusBadge variant="risk" value="LOW" />       // → xanh
<StatusBadge variant="company" value="active" /> // → xanh
<StatusBadge variant="company" value="pending" />// → vàng
<StatusBadge variant="tenant" value="ACTIVE" />  // → xanh
<StatusBadge variant="user" value="inactive" />  // → xám
```

---

### 5.2 `<CurrencyDisplay>` — format VNĐ nhất quán

```typescript
// Hiện tại mỗi component tự format:
{(value / 1_000_000).toFixed(1)}M VNĐ  // không nhất quán

// Cần:
<CurrencyDisplay amount={1250000000} unit="triệu" />  // → "1.250 triệu VNĐ"
<CurrencyDisplay amount={1250000000} unit="tỷ" />     // → "1.25 tỷ VNĐ"
```

---

### 5.3 `<DataTable>` — bảng dữ liệu chuẩn

Nhiều trang có bảng (risk customers, employees, invitations, audit log, pipeline jobs) — mỗi nơi tự implement sort + pagination + empty state.

```typescript
// Cần:
<DataTable
  columns={columns}
  data={rows}
  pagination={{ page, total, perPage, onPageChange }}
  sortable
  emptyState={<EmptyState ... />}
  loading={isLoading}
/>
```

---

### 5.4 `<ConfirmDialog>` — dialog xác nhận

Delete employee, cancel invitation, reject company, disable user — tất cả cần confirm dialog nhưng hiện tại có thể dùng `window.confirm()` hoặc custom modal riêng.

```typescript
<ConfirmDialog
  open={open}
  title="Xác nhận xóa"
  description="Bạn có chắc chắn muốn xóa nhân viên này?"
  onConfirm={handleDelete}
  onCancel={() => setOpen(false)}
  variant="destructive"
/>
```

---

### 5.5 `<PageShell>` — wrapper nhất quán cho mọi page

Hiện có `ErpWorkbenchShell` nhưng không rõ tất cả pages dùng cùng 1 component hay không:

```typescript
<PageShell
  title="Quản lý nhân viên"
  subtitle="Mời và quản lý thành viên trong công ty"
  breadcrumbs={[{ label: "Admin", href: "/admin" }, { label: "Nhân viên" }]}
  actions={<Button>Mời nhân viên</Button>}
>
  {/* content */}
</PageShell>
```

---

### 5.6 `<EmptyState>` — trạng thái rỗng nhất quán

```typescript
<EmptyState
  icon={<Users />}
  title="Chưa có nhân viên"
  description="Mời nhân viên đầu tiên vào công ty"
  action={<Button>Mời ngay</Button>}
/>
```

---

### 5.7 `<RoleBadge>` — hiển thị role với màu

```typescript
<RoleBadge role="CompanyAdmin" />  // → "Quản trị viên"
<RoleBadge role="Accountant" />    // → "Kế toán"
<RoleBadge role="Manager" />       // → "Quản lý"
```

---

### 5.8 `<RelativeTime>` — thời gian tương đối

"5 phút trước", "2 ngày trước" — dùng ở nhiều nơi (tasks, alerts, timeline, invitations) nhưng có thể mỗi nơi format khác nhau.

---

## 6. Roadmap hoàn thiện Frontend

### Priority Matrix

```
P0 — Blocking (user không thể dùng được)
P1 — High (user bị mắc kẹt ở flow quan trọng)
P2 — Medium (UX kém nhưng có workaround)
P3 — Low (polish, consistency)
```

---

### Phase A — Fix Blocking Gaps (P0)

#### A1. Forgot Password end-to-end

**Scope Frontend:**
- Tạo `ForgotPasswordPage` (`/forgot-password`)
  - Form 1 field: email
  - POST `/api/forgot-password` (cần backend tạo endpoint này)
  - Success state: "Email đã gửi"
- Tạo `ResetPasswordPage` (`/reset-password?token=`)
  - Đọc `token` từ URL query
  - Form: mật khẩu mới + xác nhận
  - POST `/api/reset-password`
  - Success → redirect `/login`
- Update `LoginPage`: wire "Quên mật khẩu?" → `/forgot-password`
- Thêm route vào `App.tsx` (public, no auth)

**Scope Backend cần:** `POST /api/forgot-password`, `POST /api/reset-password`

---

#### A2. Wire "Xuất Excel/CSV" button (không cần backend mới)

**Scope Frontend:**
- `useExportSummaryCsv()` hook **đã có** trong `useDashboard.ts`
- Chỉ cần wire vào button trong `FeaturePages.tsx`
- Thay `alert("will implement")` bằng `exportCsv.mutate({ format: "csv", view: "full" })`

**Effort: 30 phút**

---

#### A3. Session Management trong ProfilePage

**Scope Frontend:**
- Thêm section "Thiết bị đang đăng nhập" trong `ProfilePage`
- Gọi `authService.listMySessions()` (đã có)
- Render danh sách sessions: `is_current`, `expires_at`, device count
- Button "Đăng xuất khỏi tất cả thiết bị khác" → `authService.logoutOtherSessions()`

**Effort: 2-3 giờ**

---

### Phase B — Complete Core Flows (P1)

#### B1. Onboarding Wizard cho CompanyAdmin mới

**Scope:**
- Tạo `OnboardingWizardPage` (`/admin/onboarding`)
- 4 steps: upload sales → upload payment → upload master → chờ ETL
- Mỗi step: drag & drop upload, progress indicator
- Step 4: polling `useTenantStatus()` đến khi status = `ACTIVE`
- Khi `ACTIVE`: confetti + "Xem dashboard" button

**Trigger:** Khi `tenantStatus.tenant_status === "EMPTY"` và user là CompanyAdmin → redirect `/admin/onboarding` thay vì `TenantActivationEmptyState`

---

#### B2. Company Approval Pending Screen

**Scope:**
- Sau đăng ký công ty, user có `role=NULL`
- Tạo `PendingApprovalPage` (`/pending-approval`)
  - Kiểm tra company status qua `GET /api/companies`
  - Render 3 states: pending / approved / rejected
  - Nếu rejected: hiển thị reason
  - Nếu pending: poll mỗi 30s
  - Nếu approved: thông báo + "Vào dashboard"
- Trong `App.tsx`: route guard cho role=NULL → redirect `/pending-approval`

---

#### B3. Accountant Home redirect nhất quán

**Vấn đề:** Accountant login → `/admin/actions/tasks` nhưng menu home → `/admin/accounting`

**Fix:**
- Option A: Đổi `postLoginRedirect.ts` Accountant → `/admin/accounting`
- Option B: Đổi `DashboardHome.tsx` redirect Accountant → `/admin/accounting`
- Chọn **Option B** vì `menuConfig.ts` coi `/admin/accounting` là home của Accountant

---

#### B4. Payment Recording trong AccountantReceivablesPage

**Scope:**
- Thêm "Quick Payment" button trên mỗi row trong receivables table
- `useCollectReceivablePayment()` mutation đã có
- Dialog nhỏ: nhập số tiền thu được, note
- Submit → invalidate cache → row cập nhật status

---

### Phase C — UX Polish (P2)

#### C1. Extract shared components

Theo thứ tự impact:

1. `<StatusBadge>` — dùng ở tất cả tables
2. `<DataTable>` — dùng ở 8+ pages
3. `<ConfirmDialog>` — dùng ở 6+ actions
4. `<CurrencyDisplay>` — dùng ở tất cả KPI/tables
5. `<EmptyState>` — dùng ở 10+ places
6. `<PageShell>` — unify layout wrapper

Tạo `src/components/shared/` và export từ index.

---

#### C2. Unify CSS approach

- Migrate auth pages (LoginPage, RegisterPage, PlatformLoginPage) từ CSS files → Tailwind
- Đặc biệt: `LoginPage.css` có animation robot mascot — giữ nguyên animation nhưng move vào Tailwind keyframes hoặc inline CSS trong component

---

#### C3. Move Google Client ID ra env

```typescript
// LoginPage.tsx — thay:
const CLIENT_ID = "123456789-xxxxx.apps.googleusercontent.com"

// Bằng:
const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID ?? ""

// Thêm vào .env.example:
VITE_GOOGLE_CLIENT_ID=your-google-client-id
```

---

#### C4. Fix alertStatusStore — đưa vào Zustand

```typescript
// Hiện tại: lib/alertStatusStore.ts (raw localStorage)
// Cần: stores/alertStatusStore.ts (Zustand với persist)

export const useAlertStatusStore = create<AlertStatusStore>()(
  persist((set, get) => ({
    statuses: {},
    setStatus: (id, status) => set(s => ({ statuses: { ...s.statuses, [id]: status } })),
  }), { name: "fiam-alert-status-v1" })
)
```

---

#### C5. SuperAdmin Bulk Actions

Trong `SuperAdminTenantsPage`:
- Checkbox per row + "Select all"
- Bulk approve / bulk reject button
- Confirmation dialog với danh sách companies

---

### Phase D — Feature Gaps (P2–P3)

#### D1. Batch Email to Risk Customers

```
/admin/actions/batch-email (mới)
  → Chọn customers theo filter (risk level, aging)
  → Preview email template
  → POST /api/dashboard/batch-email (cần backend)
  → Result: sent/failed count
```

---

#### D2. Customer Communication Log

```
Trong AccountantCustomerCenterPage:
  → Tab "Lịch sử liên lạc"
  → Add note: date, type (call/email/meeting), note text
  → POST /api/dashboard/customers/{id}/contact-log (cần backend)
  → Timeline hiển thị entries mới + AI timeline events
```

---

#### D3. Notification Center

```
/admin/notifications (mới)
  → Feed tất cả notifications (risk spike, task due, ETL complete)
  → Mark as read / mark all as read
  → Filter theo type
  → TopBar bell icon → badge count + dropdown → link full page
```

---

#### D4. Microsoft OAuth

```
Cần:
  → Tích hợp MSAL (@azure/msal-browser)
  → POST /api/microsoft-login (cần backend endpoint)
  → Wire nút "Đăng nhập với Microsoft" trong LoginPage + RegisterPage
```

---

## 7. Tóm tắt Roadmap theo Role

### SuperAdmin

| # | Tính năng | Status hiện tại | Phase |
|---|---|---|---|
| Tenant list + filter | ✅ Có | — |
| Approve/reject company | ✅ Có | — |
| Audit log | ✅ Có | — |
| Platform dashboard | ✅ Có | — |
| System health | ✅ Có | — |
| Pipeline monitoring | ✅ Có | — |
| Create tenant wizard | ✅ Có | — |
| Enter tenant workspace | ✅ Có | — |
| Bulk company actions | ❌ Thiếu | Phase C |
| Real-time platform alerts | ❌ Thiếu | Phase D |
| Global search | ❌ Thiếu | Phase D |

### CompanyAdmin

| # | Tính năng | Status hiện tại | Phase |
|---|---|---|---|
| Dashboard + analytics | ✅ Có | — |
| Employee management | ✅ Có | — |
| Invite + invitations | ✅ Có | — |
| Permissions matrix | ✅ Có | — |
| Company settings | ✅ Có | — |
| Data upload | ✅ Có | — |
| AI features | ✅ Có | — |
| Forgot password | ❌ Thiếu | Phase A |
| CSV export (wired) | 🔴 Bug (alert) | Phase A |
| Session management | ❌ Thiếu (API có) | Phase A |
| Onboarding wizard | ❌ Thiếu | Phase B |
| Approval pending screen | ❌ Thiếu | Phase B |
| Batch email | ❌ Thiếu | Phase D |
| Notification center | ❌ Thiếu | Phase D |

### Accountant

| # | Tính năng | Status hiện tại | Phase |
|---|---|---|---|
| Task management | ✅ Có | — |
| Receivables overview | ✅ Có | — |
| Customer center | ✅ Có | — |
| AI hub | ✅ Có | — |
| Operations timeline | ✅ Có | — |
| Home redirect nhất quán | 🟡 Inconsistent | Phase B |
| Quick payment inline | ❌ Thiếu | Phase B |
| Bulk task completion | ❌ Thiếu | Phase B |
| Customer communication log | ❌ Thiếu | Phase D |
| Forgot password | ❌ Thiếu | Phase A |

---

## 8. Quick Wins (< 1 ngày mỗi cái)

Những việc có thể làm ngay mà không cần backend mới:

| Item | Effort | Impact |
|---|---|---|
| Wire CSV export button | 30 phút | Unblocks CompanyAdmin export |
| Session management section trong ProfilePage | 3 giờ | Unblocks logout-others flow |
| Fix Accountant home redirect | 30 phút | Removes UX confusion |
| Move Google Client ID ra env | 15 phút | Security hygiene |
| Extract `<ConfirmDialog>` shared component | 2 giờ | 6 pages benefit |
| Extract `<StatusBadge>` shared component | 2 giờ | All tables benefit |
| Add `<EmptyState>` everywhere PlaceholderPage diễn ra | 1 giờ | Removes dead ends |

---

*Audit tại branch `cleanup`, commit `56c38d5` — 2026-05-12*
