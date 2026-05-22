# ROADMAP.md

> Lộ trình phát triển FIAM — dựa trên trạng thái hệ thống hiện tại, các known issues, và gap analysis.
> Phân theo phase, mỗi phase là một milestone có thể release độc lập.
> Không bao gồm spec kỹ thuật chi tiết — chỉ là định hướng và thứ tự ưu tiên.

---

## Phase 0 — Stabilization (Cần làm trước khi onboard user thật)

Mục tiêu: Đảm bảo hệ thống không crash hoặc mất data với user thật.

### 0.1 Fix ETL job state persistence [C1]

**Vấn đề:** ETL job tracker là in-memory dict, không hoạt động với Gunicorn multi-worker.

**Hướng giải quyết:**
- Option A (nhanh): Lưu job status vào MySQL table `etl_jobs` — thêm bảng, update `upload_api.py`
- Option B (đúng): Thêm Redis + Celery worker cho async ETL jobs
- Interim workaround đang dùng: `GUNICORN_WORKERS=1`

---

### 0.2 Fix race condition tenant_status.json [C2]

**Vấn đề:** Read-modify-write không atomic trên file JSON.

**Hướng giải quyết:**
- Dùng file lock (`fcntl.flock` trên Linux hoặc `msvcrt.locking` trên Windows)
- Hoặc chuyển tenant status vào MySQL (kết hợp với 0.1)

---

### 0.3 Bật brute-force protection trên /api/login [H5]

**Hướng giải quyết:**
- Thêm `Flask-Limiter` với rate limit `5 per minute per IP` trên `/api/login`
- Không cần Redis — in-memory limiter đủ dùng cho MVP

---

### 0.4 Chạy password migration [H3]

**Hành động:** Chạy `scripts/migrate_legacy_passwords.py` một lần trên production DB.

---

### 0.5 Session cleanup cron [M5]

**Hành động:** Thêm MySQL event hoặc script cron weekly:
```sql
DELETE FROM login_sessions WHERE expires_at < NOW() - INTERVAL 7 DAY;
```

---

## Phase 1 — Production Hardening

Mục tiêu: Đủ stable để nhiều company dùng đồng thời.

### 1.1 Background job queue với retry

**Scope:**
- Thêm Celery + Redis hoặc RQ (simpler) cho ETL jobs
- Retry tự động 3 lần với exponential backoff
- Job logs persist trong DB, không mất khi restart
- Endpoint `/api/data/jobs` đọc từ DB thay vì in-memory

---

### 1.2 Tenant data isolation ở DB level [M4]

**Scope:**
- Audit tất cả SQL queries — kiểm tra mọi query có filter `company_id`
- Thêm DB-level row security hoặc view per tenant (nếu cần)
- Test: user của company A không thể access data company B

---

### 1.3 MIME type validation cho file upload [H4]

**Scope:**
- Thêm `python-magic` để kiểm tra file header
- Reject file nếu extension nói `.xlsx` nhưng content không phải OOXML
- Sanitize filename trước khi lưu (đã có `secure_filename` nhưng cần thêm path traversal check)

---

### 1.4 SMTP failure xử lý rõ ràng [H2]

**Scope:**
- Email failures phải trả về `{ ok: false }` cho client
- Thêm retry queue cho email (3 attempts)
- Dashboard admin hiển thị "email failed" nếu invite không gửi được

---

### 1.5 ML inference fallback và alerting [M3]

**Scope:**
- Khi model file không tồn tại → trả về HTTP 503 với message rõ ràng
- Dashboard React hiển thị banner "ML không khả dụng, hiển thị rule-based scores"
- Alert trong admin panel khi model stale > 30 ngày

---

### 1.6 Monitoring cơ bản

**Scope:**
- Thêm `/metrics` endpoint với Prometheus format (dùng `prometheus-flask-exporter`)
- Các metrics: request count, latency p95/p99, error rate, ETL job count
- Grafana dashboard (hoặc dùng hosted solution như Grafana Cloud free tier)
- Sentry hoặc Rollbar cho error tracking

---

## Phase 2 — Feature Completion

Mục tiêu: Hoàn thiện các tính năng còn thiếu hoặc partial.

### 2.1 Audit log đầy đủ [L4]

**Scope:**
- Audit upload events: ai upload, file gì, lúc nào, size bao nhiêu
- Audit ETL events: start, complete, fail với duration
- Audit dashboard access: ai xem gì (GDPR compliance)
- Audit task completion
- Export audit log ra CSV

---

### 2.2 Model versioning và hot-reload [C3]

**Scope:**
- Mỗi model có version tag (timestamp + AUC score)
- API endpoint để list models: `GET /api/models`
- Endpoint để switch model: `POST /api/models/{version}/activate`
- Gunicorn workers reload model từ DB config, không cần restart
- A/B testing: 2 models chạy song song, so sánh accuracy

---

### 2.3 Upload size limit configurable

**Scope:**
- Thêm env var `MAX_UPLOAD_MB` (default: 20)
- Support chunked upload cho file > 50 MB (hoặc recommend split file)

---

### 2.4 Data quality report

**Scope:**
- Sau khi ETL complete → tạo data quality report per upload
- Report: số dòng import, missing values, duplicate customers, date range
- Hiển thị trong UI tại "Data Status" page
- Alert nếu quality score < threshold (ví dụ < 0.8)

---

### 2.5 API versioning

**Scope:**
- Thêm `/api/v2/` prefix cho tất cả routes
- Giữ `/api/` legacy trong 3 tháng sau đó deprecate
- Changelog trong CHANGELOG.md

---

### 2.6 Streamlit decoupling [M7] — ✅ Done (2026-05-22)

**Completed:**
- React `fiam-frontend/` confirmed as **primary UI** (prod + dev)
- Streamlit/plotly removed from API runtime (`requirements.data.txt`)
- Legacy UI archived to `archive/legacy_streamlit/streamlit_app.py`
- Optional deps isolated in `requirements.legacy-streamlit.txt`; run via `make dashboard`
- Login `redirect_url` and public config use `FRONTEND_URL` (React routes)

**Future cleanup (optional):**
- Make `archive/legacy_streamlit/` fully self-contained (stop importing `app/auth.py` et al.)
- Remove remaining legacy modules from `app/` once archive is standalone

---

## Phase 3 — Scale & Enterprise Features

Mục tiêu: Chuẩn bị cho 100+ tenants đồng thời.

### 3.1 Database per tenant (nếu cần)

**Scope:**
- Evaluate: MySQL schema-per-tenant vs row-level-security
- Migration plan từ single-schema sang multi-schema
- Tenant provisioning script tự động tạo schema khi company approved

---

### 3.2 Object storage cho tenant data

**Scope:**
- Hiện tại: `data/companies/{id}/` trên local disk
- Mục tiêu: MinIO (self-hosted) hoặc AWS S3
- Migration: upload file thẳng lên S3, ETL đọc từ S3
- Benefit: scale horizontally, không bị giới hạn local disk

---

### 3.3 Horizontal scaling

**Scope:**
- ETL jobs chạy trên dedicated worker nodes (Celery + separate pod)
- API servers scale stateless (sau khi job state đã persistent ở Phase 1)
- Session store migrate sang Redis (thay DB session lookup)
- Load balancer config cho multiple API instances

---

### 3.4 Single Sign-On (SSO)

**Scope:**
- Support SAML 2.0 hoặc OIDC (Azure AD, Google Workspace)
- Cho phép enterprise customers dùng corporate identity provider
- MFA (2FA) cho SuperAdmin và CompanyAdmin

---

### 3.5 Spark cluster mode

**Scope:**
- Hiện tại: Spark local mode (1 JVM) — giới hạn bởi RAM của server
- Mục tiêu: Spark on Kubernetes hoặc managed Databricks
- Benefit: xử lý dataset > 1M rows trong < 5 phút

---

### 3.6 Real-time notifications

**Scope:**
- WebSocket hoặc Server-Sent Events cho:
  - ETL job completion → notify user trong dashboard
  - Khi có khách hàng mới vào nhóm HIGH RISK
  - Task overdue reminder
- Stack: FastAPI + WebSocket hoặc Pusher/Ably (managed)

---

## Phase 4 — AI Enhancement

### 4.1 LLM-powered debt collection copilot

**Scope:**
- Hiện tại: `GET /api/dashboard/ai-insights` trả về static/rule-based insights
- Mục tiêu: Integrate Claude API để generate dynamic insights
- Use cases:
  - "Phân tích xu hướng rủi ro tháng này"
  - "Gợi ý kịch bản đàm phán với khách hàng X"
  - "Dự báo cashflow nếu thay đổi chính sách Y"

---

### 4.2 Anomaly detection

**Scope:**
- Phát hiện bất thường trong payment patterns (không theo ML risk model)
- Use cases: thanh toán đột ngột ngừng, hóa đơn giá bất thường, khách hàng mới rủi ro cao ngay từ đầu
- Tích hợp vào `/api/dashboard/alerts`

---

### 4.3 Automated collection workflow

**Scope:**
- Dựa trên risk score → tự động tạo task + assign cho Accountant
- Tích hợp email/SMS reminder cho khách hàng quá hạn (tùy chọn)
- Workflow engine: chọn action dựa trên risk level + số ngày quá hạn

---

## Dependency Map giữa các items

```
Phase 0 (must-do):
  0.1 ETL persistence ─────────────────► 1.1 Background jobs
  0.2 Race condition fix ───────────────► 0.1 (cùng giải quyết khi move sang DB)
  0.5 Session cleanup ──────────────────► (independent)

Phase 1:
  1.1 Background jobs ──────────────────► 3.1 Scale, 3.3 Horizontal
  1.6 Monitoring ───────────────────────► 3.3 Horizontal scaling
  
Phase 2:
  2.2 Model versioning ─────────────────► Phase 4 AI
  2.6 Streamlit decoupling ─────────────► ✅ Done (archive + optional deps)
  
Phase 3:
  3.2 Object storage ───────────────────► 3.3 Horizontal scaling
  3.3 Horizontal ───────────────────────► 3.5 Spark cluster
```

---

## Không thuộc Roadmap

Các tính năng được xem xét nhưng **không** nằm trong kế hoạch:

| Item | Lý do |
|---|---|
| Migrate sang Django/FastAPI | Flask đang hoạt động tốt, migration cost cao |
| GraphQL API | REST đủ dùng cho use case hiện tại |
| React Native mobile app | Web responsive đủ cho MVP |
| Blockchain/DLT cho audit | Over-engineering cho use case này |
| On-premise deployment | Docker Compose đã support, không cần thêm |

---

*Tài liệu này phản ánh trạng thái tại commit `56c38d5` — 2026-05-12*
*Cập nhật mỗi sprint hoặc khi có thay đổi lớn về hướng sản phẩm.*
