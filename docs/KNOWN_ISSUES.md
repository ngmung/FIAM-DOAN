# KNOWN_ISSUES.md

> Các vấn đề đã biết trong hệ thống FIAM — phân loại theo mức độ nghiêm trọng.
> Nguồn: phân tích trực tiếp từ source code tại commit `56c38d5`.
> Không có item nào là "sẽ fix" — đây là trạng thái **hiện tại** của hệ thống.

---

## 🔴 Critical (Có thể gây mất dữ liệu hoặc outage)

### C1: ETL job state không persist qua Gunicorn workers

**File:** `app/api/upload_api.py`

**Vấn đề:** Job tracker là một dict Python trong memory (`_jobs = {}`). Khi Gunicorn chạy với `GUNICORN_WORKERS=2` (mặc định), mỗi worker có dict riêng. Kết quả:
- User upload file → worker 1 xử lý, job_id được tạo trong worker 1
- User poll `GET /api/data/jobs` → có thể hit worker 2 → không thấy job → frontend báo "không có job nào"
- Job thực sự vẫn đang chạy nhưng status bị mất

**Điều kiện xảy ra:** Bất kỳ lúc nào Gunicorn > 1 worker.

**Impact:** User không biết ETL đang chạy hay đã fail. Có thể upload lại → chạy ETL trùng lặp.

**Workaround tạm:** Set `GUNICORN_WORKERS=1` trong `.env`. Giảm throughput nhưng tránh bug.

---

### C2: Race condition trên `tenant_status.json`

**File:** `app/tenant_workspace.py`, function `write_tenant_record()`

**Vấn đề:** Read-modify-write trên file JSON không atomic:
```python
# Không atomic:
rec = read_tenant_record(cid)   # đọc
rec["tenant_status"] = "PROCESSING"  # modify
write_tenant_record(cid, rec)   # ghi đè
```

Nếu 2 request concurrent (upload file + ETL status check) cùng modify → record sau ghi đè record trước, mất thông tin.

**Điều kiện xảy ra:** Upload đồng thời hoặc ETL chạy lâu khi user refresh dashboard.

**Impact:** Tenant status bị stale hoặc sai → dashboard không hiện dữ liệu dù mart đã có.

---

### C3: ML model cache không reload khi model file thay đổi

**File:** `app/services/ml_model_service.py`

**Vấn đề:**
```python
_model_cache = {}   # module-level dict, load 1 lần

def _load_model():
    if "model" in _model_cache:
        return _model_cache["model"]   # không bao giờ reload
    ...
```

Nếu deploy model mới (thay file `models/risk_model_best.pkl`) mà không restart Gunicorn → tất cả workers vẫn dùng model cũ.

**Impact:** Risk scores không được cập nhật sau khi retrain model.

**Workaround:** Restart Gunicorn sau khi deploy model mới.

---

## 🟠 High (Gây mất tính năng hoặc security risk)

### H1: Token lưu trong localStorage — XSS vulnerable

**File:** `fiam-frontend/src/stores/authStore.ts`

**Vấn đề:**
```typescript
// authStore persist to localStorage
localStorage.setItem("fiam_token", token)
```

Token trong `localStorage` có thể bị đánh cắp qua XSS. Đặc biệt nguy hiểm vì token này có thể access toàn bộ company data.

**Điều kiện:** Nếu có XSS vulnerability trong React app (kém phổ biến nhưng không bằng 0).

**Impact:** Session hijacking, data breach.

---

### H2: SMTP failure silent — email không gửi được mà không có lỗi rõ ràng

**File:** `app/services/email_service.py`

**Vấn đề:** Nếu SMTP credentials không đúng hoặc server không reachable:
- Invite được tạo trong DB với status `pending`
- Email không gửi được (exception)
- Exception bị catch, log error, nhưng route handler trả `{ ok: true }`
- User tưởng đã gửi thành công, invitee không nhận được gì

**Impact:** Onboarding flow bị phá vỡ hoàn toàn mà không có báo lỗi rõ ràng.

---

### H3: Plaintext password vẫn được chấp nhận

**File:** `app/services/security_service.py`

**Vấn đề:**
```python
def verify_password(plain, stored):
    if not is_password_hashed(stored):
        return stored == pwd   # plaintext comparison
```

Database seed trong `fiam_schema_FULL.sql` có thể chứa users với plaintext password. Migration script (`scripts/migrate_legacy_passwords.py`) tồn tại nhưng không được chạy tự động.

**Impact:** Users với plaintext password có security weaker hơn bcrypt.

**Workaround:** Chạy `python scripts/migrate_legacy_passwords.py` manually.

---

### H4: File upload chỉ validate extension, không validate MIME type

**File:** `app/api/upload_api.py`

**Vấn đề:**
```python
ALLOWED_EXT = {".csv", ".xlsx", ".xls"}
# Chỉ check: Path(filename).suffix.lower() in ALLOWED_EXT
# Không check: python-magic, content-type, file header bytes
```

Attacker có thể upload file độc hại với extension `.xlsx` nhưng content thực sự là shell script hoặc binary.

**Impact:** Tiềm năng path traversal hoặc code injection nếu ETL pipeline xử lý file không đúng.

---

### H5: Không có rate limiting trên `/api/login`

**File:** `app/api/auth_api.py`

**Vấn đề:** Endpoint `POST /api/login` không có:
- Rate limiting per IP
- Lockout sau N lần thử sai
- CAPTCHA

**Impact:** Brute-force attack có thể thực hiện không giới hạn.

---

### H6: Dual workspace mapping — collision risk

**File:** `app/company_paths.py`

**Vấn đề:** Hai mapping systems tồn tại song song:
- `COMPANY_FOLDER_MAP`: map `company_id → folder`
- `TAX_CODE_TO_FOLDER`: map `MST → folder` (chỉ dùng khi không có company_id)

Nếu một công ty mới đăng ký với cùng MST như công ty seed (ví dụ `2301165009`) nhưng `company_id` khác, và `company_id` không có trong `COMPANY_FOLDER_MAP`, thì:
- Nếu company_id rỗng: fallback về `TAX_CODE_TO_FOLDER` → lấy nhầm workspace của công ty khác
- Trong thực tế code hiện tại: nếu `cid` không rỗng thì trả về `cid` (an toàn), nhưng có comment cảnh báo về vấn đề này

**Impact:** Có thể truy cập dữ liệu của tenant khác nếu company_id bị set rỗng.

---

## 🟡 Medium (Hạn chế tính năng, không gây outage ngay)

### M1: ETL không có retry mechanism

**Vấn đề:** Khi ETL subprocess fail (network, memory, parse error), job status = `failed` và không có retry tự động. User phải upload lại hoặc chạy lại manually.

---

### M2: File upload giới hạn 20 MB hard-coded

**File:** `app/api/upload_api.py`, dòng `MAX_UPLOAD_BYTES = 20 * 1024 * 1024`

**Vấn đề:** Với khách hàng lớn có 50k+ dòng hóa đơn, file XLSX có thể > 20 MB. Không có config qua env var.

---

### M3: ML inference silent failure — không alert user

**File:** `app/services/risk_ml_inference.py`

**Vấn đề:**
```python
def enrich_with_risk_scores(df):
    if not model_path.exists():
        return df   # trả về DataFrame rỗng, không có cột risk
```

Dashboard sẽ render mà không có risk scores, không có thông báo nào cho user biết ML không khả dụng.

---

### M4: Tenant data không isolated ở DB level

**Vấn đề:** Tất cả tenants dùng chung 1 MySQL schema. Mọi query cần filter `WHERE company_id = ?`. Nếu 1 query bị lỗi bỏ sót filter → expose data của tenant khác.

---

### M5: Session hết hạn không bị cleanup tự động

**File:** `sql/fiam_schema_FULL.sql`, bảng `login_sessions`

**Vấn đề:** Không có cron job hoặc trigger nào xóa `login_sessions WHERE expires_at < NOW()`. Bảng sẽ phình to theo thời gian với dữ liệu expired.

---

### M6: Không có API versioning

**Vấn đề:** Tất cả routes tại `/api/` không có version prefix (ví dụ `/api/v1/`). Breaking changes trong tương lai sẽ ảnh hưởng frontend ngay.

---

### M7: Streamlit legacy code tồn tại song song với React

**Status:** ✅ Runtime decoupled (2026-05-22)

**File:** `archive/legacy_streamlit/`, legacy helpers in `app/auth.py`, `app/utils.py`, `app/routes.py`, `app/data_scope.py`, `app/registration_requests.py`

**Đã xử lý:**
- **Primary UI:** React `fiam-frontend/` — production (Docker/nginx) và local dev (`npm run dev`)
- **Runtime:** Flask API/Docker **không** cài Streamlit (`streamlit`/`plotly` removed khỏi `requirements.data.txt`)
- **Archive:** Streamlit UI moved to `archive/legacy_streamlit/streamlit_app.py`
- **Optional local run:** `pip install -r requirements.legacy-streamlit.txt` then `make dashboard`

**Còn lại (low priority):**
- Legacy Python modules trong `app/` vẫn tồn tại vì archive import chúng — Flask runtime không load
- Có thể xóa hoàn toàn sau khi archive self-contained hoặc copy modules vào `archive/`

---

## 🟢 Low (Annoyance, không ảnh hưởng core function)

### L1: `mlflow ui` conflict với Flask trên port 5000

**Vấn đề:** `mlflow ui` mặc định chạy trên port 5000, cùng port với Flask. RUNBOOK.md cảnh báo nhưng không có giải pháp trong config.

**Workaround:** `mlflow ui --port 5001`

---

### L2: `company_id` type inconsistency

**Vấn đề:** `company_id` là `VARCHAR(20)` trong MySQL nhưng ở một số nơi được cast thành int. Commit `16480ee` đã "standardize company_id to int" nhưng DB schema vẫn dùng VARCHAR.

---

### L3: Không có monitoring/observability

**Vấn đề:** Không có Prometheus metrics, không Grafana, không Sentry. Lỗi production chỉ được phát hiện qua:
- `docker compose logs -f api`
- User report
- `/readyz` health check

---

### L4: Data audit log không đầy đủ

**Vấn đề:** Chỉ SuperAdmin actions được audit. Không audit:
- Ai upload file gì, lúc nào
- Ai xem dashboard (GDPR concern)
- ETL job start/complete
- Task completion

---

### L5: CORS whitelist không visible trong code analysis

**File:** `app/api/auth_api.py` — Flask-CORS được config nhưng không rõ whitelist cụ thể.

**Risk:** CORS có thể quá permissive (allow `*`).

---

### L6: `benchmark_spark_vs_pandas.py` trong notebooks/ chưa có kết quả

**File:** `reports/benchmark_results.json` — tồn tại nhưng có thể stale nếu Spark version đã thay đổi (hiện tại PySpark 4.0.0).

---

## Tóm tắt theo priority

| Priority | Số issues | Fix ngay cần thiết? |
|---|---|---|
| 🔴 Critical | 3 | Có — C1, C2 trước production multi-user |
| 🟠 High | 6 | C3, H1, H2 nên fix trước ra production |
| 🟡 Medium | 7 | Fix trong sprint tiếp theo |
| 🟢 Low | 6 | Backlog |

---

*Phân tích tại commit `56c38d5` — 2026-05-12*
