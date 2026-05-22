# PROJECT_RULES.md

> Quy tắc kỹ thuật của project FIAM — áp dụng cho toàn bộ codebase.
> Không phải aspirational; đây là những quy tắc đang được thực thi hoặc cần được thực thi trong code hiện tại.

---

## 1. Cấu trúc thư mục & phân tầng

### Backend (`app/`)

```
app/
├── api/          ← Flask Blueprints ONLY — không chứa business logic
├── services/     ← Toàn bộ business logic — không import trực tiếp từ api/
├── core/         ← Legacy Streamlit auth duplicate (archive compat) — không phải Flask runtime
├── main.py       ← Entrypoint duy nhất, chỉ chứa boot + guard
└── auth.py, utils.py, routes.py, data_scope.py, registration_requests.py
                  ← Legacy Streamlit helpers — KHÔNG import từ Flask API runtime
```

**Primary UI:** React SPA tại `fiam-frontend/` — production (Docker/nginx) và local dev (`npm run dev`).

**Legacy UI (optional, reference only):** Streamlit archived tại `archive/legacy_streamlit/`. Chạy local:
`pip install -r requirements.legacy-streamlit.txt` rồi `make dashboard`. Không có trong Docker/API runtime.

**Quy tắc phân tầng nghiêm ngặt:**
- `api/` chỉ được gọi `services/` — không viết SQL trực tiếp trong route handler
- `services/` gọi `db_service.get_db_connection()` — không import Flask context (`g`, `request`)
- `company_paths.py` và `tenant_workspace.py` là dependency chia sẻ — import thoải mái từ bất kỳ đâu

### Pipeline (`src/`)

```
src/
├── ingestion/    ← Đọc file thô, write Parquet
├── bronze/       ← Validate + partition, không transform nặng
├── silver/       ← Aggregate theo customer × month
├── gold/         ← Window features cho ML
├── modeling/     ← Train model, không serve
├── marts/        ← Export CSV phục vụ dashboard API
└── common/       ← SparkSession factory — dùng chung
```

**Luồng một chiều, không reverse:** ingestion → bronze → silver → gold → modeling → marts

### Frontend (`fiam-frontend/src/`) — PRIMARY UI

```
src/
├── pages/        ← Route-level components, không chứa business logic
├── stores/       ← Zustand stores (state global duy nhất)
├── services/     ← Axios API wrappers — không gọi apiClient trực tiếp từ pages
├── components/   ← Reusable UI components
├── lib/          ← axios.ts, utilities — không đặt business logic ở đây
└── App.tsx       ← Route definitions — lazy-load tất cả pages
```

Mọi tính năng UI mới chỉ thêm vào `fiam-frontend/` — không thêm Streamlit pages.

### Legacy Streamlit archive (`archive/legacy_streamlit/`)

```
archive/legacy_streamlit/
├── streamlit_app.py   ← Entry: make dashboard
└── pages/             ← p01–p07 analytics, admin, superadmin (reference only)
```

- Không thêm business logic mới vào archive hoặc legacy helpers trong `app/`
- Archive import legacy modules từ `app/` — Flask runtime không load các module đó

---

## 2. Quy tắc đặt tên

### Python

| Loại | Convention | Ví dụ |
|---|---|---|
| Module | `snake_case.py` | `db_service.py`, `risk_ml_inference.py` |
| Class | `PascalCase` | `TenantRecord` |
| Function | `snake_case` | `get_company_dir()`, `verify_password()` |
| Constant | `SCREAMING_SNAKE_CASE` | `VALID_TENANT_STATUSES`, `MAX_UPLOAD_BYTES` |
| Private helper | `_snake_case` | `_mapped_folder_for_company_id()`, `_utc_now_iso()` |
| Env var | `SCREAMING_SNAKE_CASE` | `DB_HOST`, `JWT_SECRET` |

### TypeScript / React

| Loại | Convention | Ví dụ |
|---|---|---|
| Component | `PascalCase.tsx` | `LoginPage.tsx`, `DashboardHome.tsx` |
| Service | `camelCase.service.ts` | `auth.service.ts` |
| Store | `camelCase + Store` | `authStore.ts` |
| Type/Interface | `PascalCase` | `LoginPayload`, `UploadResponse` |
| Hook | `useCamelCase` | `useAuth`, `useDashboard` |
| Constant | `SCREAMING_SNAKE_CASE` | `API_BASE_URL` |

### Database

| Loại | Convention | Ví dụ |
|---|---|---|
| Table | `snake_case` plural | `login_sessions`, `user_companies` |
| Column | `snake_case` | `company_id`, `expires_at`, `full_name` |
| Primary key | `id` (INT AUTO_INCREMENT) | — |
| Foreign key | `{table_singular}_id` | `user_id`, `company_id` |
| Timestamp | `created_at`, `updated_at`, `expires_at` | — |
| Status enum | `snake_case` lowercase string | `active`, `pending`, `mart_ready` |

### Files & Folders

| Loại | Convention | Ví dụ |
|---|---|---|
| Streamlit page (archive) | `p{NN}_{ten_viet}.py` under `archive/legacy_streamlit/pages/` | `p01_tong_quan.py`, `p03_rui_ro.py` |
| Mart CSV | `{name}_v{N}.csv` | `risk_dashboard_table_v2.csv` |
| Tenant folder | `data/companies/{company_id}/` | `data/companies/PB2025/` |
| Model file | `{name}_best.pkl` | `risk_model_best.pkl` |

---

## 3. Quy tắc environment & cấu hình

### Env vars bắt buộc (kiểm tra khi boot)

```python
# Được validate bởi app/main.py khi khởi động:
DB_HOST, DB_USER, DB_PASSWORD, DB_NAME
JWT_SECRET, SESSION_SECRET
SMTP_HOST, SMTP_USER, SMTP_PASSWORD
```

Nếu thiếu → `RuntimeError` ngay lúc boot, không để crash sau này.

### Env vars tùy chọn với default

| Var | Default | Ý nghĩa |
|---|---|---|
| `DB_PORT` | `3306` | MySQL port |
| `API_HOST` | `0.0.0.0` | Flask bind host |
| `API_PORT` | `5000` | Flask bind port |
| `API_DEBUG` | `false` | Debug mode (cấm `true` khi production) |
| `FIAM_ENV` | `development` | Environment name |
| `GUNICORN_WORKERS` | `2` | Worker processes |
| `FRONTEND_URL` | `http://localhost:5173` | React app URL (login redirects, invitation links) |
| `LEGACY_STREAMLIT_ENABLED` | `false` | Gate trong `archive/legacy_streamlit/streamlit_app.py` — chỉ dùng khi `make dashboard` |

### Guard production

```python
# app/main.py — không bao giờ bỏ rule này:
if FIAM_ENV in ("prod", "production") and API_DEBUG == true:
    raise RuntimeError("API_DEBUG must be false in production")
```

---

## 4. Quy tắc authentication & session

- Token là **64-byte hex** random (`os.urandom(32).hex()`)
- Token lưu trong bảng `login_sessions`, **không dùng JWT**
- Token expire sau **24 giờ** (mặc định, config qua `SESSION_TTL_HOURS`)
- Backend: mọi protected route dùng decorator `@require_auth` từ `app/core/auth.py`
- Frontend: mọi request dùng `Authorization: Bearer {token}` qua Axios interceptor trong `lib/axios.ts`
- Token lưu ở `localStorage` key `fiam_token` — không dùng cookie
- Khi 401 trả về từ API → authStore tự động `logout()` + redirect về `/login`

### SuperAdmin scope

- SuperAdmin truyền `company_id` qua header `X-Company-Id` hoặc query param `?company_id=`
- `lib/axios.ts` tự động append nếu `authStore.selectedCompanyId` có giá trị

---

## 5. Quy tắc database

- Dùng `mysql.connector` với **parameterized queries** — không bao giờ f-string/format SQL
- Mỗi route mở connection riêng, đóng trong `finally` — không dùng connection pool tầng app
- `company_id` là `VARCHAR(20)` trong DB — so sánh cần `COLLATE utf8mb4_unicode_ci` (xem `workspace_company_resolve.py`)
- Không dùng ORM (không SQLAlchemy, không Django ORM)
- Audit log: mọi thao tác SuperAdmin phải ghi vào `audit_log` qua `system_admin_service.append_audit_event()`

---

## 6. Quy tắc password

```python
# ĐÚNG:
hash_password("plain") → bcrypt hash
verify_password("plain", stored) → True/False (backward-compat với plaintext)

# SẴN SÁN NÂNG CẤP:
# Nếu stored không phải bcrypt → trả True nếu khớp AND gọi hash_password() để upgrade
# Điều này được làm ngay trong route /api/login (auth_api.py)

# CHUẨN:
# Password tối thiểu 8 ký tự (enforced trong hash_password())
```

---

## 7. Quy tắc multi-tenant workspace

- Mỗi company có folder riêng tại `data/companies/{company_id}/`
- Mapping `company_id → folder name` qua `company_paths.resolve_disk_folder()`
- Luôn dùng `get_company_dir(company_id)`, `get_marts_dir(company_id)` — không hardcode path
- `COMPANY_FOLDER_MAP` chỉ cho override đặc biệt (demo, seed data)
- Công ty mới → folder mặc định = `company_id` (không cần thêm vào map)
- Tenant lifecycle qua `tenant_workspace.py` — không tự sửa `tenant_status.json` thủ công

---

## 8. Quy tắc Spark pipeline

- Mỗi script Spark là **independent** — không import nhau
- Dùng `src/common/spark_session.get_spark_session(app_name)` — không tạo SparkSession riêng
- Spark chạy **local mode** — không cluster, không YARN
- Output luôn dùng `mode="overwrite"` — idempotent
- Filter null trước window function (tránh propagate null)
- `sys.stdout.reconfigure(encoding="utf-8")` ở đầu mỗi script Spark (Windows compat)

---

## 9. Quy tắc file upload

```python
ALLOWED_EXT = {".csv", ".xlsx", ".xls"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024   # 20 MB
CATEGORY_FOLDER = frozenset({"sales", "payment", "master"})
```

- Category phải là một trong `{sales, payment, master}`
- File lưu tại `data/companies/{id}/uploads/{category}/`
- Sau upload phải gọi `bump_after_upload(company_id)` để cập nhật tenant status
- Filename được sanitize bởi `werkzeug.utils.secure_filename()`

---

## 10. Quy tắc email

- Tất cả email gửi qua `app/services/email_service.py` — không dùng SMTP trực tiếp ở nơi khác
- Nếu SMTP chưa config → fail với exception (không silent)
- Template email là HTML string — không dùng file template
- Invite token là UUID, expire **72 giờ** từ lúc tạo

---

## 11. Quy tắc test

```bash
# Chạy test:
pytest

# Test file nằm ở:
tests/test_auth.py       # auth endpoints
tests/test_upload.py     # upload logic
# (và các file khác trong tests/)
```

- Pre-deploy: `python scripts/preflight_check.py` (kiểm tra env + DB + SMTP)
- Post-deploy: `python scripts/smoke_post_deploy.py` (kiểm tra /healthz, login, /api/data/jobs)
- Không mock database trong integration tests (học từ incident cũ)

---

## 12. Quy tắc release

Xem [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) — checklist đầy đủ.

Tóm tắt:
1. Validate env → preflight check
2. `FIAM_ENV=production`, `API_DEBUG=false`
3. Run `migrate_legacy_passwords.py` nếu có users cũ
4. `make prod-up` hoặc `make prod-up-ssl`
5. Kiểm tra `/healthz` và `/readyz`
6. Run smoke tests
7. Giữ image Docker cũ để rollback

---

## 13. Quy tắc Git

Dựa trên commit history:

```
# Format commit message:
<verb> <what>
# Examples từ lịch sử:
route company admin to command center
add bronze hoa don pipeline
standardize company_id to int for multi-tenant
switch dashboard utils to company data paths
fix imports after removing app_pages
```

- **Không** commit file `.env` hoặc chứa secret
- **Không** commit `data/` (gitignored)
- **Không** commit `models/*.pkl` trừ khi intentional
- Branch hiện tại: `cleanup` — merge vào `main` sau review

---

*Phản ánh codebase tại branch `cleanup` — last updated 2026-05-22*
