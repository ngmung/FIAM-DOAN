# BUSINESS_RULES.md

> Quy tắc nghiệp vụ của hệ thống FIAM — phản ánh logic đang được implement trong code.
> Nguồn: `app/services/`, `sql/fiam_schema_FULL.sql`, `src/gold/`, `src/modeling/`

---

## 1. Roles & Permissions (RBAC)

### Các roles hệ thống

| Role | Mô tả | Scope |
|---|---|---|
| `SuperAdmin` | Quản trị viên nền tảng | Toàn bộ hệ thống |
| `CompanyAdmin` | Quản trị viên công ty | 1 công ty cụ thể |
| `Manager` | Quản lý | 1 công ty, read + limited write |
| `Accountant` | Kế toán | 1 công ty, read + data upload |
| `NULL` | Mới đăng ký, chưa có quyền | Chỉ xem profile |

### Permission matrix mặc định

Lưu trong bảng `permissions` và được load bởi `permission_matrix_service.py`.

| Feature Key | SuperAdmin | CompanyAdmin | Manager | Accountant |
|---|---|---|---|---|
| `read_dashboard` | ✅ | ✅ | ✅ | ✅ |
| `read_risk` | ✅ | ✅ | ✅ | ✅ |
| `read_analytics` | ✅ | ✅ | ✅ | ✅ |
| `export_data` | ✅ | ✅ | ✅ | ❌ |
| `upload_data` | ✅ | ✅ | ❌ | ✅ |
| `edit_company` | ✅ | ✅ | ❌ | ❌ |
| `invite_users` | ✅ | ✅ | ❌ | ❌ |
| `manage_permissions` | ✅ | ✅ | ❌ | ❌ |
| `view_audit_log` | ✅ | ❌ | ❌ | ❌ |
| `approve_companies` | ✅ | ❌ | ❌ | ❌ |
| `manage_tenants` | ✅ | ❌ | ❌ | ❌ |
| `read_ai_insights` | ✅ | ✅ | ✅ | ❌ |
| `run_simulation` | ✅ | ✅ | ✅ | ❌ |
| `manage_tasks` | ✅ | ✅ | ✅ | ❌ |
| `edit_tasks` | ✅ | ✅ | ✅ | ❌ |

> Permission matrix có thể override per-company qua endpoint `PATCH /api/permissions` (SuperAdmin only).

---

## 2. Vòng đời tài khoản người dùng

### Đăng ký thông thường

```
POST /api/register
  → users.role = NULL
  → users.status = active
  → Chưa thuộc công ty nào
  → Không thể đăng nhập vào dashboard (no company context)
```

### Được mời vào công ty

```
CompanyAdmin gửi invite
  → invitations.status = pending
  → invitations.expires_at = NOW() + 72 giờ
  → Email gửi link: /accept-invite?token={uuid}

Invitee click link → POST /api/accept-invitation {token, password}
  → Nếu token hết hạn (> 72h): lỗi 400
  → Nếu token đã dùng (status != pending): lỗi 400
  → users tạo mới HOẶC link user hiện có
  → users.status = active
  → user_companies: gán company_id + role từ invitation
  → invitations.status = accepted
  → Email welcome gửi đến invitee
```

### Trạng thái user

| Status | Ý nghĩa |
|---|---|
| `active` | Có thể đăng nhập bình thường |
| `pending` | Đã đăng ký, chờ xác nhận (hiếm dùng) |
| `invited` | Đã gửi invite, chưa accept |
| `inactive` | Bị disable bởi CompanyAdmin |

---

## 3. Vòng đời công ty (Tenant)

### Đăng ký công ty

```
User đăng ký (status=active, role=NULL)
  → Tạo company profile
  → companies.status = pending
  → Chưa có workspace trên disk

SuperAdmin duyệt → PATCH /api/companies/{id}/status {status: approved}
  → companies.status = active
  → Owner user.role = CompanyAdmin
  → Email "company_approved" gửi đến owner
  → Workspace disk được tạo khi upload file đầu tiên

SuperAdmin từ chối → {status: rejected, reason: "..."}
  → companies.status = rejected
  → Email "company_rejected" với lý do gửi đến owner
```

### Trạng thái công ty

| Status | Ý nghĩa | Hành động tiếp |
|---|---|---|
| `pending` | Chờ SuperAdmin duyệt | SuperAdmin approve/reject |
| `active` | Hoạt động bình thường | Sử dụng platform |
| `inactive` | Tạm ngưng | SuperAdmin reactivate |
| `rejected` | Bị từ chối | Không thể dùng platform |

---

## 4. Vòng đời workspace dữ liệu (Tenant Lifecycle)

Được quản lý bởi `app/tenant_workspace.py` qua file `tenant_status.json`.

```
EMPTY
  ↓ (upload file đầu tiên)
UPLOADED
  ↓ (validate schema)
VALIDATED
  ↓ (ETL bắt đầu chạy)
PROCESSING
  ↓ (mart CSV được tạo thành công)
MART_READY
  ↓ (dashboard được kích hoạt)
ACTIVE
```

### Quy tắc chuyển trạng thái

- `EMPTY → UPLOADED`: khi có ít nhất 1 file trong `uploads/{sales|payment|master}/`
- `PROCESSING → UPLOADED`: nếu ETL dừng mà không tạo được mart (error recovery)
- `ANY → ACTIVE`: khi mart CSV tồn tại và size > 80 bytes
- `tenant_status` được **sync lại từ disk** mỗi khi gọi `sync_tenant_record_from_disk()` — không phải chỉ từ JSON

### File mart hợp lệ

Một trong các file sau phải tồn tại và size > 80 bytes:
- `data/companies/{id}/marts/risk_dashboard_table.csv`
- `data/companies/{id}/marts/main_dashboard_table.csv`
- `data/companies/{id}/marts/risk_dashboard_table_v2.csv`

---

## 5. Upload dữ liệu

### Các loại file được chấp nhận

| Category | Ý nghĩa | Tên file chuẩn (landing sync) |
|---|---|---|
| `sales` | Dữ liệu bán hàng / hóa đơn | `Ban_hang.xlsx` |
| `payment` | Dữ liệu thu tiền | `Thu_tien_gui.xlsx`, `Thu_tien_mat.xlsx` |
| `master` | Danh sách khách hàng | `Danh_sach_khach_hang.xlsx` |

### Giới hạn upload

- **Định dạng:** `.csv`, `.xlsx`, `.xls` only
- **Kích thước tối đa:** 20 MB per file
- **Encoding:** UTF-8 hoặc UTF-8-BOM (khuyến nghị)

### Sau khi upload

1. File lưu tại `uploads/{category}/`
2. Copy sang `landing/` với tên chuẩn (cho ETL pickup)
3. Gọi `excel_to_raw.py` → convert sang Parquet
4. Tenant status cập nhật thành `UPLOADED`
5. ETL job được tạo với status `queued`

---

## 6. Quy tắc tính rủi ro khách hàng

### Label high-risk (training)

```python
# src/gold/gold_features_from_invoices.py
label_high_risk = 1 IF:
    late_ratio > 0.30   # Tỷ lệ hóa đơn trễ hạn > 30%
    OR
    overdue_amount > total_invoiced * 0.20  # Công nợ quá hạn > 20% doanh thu
ELSE 0
```

### Risk score và level (serving)

```
risk_score_100 = risk_probability * 100 (làm tròn 0–100)

> 70  → HIGH   → "Liên hệ ngay để thu hồi công nợ"
40–70 → MEDIUM → "Theo dõi và liên hệ trong 7 ngày"
< 40  → LOW    → "Tiếp tục theo dõi"
```

### Features ML (12 features)

| Feature | Ý nghĩa | Window |
|---|---|---|
| `late_ratio_1m` | Tỷ lệ trễ hạn tháng gần nhất | 1 tháng |
| `late_ratio_3m` | Tỷ lệ trễ hạn trung bình | 3 tháng |
| `late_ratio_6m` | Tỷ lệ trễ hạn trung bình | 6 tháng |
| `late_ratio_12m` | Tỷ lệ trễ hạn trung bình | 12 tháng |
| `avg_delay_3m` | Số ngày trễ trung bình | 3 tháng |
| `avg_delay_6m` | Số ngày trễ trung bình | 6 tháng |
| `collection_ratio` | Tỷ lệ thu hồi (tháng hiện tại) | 1 tháng |
| `collection_ratio_3m` | Tỷ lệ thu hồi trung bình | 3 tháng |
| `overdue_amt_3m` | Tổng công nợ quá hạn | 3 tháng |
| `total_invoiced_3m` | Tổng doanh thu hóa đơn | 3 tháng |
| `trend_late_1m_vs_3m` | Momentum: `late_1m - late_3m` (+ = đang tệ hơn) | So sánh |
| `invoice_count` | Số hóa đơn trong kỳ | 1 tháng |

### Model selection

```
Đánh giá 3 models theo Val AUC (time-based split):
  1. Logistic Regression (baseline)
  2. Random Forest
  3. XGBoost ← được chọn nếu AUC ≥ 0.80

Split ratio: 70% train / 15% val / 15% test (theo thứ tự thời gian)
```

---

## 7. Quy tắc Silver layer (aggregation)

Tính toán cho mỗi `(customer_id, year_month)`:

| Metric | Công thức |
|---|---|
| `invoice_count` | COUNT(invoice_id) |
| `total_invoiced` | SUM(invoice_amount) |
| `total_paid` | SUM(paid_amount) |
| `overdue_amount` | SUM(invoice_amount) WHERE payment_status = 'overdue' |
| `late_count` | COUNT WHERE overdue_days > 30 |
| `avg_delay_days` | AVG(overdue_days) WHERE overdue_days > 0 |
| `late_ratio` | late_count / invoice_count |
| `collection_ratio` | total_paid / total_invoiced (0 nếu total_invoiced = 0) |

---

## 8. Quy tắc password

- **Độ dài tối thiểu:** 8 ký tự
- **Hash algorithm:** bcrypt với salt ngẫu nhiên
- **Backward compat:** plaintext cũ vẫn được so sánh trực tiếp
- **Auto-upgrade:** khi login thành công với plaintext → hash lại và update DB
- **Không enforce:** migration tự động chưa chạy định kỳ

---

## 9. Quy tắc session

- **TTL mặc định:** 24 giờ
- **Lưu trữ:** server-side trong `login_sessions` (không phải JWT)
- **Multi-device:** user có thể có nhiều session active đồng thời
- **Device management:** user có thể revoke tất cả session khác qua `POST /api/logout-others`
- **Cleanup:** session hết hạn vẫn tồn tại trong DB cho đến khi bị query (`WHERE expires_at > NOW()`)

---

## 10. Quy tắc company workspace mapping

```python
# Ưu tiên theo thứ tự:
1. COMPANY_FOLDER_MAP[company_id]  ← explicit override (ví dụ: demo accounts)
2. company_id chính nó             ← default cho tất cả công ty mới
3. TAX_CODE_TO_FOLDER[tax]         ← chỉ khi company_id rỗng (legacy/seed)
```

**Không** dùng MST để map workspace nếu đã có `company_id` — tránh collision giữa các công ty cùng MST.

---

## 11. Quy tắc audit log

Các sự kiện phải được ghi vào `audit_log`:

| Hành động | Actor | Ghi chú |
|---|---|---|
| Phê duyệt công ty | SuperAdmin | Ghi action + company detail |
| Từ chối công ty | SuperAdmin | Ghi action + reason |
| Thay đổi permissions | SuperAdmin | Ghi role + feature key + old/new value |
| Xem user list | SuperAdmin | Ghi action |
| Xem audit log | SuperAdmin | Ghi action (meta-audit) |

Chưa được audit (gap hiện tại):
- File upload
- ETL job start/complete/fail
- Dashboard access
- Task completion

---

## 12. Quy tắc email

| Trigger | Email | Recipient |
|---|---|---|
| Invite gửi | Invite link + token | Email được invite |
| Accept invite thành công | Welcome email | Invitee |
| Company approved | Approval notification | Company owner |
| Company rejected | Rejection + reason | Company owner |

- Email invite chứa link React: `/accept-invite?token={uuid}`
- Link hết hạn sau **72 giờ**
- Không có resend tự động — CompanyAdmin resend thủ công qua `PATCH /api/invitations/{id}`

---

*Phản ánh codebase tại commit `56c38d5` — 2026-05-12*
