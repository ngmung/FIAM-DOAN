# API Audit — Frontend Calls vs Backend Routes

> Audit ngày 2026-05-12. Không sửa code. Chỉ kiểm tra và ghi lại.
>
> **Axios base URL** = `/api` (Vite proxy → Flask). Mọi call frontend đều được prefix thêm `/api` trước khi gửi đến Flask.
>
> **Cột 3 "Backend có route?"**: so với `app/api/auth_api.py`, `app/api/dashboard_api.py` (prefix `/api/dashboard`), `app/api/upload_api.py` (prefix `/api/data`).
>
> **Ký hiệu**: ✅ Match | ⚠️ Khác biệt nhỏ | ❌ Không tồn tại | 📋 Chỉ trong API_CONTRACTS.md

---

## Tóm tắt nhanh

| Loại | Số lượng |
|------|----------|
| Tổng endpoint frontend gọi | 70 |
| Match hoàn toàn | 68 |
| Frontend gọi nhưng backend **không có route** | 1 (`/google-login`) |
| Backend có route nhưng frontend **không gọi** | 2 (`/data/jobs`, `/healthz`, `/readyz`) |
| API_CONTRACTS.md sai so với backend thật | 7 |

---

## Bảng chi tiết

### AUTH (`auth_api.py` — không có blueprint prefix)

| # | Frontend file | Endpoint frontend gọi | Backend có route? | Endpoint đúng trong backend | Nên sửa đâu? |
|---|---|---|---|---|---|
| 1 | `auth.service.ts` | `POST /api/login` | ✅ | `POST /api/login` | — Khớp hoàn toàn |
| 2 | `LoginPage.tsx`, `PlatformLoginPage.tsx` | `POST /api/login` | ✅ | `POST /api/login` | — Khớp; gọi trực tiếp thay vì qua service (minor code smell nhưng không sai) |
| 3 | `auth.service.ts` | `POST /api/logout` | ✅ | `POST /api/logout` | — |
| 4 | `auth.service.ts` | `GET /api/me` | ✅ | `GET /api/me` | — |
| 5 | `auth.service.ts` | `GET /api/me/sessions` | ✅ | `GET /api/me/sessions` | — |
| 6 | `auth.service.ts` | `POST /api/logout-others` | ✅ | `POST /api/logout-others` | — |
| 7 | `auth.service.ts` | `POST /api/invite` | ✅ | `POST /api/invite` | — |
| 8 | `RegisterPage.tsx` | `POST /api/register-company` | ✅ | `POST /api/register-company` | — Khớp. API_CONTRACTS.md sai (ghi `/api/register`) — **Update API_CONTRACTS.md** |
| 9 | `LoginPage.tsx`, `PlatformLoginPage.tsx` | `POST /api/google-login` | ❌ **Không tìm thấy** | _(Không có route)_ | **Sửa frontend**: xóa/disable nút Google login hoặc thêm route backend. Hiện tại click sẽ ra lỗi 404 |

### INVITATIONS (`auth_api.py`)

| # | Frontend file | Endpoint frontend gọi | Backend có route? | Endpoint đúng trong backend | Nên sửa đâu? |
|---|---|---|---|---|---|
| 10 | `employees.service.ts` | `GET /api/invitations` | ✅ | `GET /api/invitations` | — |
| 11 | `employees.service.ts` | `GET /api/invitations/accept-preview` | ✅ | `GET /api/invitations/accept-preview` | — |
| 12 | `employees.service.ts` | `POST /api/invitations/accept` | ✅ | `POST /api/invitations/accept` | — |
| 13 | `employees.service.ts` | `PATCH /api/invitations/{id}` | ✅ | `PATCH /api/invitations/<int:inv_id>` | — |
| 14 | `employees.service.ts` | `POST /api/invitations/{id}/resend` | ✅ | `POST /api/invitations/<int:inv_id>/resend` | — |
| 15 | `employees.service.ts` | `POST /api/invitations/{id}/cancel` | ✅ | `POST /api/invitations/<int:inv_id>/cancel` | — |
| 16 | `employees.service.ts` | `DELETE /api/invitations/{id}` | ✅ | `DELETE /api/invitations/<int:inv_id>` | — |

### COMPANY EMPLOYEES & PROFILE (`auth_api.py`)

| # | Frontend file | Endpoint frontend gọi | Backend có route? | Endpoint đúng trong backend | Nên sửa đâu? |
|---|---|---|---|---|---|
| 17 | `employees.service.ts` | `GET /api/company/employees` | ✅ | `GET /api/company/employees` | — |
| 18 | `employees.service.ts` | `PATCH /api/company/employees/{userId}` | ✅ | `PATCH /api/company/employees/<int:user_id>` | — |
| 19 | `employees.service.ts` | `DELETE /api/company/employees/{userId}` | ✅ | `DELETE /api/company/employees/<int:user_id>` | — |
| 20 | `companyAdmin.service.ts` | `GET /api/company/profile` | ✅ | `GET /api/company/profile` | — |
| 21 | `companyAdmin.service.ts` | `PATCH /api/company/profile` | ✅ | `PATCH /api/company/profile` | — |
| 22 | `companyAdmin.service.ts` | `GET /api/company/permissions` | ✅ | `GET /api/company/permissions` | API_CONTRACTS.md ghi sai là `GET /api/permissions` — **Update API_CONTRACTS.md** |
| 23 | `companyAdmin.service.ts` | `PUT /api/company/permissions` | ✅ | `PUT /api/company/permissions` | API_CONTRACTS.md ghi sai là `PATCH /api/permissions` — **Update API_CONTRACTS.md** |

### SYSTEM / SUPERADMIN (`auth_api.py` — prefix `/api/system`)

| # | Frontend file | Endpoint frontend gọi | Backend có route? | Endpoint đúng trong backend | Nên sửa đâu? |
|---|---|---|---|---|---|
| 24 | `systemAdmin.service.ts` | `GET /api/system/overview` | ✅ | `GET /api/system/overview` | API_CONTRACTS.md ghi sai là `/api/companies/superadmin` — **Update API_CONTRACTS.md** |
| 25 | `systemAdmin.service.ts` | `GET /api/system/companies` | ✅ | `GET /api/system/companies` | API_CONTRACTS.md ghi sai path — **Update API_CONTRACTS.md** |
| 26 | `systemAdmin.service.ts` | `GET /api/system/users` | ✅ | `GET /api/system/users` | API_CONTRACTS.md ghi sai path — **Update API_CONTRACTS.md** |
| 27 | `systemAdmin.service.ts` | `PATCH /api/system/companies/{id}` | ✅ | `PATCH /api/system/companies/<company_id>` | — |
| 28 | `systemAdmin.service.ts` | `GET /api/system/audit-log` | ✅ | `GET /api/system/audit-log` | API_CONTRACTS.md ghi sai là `GET /api/audit` — **Update API_CONTRACTS.md** |
| 29 | `systemAdmin.service.ts` | `GET /api/system/public-config` | ✅ | `GET /api/system/public-config` | — |
| 30 | `systemAdmin.service.ts` | `GET /api/system/control-panel` | ✅ | `GET /api/system/control-panel` | — |
| 31 | `systemAdmin.service.ts` | `GET /api/system/backup-dashboard` | ✅ | `GET /api/system/backup-dashboard` | — |
| 32 | `systemAdmin.service.ts` | `POST /api/system/backup-ops` | ✅ | `POST /api/system/backup-ops` | — |
| 33 | `systemAdmin.service.ts` | `POST /api/system/smtp-probe` | ✅ | `POST /api/system/smtp-probe` | — |
| 34 | `systemAdmin.service.ts` | `POST /api/system/platform-ops` | ✅ | `POST /api/system/platform-ops` | — |
| 35 | `systemAdmin.service.ts` | `GET /api/system/platform-dashboard` | ✅ | `GET /api/system/platform-dashboard` | — |
| 36 | `systemAdmin.service.ts` | `GET /api/system/tenants-directory` | ✅ | `GET /api/system/tenants-directory` | API_CONTRACTS.md ghi sai là `GET /api/tenants/directory` — **Update API_CONTRACTS.md** |
| 37 | `systemAdmin.service.ts` | `GET /api/system/company-admins` | ✅ | `GET /api/system/company-admins` | — |
| 38 | `systemAdmin.service.ts` | `GET /api/system/pipeline-jobs` | ✅ | `GET /api/system/pipeline-jobs` | API_CONTRACTS.md ghi sai là `GET /api/pipeline/jobs` — **Update API_CONTRACTS.md** |
| 39 | `systemAdmin.service.ts` | `GET /api/system/usage-snapshot` | ✅ | `GET /api/system/usage-snapshot` | — |
| 40 | `systemAdmin.service.ts` | `POST /api/system/bootstrap-tenant` | ✅ | `POST /api/system/bootstrap-tenant` | — |

### DATA / UPLOAD (`upload_api.py` — prefix `/api/data`)

| # | Frontend file | Endpoint frontend gọi | Backend có route? | Endpoint đúng trong backend | Nên sửa đâu? |
|---|---|---|---|---|---|
| 41 | `data.service.ts` | `POST /api/data/upload` | ✅ | `POST /api/data/upload` | — |
| 42 | `data.service.ts` | `POST /api/data/run-ingestion` | ✅ | `POST /api/data/run-ingestion` | API_CONTRACTS.md thiếu endpoint này — **Update API_CONTRACTS.md** |
| 43 | `data.service.ts` | `GET /api/data/mart-quality` | ✅ | `GET /api/data/mart-quality` | API_CONTRACTS.md thiếu endpoint này — **Update API_CONTRACTS.md** |
| — | _(không có)_ | — | — | `GET /api/data/jobs` | **Backend-only**: route tồn tại nhưng không có frontend service call tương ứng. Cần thêm vào `data.service.ts` nếu muốn hiển thị job history |

### DASHBOARD (`dashboard_api.py` — prefix `/api/dashboard`)

| # | Frontend file | Endpoint frontend gọi | Backend có route? | Endpoint đúng trong backend | Nên sửa đâu? |
|---|---|---|---|---|---|
| 44 | `dashboard.service.ts` | `GET /api/dashboard/mart-meta` | ✅ | `GET /api/dashboard/mart-meta` | — |
| 45 | `tenant.service.ts` | `GET /api/dashboard/tenant/status` | ✅ | `GET /api/dashboard/tenant/status` | — |
| 46 | `dashboard.service.ts` | `GET /api/dashboard/kpi` | ✅ | `GET /api/dashboard/kpi` | — |
| 47 | `dashboard.service.ts` | `GET /api/dashboard/debt-trend` | ✅ | `GET /api/dashboard/debt-trend` | — |
| 48 | `dashboard.service.ts` | `GET /api/dashboard/top-risk` | ✅ | `GET /api/dashboard/top-risk` | — |
| 49 | `dashboard.service.ts` | `GET /api/dashboard/debt-distribution` | ✅ | `GET /api/dashboard/debt-distribution` | — |
| 50 | `dashboard.service.ts` | `GET /api/dashboard/receivables-overview` | ✅ | `GET /api/dashboard/receivables-overview` | — |
| 51 | `dashboard.service.ts` | `GET /api/dashboard/alerts` | ✅ | `GET /api/dashboard/alerts` | — |
| 52 | `dashboard.service.ts` | `GET /api/dashboard/risk-customers` | ✅ | `GET /api/dashboard/risk-customers` | — |
| 53 | `dashboard.service.ts` | `GET /api/dashboard/customer-directory` | ✅ | `GET /api/dashboard/customer-directory` | — |
| 54 | `dashboard.service.ts` | `PATCH /api/dashboard/receivables/state` | ✅ | `PATCH /api/dashboard/receivables/state` | — |
| 55 | `dashboard.service.ts` | `POST /api/dashboard/receivables/collect` | ✅ | `POST /api/dashboard/receivables/collect` | — |
| 56 | `dashboard.service.ts` | `GET /api/dashboard/customers/{id}/payments` | ✅ | `GET /api/dashboard/customers/<customer_id>/payments` | — |
| 57 | `dashboard.service.ts` | `GET /api/dashboard/tasks` | ✅ | `GET /api/dashboard/tasks` | — |
| 58 | `dashboard.service.ts` | `PATCH /api/dashboard/tasks/state` | ✅ | `PATCH /api/dashboard/tasks/state` | — |
| 59 | `dashboard.service.ts` | `POST /api/dashboard/tasks/custom` | ✅ | `POST /api/dashboard/tasks/custom` | — |
| 60 | `dashboard.service.ts` | `POST /api/dashboard/tasks/recovery-batch` | ✅ | `POST /api/dashboard/tasks/recovery-batch` | — |
| 61 | `dashboard.service.ts` | `GET /api/dashboard/export/summary` | ✅ | `GET /api/dashboard/export/summary` | — |
| 62 | `dashboard.service.ts` | `POST /api/dashboard/ai-actions/log` | ✅ | `POST /api/dashboard/ai-actions/log` | — |
| 63 | `dashboard.service.ts` | `GET /api/dashboard/ai-actions/audit` | ✅ | `GET /api/dashboard/ai-actions/audit` | — |
| 64 | `dashboard.service.ts` | `GET /api/dashboard/ai-insight` | ✅ | `GET /api/dashboard/ai-insight` | — |
| 65 | `dashboard.service.ts` | `GET /api/dashboard/cashflow-forecast` | ✅ | `GET /api/dashboard/cashflow-forecast` | — |
| 66 | `dashboard.service.ts` | `POST /api/dashboard/copilot/ask` | ✅ | `POST /api/dashboard/copilot/ask` | — |
| 67 | `dashboard.service.ts` | `GET /api/dashboard/risk-explain` | ✅ | `GET /api/dashboard/risk-explain` | — |
| 68 | `dashboard.service.ts` | `POST /api/dashboard/simulation` | ✅ | `POST /api/dashboard/simulation` | — |
| 69 | `dashboard.service.ts` | `GET /api/dashboard/activity-timeline` | ✅ | `GET /api/dashboard/activity-timeline` | — |
| 70 | `dashboard.service.ts` | `GET /api/dashboard/reminder-calendar` | ✅ | `GET /api/dashboard/reminder-calendar` | — |
| 71 | `dashboard.service.ts` | `GET /api/dashboard/notifications` | ✅ | `GET /api/dashboard/notifications` | — |

---

## Vấn đề cần xử lý (ưu tiên)

### ❌ Nghiêm trọng — Frontend gọi endpoint không tồn tại

| # | Endpoint | File | Mô tả vấn đề | Hành động |
|---|---|---|---|---|
| 1 | `POST /api/google-login` | `LoginPage.tsx` (line 50), `PlatformLoginPage.tsx` (line 63) | Backend không có route này — click Google login sẽ ra 404/500. Không có handler trong `auth_api.py`. | **Sửa frontend**: Ẩn/xóa nút Google login hoặc thêm backend route nếu có kế hoạch OAuth |

### ⚠️ Trung bình — Backend có route nhưng frontend chưa dùng

| # | Endpoint | Vấn đề | Hành động |
|---|---|---|---|
| 2 | `GET /api/data/jobs` | Route tồn tại trong `upload_api.py` (line 562) nhưng `data.service.ts` không có hàm gọi. Dữ liệu job history không hiển thị ở DataStatusPage. | **Thêm vào frontend**: Thêm `getDataJobs()` vào `data.service.ts` + hiển thị ở `DataStatusPage` |

### 📋 Tài liệu — API_CONTRACTS.md sai so với backend thật (frontend đã đúng, chỉ docs sai)

| # | API_CONTRACTS.md ghi | Backend thật (và frontend dùng) | Hành động |
|---|---|---|---|
| 3 | `POST /api/register` | `POST /api/register-company` | **Update API_CONTRACTS.md** |
| 4 | `GET /api/permissions` | `GET /api/company/permissions` | **Update API_CONTRACTS.md** |
| 5 | `PATCH /api/permissions` | `PUT /api/company/permissions` | **Update API_CONTRACTS.md** |
| 6 | `GET /api/companies/superadmin` + `/api/users/superadmin` | `GET /api/system/companies` + `/api/system/users` | **Update API_CONTRACTS.md** — toàn bộ section SuperAdmin cần đổi prefix `/api/system/*` |
| 7 | `GET /api/audit` | `GET /api/system/audit-log` | **Update API_CONTRACTS.md** |
| 8 | `GET /api/tenants/directory` | `GET /api/system/tenants-directory` | **Update API_CONTRACTS.md** |
| 9 | `GET /api/pipeline/jobs` | `GET /api/system/pipeline-jobs` | **Update API_CONTRACTS.md** |
| 10 | (thiếu) | `POST /api/data/run-ingestion` | **Thêm vào API_CONTRACTS.md** |
| 11 | (thiếu) | `GET /api/data/mart-quality` | **Thêm vào API_CONTRACTS.md** |
| 12 | (thiếu) | `GET /api/data/jobs` | **Thêm vào API_CONTRACTS.md** |

---

## Ghi chú kiến trúc

1. **Frontend gọi trực tiếp thay qua service**: `LoginPage.tsx` và `PlatformLoginPage.tsx` gọi `apiClient.post('/login', ...)` trực tiếp thay vì dùng `authService.login()`. Không sai về endpoint nhưng tạo code duplication — nếu login API thay đổi phải sửa 3 chỗ.

2. **Axios interceptor SuperAdmin workspace**: `lib/axios.ts` tự động gắn `?company_id=` cho tất cả request khi user là SuperAdmin và đang ở trong workspace. Các route `/system/*`, `/login`, `/register`, `/invitations/accept`, `/me` bị exempt khỏi interceptor này — đúng thiết kế.

3. **Không có CSRF protection**: Token được lưu trong `localStorage` và gửi qua `Authorization: Bearer`. Nếu frontend phục vụ từ cùng origin với backend, `HttpOnly` cookie + CSRF token sẽ an toàn hơn.

4. **Session TTL mismatch**: `auth_api.py` set `expires_at = datetime.now() + timedelta(hours=8)` (line ~300) nhưng `API_CONTRACTS.md` ghi TTL là 24h — cần đồng bộ tài liệu.
