# API_CONTRACTS.md

> Hợp đồng API của FIAM — request/response shapes lấy trực tiếp từ source code.
> Base URL: `http://localhost/api` (qua Nginx) hoặc `http://localhost:5000/api` (trực tiếp)
> Tất cả response đều là JSON. Authenticated endpoints yêu cầu header `Authorization: Bearer {token}`.

---

## Conventions

### Auth header

```http
Authorization: Bearer eyJhbGci...  (64-byte hex token)
```

### Response envelope

Mọi response thành công:
```json
{ "ok": true, ...data }
```

Mọi response lỗi:
```json
{ "ok": false, "message": "Mô tả lỗi" }
```

### HTTP status codes

| Code | Ý nghĩa |
|---|---|
| 200 | Thành công |
| 400 | Request không hợp lệ (thiếu field, sai format) |
| 401 | Chưa đăng nhập / token hết hạn |
| 403 | Không có quyền |
| 404 | Không tìm thấy resource |
| 413 | File quá lớn (upload) |
| 500 | Lỗi server nội bộ |

---

## Auth API (`auth_api.py`)

### `POST /api/login`

Đăng nhập. Hỗ trợ cả `application/json` và `application/x-www-form-urlencoded`.

**Request:**
```json
{
  "username": "string",
  "password": "string"
}
```

**Response 200:**
```json
{
  "ok": true,
  "token": "abc123...hex64...",
  "user": {
    "id": 1,
    "username": "admin",
    "full_name": "Nguyễn Văn A",
    "email": "admin@company.com",
    "role": "CompanyAdmin",
    "status": "active"
  },
  "company_id": "PB2025",
  "redirect_url": "/dashboard"
}
```

**Response 401:**
```json
{ "ok": false, "message": "Sai tên đăng nhập hoặc mật khẩu" }
```

---

### `POST /api/logout`

Đăng xuất — xóa session hiện tại. `@require_auth`

**Request:** (empty body)

**Response 200:**
```json
{ "ok": true, "message": "Đã đăng xuất" }
```

---

### `GET /api/me`

Lấy thông tin user hiện tại từ token. `@require_auth`

**Response 200:**
```json
{
  "ok": true,
  "user": {
    "id": 1,
    "username": "admin",
    "full_name": "Nguyễn Văn A",
    "email": "admin@company.com",
    "role": "CompanyAdmin",
    "status": "active"
  },
  "company_id": "PB2025"
}
```

---

### `GET /api/me/sessions`

Danh sách tất cả session đang active của user hiện tại. `@require_auth`

**Response 200:**
```json
{
  "ok": true,
  "sessions": [
    {
      "is_current": true,
      "expires_at": "2026-05-13T10:00:00+00:00",
      "created_at": "2026-05-12T10:00:00+00:00"
    },
    {
      "is_current": false,
      "expires_at": "2026-05-13T08:00:00+00:00",
      "created_at": "2026-05-12T08:00:00+00:00"
    }
  ]
}
```

---

### `POST /api/logout-others`

Revoke tất cả session khác (không phải session hiện tại). `@require_auth`

**Request:** (empty body)

**Response 200:**
```json
{ "ok": true, "removed": 2, "message": "Đã đăng xuất 2 thiết bị khác" }
```

---

### `POST /api/register-company`

Đăng ký tài khoản + tạo công ty mới. **Public endpoint.**

**Request:**
```json
{
  "username": "string",
  "password": "string (min 8 chars)",
  "full_name": "string",
  "email": "string",
  "company_name": "string",
  "company_tax": "string (optional)"
}
```

**Response 200:**
```json
{ "ok": true, "message": "Đăng ký thành công" }
```

**Response 400:**
```json
{ "ok": false, "message": "Username đã tồn tại" }
```

---

### `POST /api/invite`

Gửi invite email. `@require_auth` (CompanyAdmin hoặc SuperAdmin)

**Request:**
```json
{
  "email": "user@example.com",
  "full_name": "Nguyễn Thị B",
  "role": "Accountant",
  "company_id": "PB2025"
}
```
> `company_id` chỉ bắt buộc khi SuperAdmin gửi invite cho công ty cụ thể.

**Response 200:**
```json
{ "ok": true, "message": "Đã gửi lời mời đến user@example.com" }
```

---

### `GET /api/invitations`

Danh sách invitations của company. `@require_auth` (CompanyAdmin+)

**Response 200:**
```json
{
  "ok": true,
  "invitations": [
    {
      "id": 1,
      "email": "user@example.com",
      "full_name": "Nguyễn Thị B",
      "role": "Accountant",
      "status": "pending",
      "created_at": "2026-05-10T08:00:00",
      "expires_at": "2026-05-13T08:00:00"
    }
  ]
}
```

---

### `PATCH /api/invitations/{id}`

Resend hoặc cancel/delete invitation. `@require_auth` (CompanyAdmin+)

**Request:**
```json
{ "action": "resend" }
```
hoặc:
```json
{ "action": "cancel" }
```

**Response 200:**
```json
{ "ok": true, "message": "Đã gửi lại lời mời" }
```

---

### `POST /api/accept-invitation`

Chấp nhận lời mời. **Public endpoint** (xác thực qua token trong URL).

**Request:**
```json
{
  "token": "uuid-invite-token",
  "username": "newuser",
  "password": "securepassword"
}
```

**Response 200:**
```json
{ "ok": true, "message": "Tài khoản đã được tạo. Bạn có thể đăng nhập." }
```

**Response 400:**
```json
{ "ok": false, "message": "Lời mời đã hết hạn hoặc không hợp lệ" }
```

---

### `GET /api/companies`

Danh sách công ty của user. `@require_auth`

**Response 200:**
```json
{
  "ok": true,
  "companies": [
    {
      "id": "PB2025",
      "name": "Công ty TNHH Phương Bắc",
      "tax": "2301165009",
      "city": "Hà Nội",
      "industry": "Vật liệu xây dựng",
      "status": "active",
      "owner_user_id": 1
    }
  ]
}
```

---

### `PATCH /api/companies/{id}`

Cập nhật thông tin công ty. `@require_auth` (CompanyAdmin+)

**Request:**
```json
{
  "name": "Công ty mới",
  "city": "TP.HCM",
  "industry": "Thương mại"
}
```

**Response 200:**
```json
{ "ok": true, "message": "Đã cập nhật thông tin công ty" }
```

---

### `GET /api/company/permissions`

Lấy permission matrix cho company. `@require_auth` (CompanyAdmin+)

Query param: `?company_id=PB2025` — bắt buộc khi SuperAdmin gọi từ workspace.

**Response 200:**
```json
{
  "ok": true,
  "users": [
    { "id": "1", "name": "Nguyễn Văn A", "role": "Manager" }
  ],
  "grants": {
    "1": { "upload_data": true, "view_risk": true }
  }
}
```

---

### `PUT /api/company/permissions`

Lưu permission matrix. `@require_auth` (CompanyAdmin+)

Query param: `?company_id=PB2025` — bắt buộc khi SuperAdmin gọi từ workspace.

**Request:**
```json
{
  "grants": {
    "1": { "upload_data": true, "view_risk": false }
  }
}
```

**Response 200:**
```json
{ "ok": true, "message": "Đã lưu phân quyền" }
```

---

### SuperAdmin Endpoints (`/api/system/*`)

Tất cả yêu cầu role `SuperAdmin`. Prefix thực tế là `/api/system/`.

#### `GET /api/system/overview`

```json
{
  "ok": true,
  "data": {
    "companies": { "total": 5, "by_status": { "active": 3, "pending": 2 }, "pending_preview": [], "recent": [] },
    "users": { "total": 12, "by_role": { "CompanyAdmin": 5, "Accountant": 7 } }
  }
}
```

#### `GET /api/system/companies`

Query params: `?status=active&limit=50&offset=0`

```json
{
  "ok": true,
  "data": [
    {
      "id": "PB2025", "name": "Phương Bắc", "tax": "2301165009",
      "city": "Hà Nội", "industry": "Vật liệu xây dựng",
      "status": "active", "owner_user_id": 1,
      "approved_by": null, "approved_at": null, "created_at": "2026-01-01T00:00:00"
    }
  ]
}
```

#### `PATCH /api/system/companies/{company_id}`

```json
// Request:
{ "status": "approved" }
// hoặc:
{ "status": "rejected", "rejected_reason": "Thiếu thông tin MST hợp lệ" }

// Response:
{ "ok": true, "message": "Đã cập nhật trạng thái" }
```

#### `GET /api/system/users`

Query params: `?limit=50&offset=0`

```json
{
  "ok": true,
  "data": [
    {
      "id": 1, "username": "admin", "full_name": "Nguyễn Văn A",
      "email": "admin@co.vn", "role": "CompanyAdmin",
      "status": "active", "company_ids": "PB2025", "created_at": "2026-01-01T00:00:00"
    }
  ]
}
```

#### `GET /api/system/audit-log`

Query params: `?limit=100&offset=0`

```json
{
  "ok": true,
  "data": [
    {
      "id": 1, "username": "superadmin", "action": "approve_company",
      "detail": "Approved PB2025", "created_at": "2026-05-12T10:00:00",
      "event_category": "permission", "severity": "info", "result": "success"
    }
  ],
  "hint": null
}
```

#### `GET /api/system/tenants-directory`

```json
{
  "ok": true,
  "data": [
    {
      "company_id": "PB2025", "name": "Phương Bắc",
      "db_status": "active", "ui_status": "ACTIVE",
      "has_data": true, "mart_count": 1,
      "pipeline_ui_status": "success", "lifecycle_key": "ACTIVE"
    }
  ]
}
```

#### `GET /api/system/pipeline-jobs`

```json
{
  "ok": true,
  "data": [
    {
      "id": "etl_1234567890_PB2025", "tenant_id": "PB2025",
      "job_type": "ingestion", "data_kind": "sales",
      "status": "success", "current_step": "done",
      "progress_pct": 100, "started_at": "2026-05-12T09:00:00"
    }
  ]
}
```

#### `POST /api/system/bootstrap-tenant`

```json
// Request:
{
  "company_id": "NEW2026", "company_name": "Công ty mới",
  "tax_code": "0123456789", "industry": "Thương mại",
  "admin_username": "admin_new", "admin_password": "secret123",
  "admin_email": "admin@new.vn", "admin_full_name": "Nguyễn Văn B",
  "plan_code": "standard"
}

// Response:
{ "ok": true, "data": { "company_id": "NEW2026", "admin_user_id": 42 } }
```

Các endpoint system khác: `GET /api/system/public-config`, `GET /api/system/control-panel`, `GET /api/system/platform-dashboard`, `GET /api/system/backup-dashboard`, `POST /api/system/backup-ops`, `POST /api/system/smtp-probe`, `POST /api/system/platform-ops`, `GET /api/system/company-admins`, `GET /api/system/usage-snapshot` — tất cả trả `{ "ok": true, "data": {...} }`.

---

## Dashboard API (`dashboard_api.py`)

Tất cả endpoints yêu cầu `@require_auth`. Data được đọc từ mart CSV của tenant hiện tại.

### `GET /api/dashboard/mart-meta`

Metadata mart: thời gian cập nhật, số dòng.

```json
{
  "ok": true,
  "updated_at": "2026-05-12T08:00:00",
  "row_count": 1250,
  "source": "risk_dashboard_table_v2.csv"
}
```

---

### `GET /api/dashboard/kpi`

Các KPI tổng quan.

```json
{
  "ok": true,
  "kpi": {
    "total_customers": 350,
    "high_risk_count": 42,
    "total_overdue_vnd": 1250000000,
    "avg_collection_ratio": 0.78,
    "total_sales_vnd": 5600000000
  }
}
```

---

### `GET /api/dashboard/debt-trend`

Xu hướng công nợ theo tháng.

```json
{
  "ok": true,
  "trend": [
    { "month": "2025-11", "overdue_amount": 980000000, "total_invoiced": 4200000000 },
    { "month": "2025-12", "overdue_amount": 1100000000, "total_invoiced": 4500000000 }
  ]
}
```

---

### `GET /api/dashboard/risk-customers`

Query params: `?page=1&per_page=50&risk_level=HIGH&sort_by=risk_score`

```json
{
  "ok": true,
  "customers": [
    {
      "customer_id": "KH001",
      "customer_name": "Cty ABC",
      "risk_score_100": 85,
      "risk_level": "HIGH",
      "overdue_amount": 125000000,
      "action_suggestion": "Liên hệ ngay để thu hồi công nợ",
      "last_payment_date": "2025-10-15"
    }
  ],
  "total": 42,
  "page": 1
}
```

---

### `GET /api/dashboard/top-risks`

Top 10 khách hàng rủi ro cao nhất.

```json
{
  "ok": true,
  "top_risks": [
    {
      "customer_id": "KH001",
      "customer_name": "Cty ABC",
      "risk_score_100": 92,
      "overdue_amount": 280000000
    }
  ]
}
```

---

### `GET /api/dashboard/distribution`

Phân bổ risk level.

```json
{
  "ok": true,
  "distribution": {
    "HIGH": 42,
    "MEDIUM": 118,
    "LOW": 190
  }
}
```

---

### `GET /api/dashboard/alerts`

Cảnh báo hệ thống cho tenant.

```json
{
  "ok": true,
  "alerts": [
    {
      "id": "alert_001",
      "type": "high_risk_spike",
      "message": "15 khách hàng mới vào nhóm HIGH RISK trong tháng này",
      "severity": "warning",
      "created_at": "2026-05-12T08:00:00"
    }
  ]
}
```

---

### `GET /api/dashboard/tasks`

Danh sách tasks (thu hồi công nợ).

```json
{
  "ok": true,
  "tasks": [
    {
      "id": 1,
      "customer_id": "KH001",
      "customer_name": "Cty ABC",
      "assignee": "Nguyễn Văn A",
      "description": "Gọi điện nhắc nợ tháng 11",
      "status": "pending",
      "due_date": "2026-05-20",
      "created_at": "2026-05-12T10:00:00"
    }
  ]
}
```

---

### `PATCH /api/dashboard/tasks/{id}`

Cập nhật task.

**Request:**
```json
{ "status": "completed" }
```

**Response 200:**
```json
{ "ok": true, "message": "Đã cập nhật task" }
```

---

### `GET /api/dashboard/ai-insights`

AI-generated insights cho dashboard.

```json
{
  "ok": true,
  "insights": [
    {
      "type": "trend",
      "title": "Xu hướng rủi ro tăng",
      "body": "late_ratio trung bình tăng 8% so với tháng trước. Cần chú ý 15 khách hàng nhóm B.",
      "generated_at": "2026-05-12T08:00:00"
    }
  ]
}
```

---

### `GET /api/dashboard/cashflow-forecast`

Dự báo dòng tiền 6 tháng tới.

```json
{
  "ok": true,
  "forecast": [
    { "month": "2026-06", "predicted_collection": 3200000000, "predicted_invoiced": 4100000000 },
    { "month": "2026-07", "predicted_collection": 3400000000, "predicted_invoiced": 4300000000 }
  ],
  "model": "forecast_v1",
  "confidence": 0.82
}
```

---

### `GET /api/dashboard/risk-explain/{customer_id}`

SHAP explanation cho 1 khách hàng.

```json
{
  "ok": true,
  "customer_id": "KH001",
  "risk_score_100": 85,
  "explanation": [
    { "feature": "late_ratio_3m", "shap_value": 0.42, "actual_value": 0.65 },
    { "feature": "avg_delay_3m", "shap_value": 0.28, "actual_value": 45.2 },
    { "feature": "trend_late_1m_vs_3m", "shap_value": 0.15, "actual_value": 0.12 }
  ]
}
```

---

### `POST /api/dashboard/simulate`

Scenario analysis (DSO, collection rate).

**Request:**
```json
{
  "dso_change_days": -10,
  "collection_rate_change": 0.05
}
```

**Response 200:**
```json
{
  "ok": true,
  "current": {
    "high_risk_count": 42,
    "overdue_total": 1250000000
  },
  "simulated": {
    "high_risk_count": 28,
    "overdue_total": 890000000,
    "improvement_pct": 28.8
  }
}
```

---

### `GET /api/dashboard/timeline/{customer_id}`

Timeline hoạt động của 1 khách hàng.

```json
{
  "ok": true,
  "customer_id": "KH001",
  "timeline": [
    {
      "date": "2026-04-15",
      "event_type": "payment",
      "description": "Thanh toán 50,000,000 VNĐ",
      "amount": 50000000
    },
    {
      "date": "2026-03-01",
      "event_type": "invoice",
      "description": "Hóa đơn HD2026-0301",
      "amount": 80000000
    }
  ]
}
```

---

### `GET /api/dashboard/customer-directory`

Danh sách toàn bộ khách hàng của công ty.

```json
{
  "ok": true,
  "customers": [
    {
      "customer_id": "KH001",
      "customer_name": "Cty ABC",
      "risk_level": "HIGH",
      "total_overdue": 125000000,
      "last_contact": "2026-05-01"
    }
  ],
  "total": 350
}
```

---

### `GET /api/dashboard/customers/{id}/payments`

Lịch sử thanh toán của 1 khách hàng.

```json
{
  "ok": true,
  "customer_id": "KH001",
  "payments": [
    {
      "date": "2026-04-15",
      "amount": 50000000,
      "method": "bank_transfer",
      "note": "TT hóa đơn tháng 3"
    }
  ]
}
```

---

## Upload & ETL API (`upload_api.py`)

### `POST /api/data/upload`

Upload file dữ liệu. `@require_auth` — `Content-Type: multipart/form-data`

**Request:**
```
file: <binary>
category: "sales" | "payment" | "master"
```

Giới hạn: 20 MB, chỉ `.csv`, `.xlsx`, `.xls`

**Response 200:**
```json
{
  "ok": true,
  "message": "Đã tải lên thành công",
  "saved": [
    {
      "name": "Ban_hang.xlsx",
      "stored_as": "ban_hang_20260512_100000.xlsx",
      "path": "data/companies/PB2025/uploads/sales/ban_hang_20260512_100000.xlsx",
      "bytes": 1048576
    }
  ],
  "category": "sales",
  "apply_mart": {
    "ok": true,
    "message": "Mart đã được cập nhật",
    "quality_report": {
      "ok": true,
      "score": 0.92,
      "rows": 1250,
      "issues": [],
      "metrics": { "completeness": 0.98, "risk_coverage": 0.95 }
    }
  }
}
```

**Response 400:**
```json
{ "ok": false, "message": "Định dạng file không được hỗ trợ. Chỉ chấp nhận .csv, .xlsx, .xls" }
```

**Response 413:**
```json
{ "ok": false, "message": "File quá lớn. Tối đa 20 MB" }
```

---

### `GET /api/data/mart-quality`

Báo cáo chất lượng mart của tenant hiện tại. `@require_auth`

```json
{
  "ok": true,
  "data": {
    "ok": true,
    "score": 92,
    "rows": 1250,
    "source": "risk_dashboard_table.csv",
    "checked_at": "2026-05-12T09:00:00",
    "issues": [],
    "metrics": {
      "duplicate_customer_month": 0,
      "total_sales_null_rate_pct": 0.0,
      "risk_score_out_of_range": 0
    }
  }
}
```

---

### `POST /api/data/run-ingestion`

Chạy pipeline Excel → raw → mart. `@require_auth` (CompanyAdmin hoặc SuperAdmin)

Query param: `?company_id=PB2025` — bắt buộc khi SuperAdmin chạy cho tenant cụ thể.

**Response 200:**
```json
{
  "ok": true,
  "job_id": "etl_1234567890_PB2025",
  "sync": { "landing_dir": "data/landing", "copied": [] },
  "returncode": 0,
  "stdout": "...",
  "stderr": "",
  "mart": { "ok": true, "returncode": 0 }
}
```

**Response 500** (ETL thất bại):
```json
{ "ok": false, "returncode": 1, "stderr": "KeyError: 'customer_id'..." }
```

---

### `GET /api/data/jobs`

Danh sách ETL jobs của tenant. `@require_auth`
SuperAdmin thấy tất cả jobs; các role khác chỉ thấy jobs của company mình.
Trả tối đa 100 jobs gần nhất (đảo ngược theo thời gian).

```json
{
  "ok": true,
  "data": [
    {
      "job_id": "etl_1234567890_PB2025",
      "company_id": "PB2025",
      "status": "success",
      "created_at": "2026-05-12T09:00:00",
      "updated_at": "2026-05-12T09:02:30",
      "progress": { "step": "done", "pct": 100 }
    }
  ]
}
```

Job statuses: `queued` | `running` | `success` | `failed`

---

### `GET /api/data/jobs/{id}` _(chưa implement)_

> **Lưu ý**: Route này chưa có trong backend — sẽ trả 404. Dự kiến implement ở milestone tiếp theo.

---

### `POST /api/data/jobs/{id}/cancel` _(chưa implement)_

> **Lưu ý**: Route này chưa có trong backend — sẽ trả 404. Dự kiến implement ở milestone tiếp theo.

---

## Health Endpoints

### `GET /healthz`

Liveness probe — luôn 200.

```json
{ "status": "ok" }
```

### `GET /readyz`

Readiness probe — kiểm tra DB connection.

```json
{ "status": "ok", "db": "connected" }
```

Nếu DB không kết nối được:

```
HTTP 503
{ "status": "unavailable", "db": "unreachable" }
```

---

## Frontend API Client Notes

File: `fiam-frontend/src/lib/axios.ts`

```typescript
// Base URL: /api (proxied qua Vite dev server hoặc Nginx)
// Token injection: mọi request tự động thêm Authorization header từ authStore
// 401 handling: tự động logout() + redirect về /login
// SuperAdmin scope: tự động thêm X-Company-Id header nếu selectedCompanyId có giá trị
```

---

*Phản ánh codebase tại commit `56c38d5` — 2026-05-12*
