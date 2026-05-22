# FIAM — Architecture Documentation

> **Financial Intelligence & Asset Management**
> Vietnamese fintech SaaS platform for multi-tenant debt management, risk scoring, and analytics.
> Last updated: 2026-05-22

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Technology Stack](#2-technology-stack)
3. [Directory Structure](#3-directory-structure)
4. [End-to-End Data Flow](#4-end-to-end-data-flow)
5. [Login / Auth Flow](#5-login--auth-flow)
6. [ML Pipeline](#6-ml-pipeline)
7. [Spark ETL Pipeline](#7-spark-etl-pipeline)
8. [API Flow](#8-api-flow)
9. [Docker Orchestration](#9-docker-orchestration)
10. [Key Entrypoints](#10-key-entrypoints)
11. [Dependency Graph](#11-dependency-graph)
12. [Inter-Service Communication](#12-inter-service-communication)
13. [Missing Pieces & Danger Zones](#13-missing-pieces--danger-zones)
14. [How to Run the System](#14-how-to-run-the-system)

---

## 1. System Overview

FIAM is a **multi-tenant B2B SaaS** platform designed for Vietnamese SMEs to manage accounts receivable, debt aging, and credit risk. Each company (tenant) gets an isolated workspace on disk and a dedicated data pipeline.

### Core Capabilities

| Capability | Implementation |
|---|---|
| Multi-tenant workspace isolation | Per-company folder under `data/companies/{id}/` |
| Role-based access control | DB-backed RBAC (SuperAdmin / CompanyAdmin / Accountant / Manager) |
| Risk scoring | XGBoost model trained on invoice + payment features |
| SHAP explanations | Per-customer feature importance |
| ETL pipeline | PySpark bronze → silver → gold medallion architecture |
| File ingestion | Excel/CSV upload → raw Parquet → ETL |
| Email workflows | Invite, approval, rejection via SMTP |
| Real-time dashboard | **Primary UI:** React SPA (`fiam-frontend/`) consuming Flask REST API |
| Legacy Streamlit UI | Optional reference only — `archive/legacy_streamlit/`; not in API/Docker runtime deps |

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                         Nginx (80/443)                       │
└───────────────────┬──────────────────────┬──────────────────┘
                    │                      │
           /api/*   ▼                      ▼  /* (static)
    ┌──────────────────┐        ┌────────────────────┐
    │  Flask API (5000) │        │  React SPA (Vite)   │
    │  Gunicorn workers │        │  fiam-frontend/     │
    └────────┬─────────┘        └────────────────────┘
             │
    ┌────────┴──────────────────────────┐
    │           app/services/           │
    │  db · auth · email · ml · upload  │
    └────────┬──────────────────────────┘
             │
    ┌────────┴─────────────────────────────────────┐
    │                  MySQL 8.0                    │
    │  users · companies · sessions · invitations   │
    │  audit_log · permissions                      │
    └──────────────────────────────────────────────┘
             │
    ┌────────┴──────────────────────────┐
    │       Tenant Disk Workspace       │
    │  data/companies/{id}/             │
    │    uploads/ → landing/ → raw/     │
    │    bronze/ → silver/ → gold/      │
    │    marts/ → CSV served by API     │
    └───────────────────────────────────┘
```

---

## 2. Technology Stack

### Backend

| Layer | Technology | Version |
|---|---|---|
| Web framework | Flask + Flask-CORS | 3.0.2 |
| WSGI server | Gunicorn | 21.2.0 |
| Database | MySQL 8.0 | 8.0 |
| DB driver | mysql-connector-python | 8.4.0 |
| Password hashing | bcrypt | 4.2.0 |
| Data processing | Pandas, PyArrow | 2.2.0 / 15.0.0 |
| Big data engine | PySpark | 4.0.0 |
| ML framework | scikit-learn, XGBoost | 1.4.0 / 2.0.3 |
| Explainability | SHAP | 0.44.0 |
| Experiment tracking | MLflow | 2.11.0 |
| Legacy UI (optional, not in runtime) | Streamlit, Plotly | 1.32.0 / 5.19.0 — `requirements.legacy-streamlit.txt` only |
| Config | python-dotenv | 1.0.1 |
| Testing | pytest | 8.3.3 |
| Runtime | Python | 3.11 + Java (for Spark) |

### Frontend

| Layer | Technology | Version |
|---|---|---|
| UI framework | React | 19.2.5 |
| Language | TypeScript | 6.0.2 |
| Build tool | Vite | 8.0.10 |
| Routing | React Router v7 | 7.14.2 |
| State management | Zustand | 5.0.12 |
| HTTP client | Axios | 1.15.2 |
| Forms | React Hook Form | 7.74.0 |
| Charts | Recharts | 3.8.1 |
| UI components | Radix UI + shadcn | latest |
| Styling | TailwindCSS | 3.4.17 |
| Icons | Lucide React | latest |

### Infrastructure

| Component | Technology |
|---|---|
| Container runtime | Docker + Docker Compose |
| Reverse proxy | Nginx (HTTP/HTTPS) |
| TLS termination | Nginx with certs in `deploy/certs/` |
| CI/CD | GitHub Actions (pytest + dep check) |

---

## 3. Directory Structure

```
DOAN/
│
├── app/                          # Flask backend application
│   ├── main.py                   # ENTRYPOINT — boots Flask + validates env
│   ├── auth.py                   # Legacy Streamlit helpers (not imported by Flask API)
│   ├── utils.py                  # Legacy Streamlit data loaders
│   ├── routes.py                 # Legacy Streamlit page router
│   ├── data_scope.py             # Legacy Streamlit RBAC filtering
│   ├── registration_requests.py  # Legacy Streamlit SuperAdmin page
│   ├── company_paths.py          # Tenant folder mapping (company_id → disk path)
│   ├── tenant_workspace.py       # Tenant lifecycle & status management
│   │
│   ├── api/                      # Flask blueprints
│   │   ├── auth_api.py           # Auth + invite + company + superadmin routes
│   │   ├── dashboard_api.py      # Dashboard KPIs, risk, ML, tasks
│   │   └── upload_api.py         # File upload + ETL job tracking
│   │
│   ├── core/
│   │   └── auth.py               # Legacy Streamlit auth duplicate (archive compat)
│   │
│   ├── services/                 # Business logic layer
│   │   ├── db_service.py         # MySQL connection factory
│   │   ├── security_service.py   # bcrypt hash/verify
│   │   ├── email_service.py      # SMTP email sender
│   │   ├── invitation_service.py # Invite create/accept/list
│   │   ├── permission_matrix_service.py  # RBAC feature gates
│   │   ├── company_admin_service.py      # Company profile CRUD
│   │   ├── system_admin_service.py       # SuperAdmin ops + audit
│   │   ├── ml_model_service.py           # ML model loading + inference
│   │   ├── risk_ml_inference.py          # Tenant-aware ML scoring wrapper
│   │   ├── workspace_company_resolve.py  # Tenant context resolution
│   │   └── __init__.py
│   │
│   └── templates/                # Legacy static HTML templates (superseded by React)
│
├── archive/
│   └── legacy_streamlit/         # Archived Streamlit UI (reference / optional local run)
│       ├── streamlit_app.py      # Entry: `make dashboard`
│       └── pages/                # Analytics, admin, superadmin pages
│
├── fiam-frontend/                # React SPA — PRIMARY UI
│   ├── src/
│   │   ├── pages/
│   │   │   ├── auth/             # Login, Register, AcceptInvite, PlatformLogin
│   │   │   ├── admin/            # Dashboard, Analytics, Risk, AI, Upload, Settings
│   │   │   └── superadmin/       # SuperAdmin management pages
│   │   ├── stores/
│   │   │   └── authStore.ts      # Zustand auth state (persisted to localStorage)
│   │   ├── services/             # Axios API client wrappers
│   │   │   ├── auth.service.ts
│   │   │   ├── dashboard.service.ts
│   │   │   ├── systemAdmin.service.ts
│   │   │   ├── companyAdmin.service.ts
│   │   │   ├── employees.service.ts
│   │   │   └── data.service.ts
│   │   ├── lib/
│   │   │   └── axios.ts          # Axios instance with Bearer token interceptor
│   │   └── App.tsx               # Root component + route definitions
│   ├── package.json
│   └── vite.config.ts
│
├── src/                          # Spark/ML pipeline (standalone Python)
│   ├── common/
│   │   └── spark_session.py      # SparkSession factory
│   ├── ingestion/
│   │   └── excel_to_raw.py       # Excel/CSV → raw Parquet
│   ├── bronze/
│   │   ├── ingest_invoices.py    # Raw → Bronze (validate + partition)
│   │   └── bronze_cong_no.py     # Debt-specific bronze layer
│   ├── silver/
│   │   └── silver_from_invoices.py  # Bronze → Silver (monthly aggregates)
│   ├── gold/
│   │   └── gold_features_from_invoices.py  # Silver → Gold (ML features)
│   ├── modeling/
│   │   ├── train_risk_model.py      # XGBoost risk model training
│   │   ├── train_early_warning_model.py
│   │   ├── train_forecast_model.py  # 6-month cashflow forecast
│   │   └── shap_analysis.py         # SHAP per customer → CSV
│   ├── marts/
│   │   └── export_risk_dashboard_table.py  # Gold + scores → mart CSV
│   ├── data_generation/
│   │   └── generate_data.py         # Synthetic 360k-row dataset
│   └── test_spark_read.py
│
├── sql/
│   └── fiam_schema_FULL.sql      # Full DB schema (tables + indexes + seed data)
│
├── data/                         # Runtime data (gitignored, Docker volume)
│   ├── raw/                      # Global raw parquets (synthetic data)
│   ├── bronze/, silver/, gold/   # Global medallion layers
│   ├── models/                   # Trained model artifacts
│   │   ├── risk_model_best.pkl
│   │   └── risk_model_meta.json
│   └── companies/                # Per-tenant workspaces
│       └── {company_id}/
│           ├── uploads/{sales,payment,master}/
│           ├── landing/
│           ├── raw/
│           ├── marts/            # Served directly by dashboard API
│           ├── logs/
│           └── tenant_status.json
│
├── models/                       # Model artifacts (mounted in Docker)
│
├── notebooks/
│   └── benchmark_spark_vs_pandas.py
│
├── deploy/
│   ├── nginx/default.conf        # HTTP reverse proxy config
│   ├── nginx/default.ssl.conf    # HTTPS reverse proxy config
│   └── certs/                    # TLS certificates (gitignored)
│
├── scripts/
│   ├── preflight_check.py        # Pre-deploy env/DB/SMTP validation
│   ├── smoke_post_deploy.py      # Post-deploy smoke tests
│   └── migrate_legacy_passwords.py  # One-time plaintext → bcrypt migration
│
├── docker-compose.yml            # Dev compose
├── docker-compose.prod.yml       # Production compose (HTTP)
├── docker-compose.prod.ssl.yml   # Production compose (HTTPS)
├── Dockerfile                    # Python 3.11-slim + Java
├── Makefile                      # Pipeline orchestration commands
├── requirements.core.txt         # Flask API runtime (Docker Layer 1)
├── requirements.data.txt         # ML/Spark deps (Docker Layer 2) — no Streamlit
├── requirements.legacy-streamlit.txt  # Optional: Streamlit + Plotly for `make dashboard`
├── .env.example                  # Environment variable template
├── RELEASE_CHECKLIST.md
└── docs/RUNBOOK.md
```

---

## 4. End-to-End Data Flow

```
1. FILE UPLOAD
   User (browser) → POST /api/data/upload
        │
        ▼
   upload_api.py validates file (CSV/XLSX, ≤20 MB)
        │
        ▼
   File saved to:
   data/companies/{company_id}/uploads/{category}/
        │
        ▼
   ETL job queued (in-process job tracker)
        │
        ▼

2. ETL: RAW EXTRACTION
   excel_to_raw.py
   reads uploads → writes data/companies/{id}/raw/*.parquet

3. BRONZE LAYER (Spark)
   ingest_invoices.py
   reads raw/ → validates nulls, adds year_month → writes bronze/ (partitioned)

4. SILVER LAYER (Spark)
   silver_from_invoices.py
   reads bronze/ → monthly customer aggregates
   features: invoice_count, total_invoiced, total_paid, overdue_amount,
             late_ratio, collection_ratio, avg_delay_days
   → writes silver/ (Parquet)

5. GOLD LAYER (Spark)
   gold_features_from_invoices.py
   reads silver/ → window functions (1m/3m/6m/12m lookback)
   features: late_ratio_*m, avg_delay_*m, collection_ratio_*m,
             overdue_amt_3m, trend_late_1m_vs_3m, invoice_count
   label: label_high_risk (late_ratio > 30% OR overdue > 20% of invoiced)
   → writes gold/ (Parquet)

6. ML INFERENCE
   risk_ml_inference.py
   reads gold features → loads models/risk_model_best.pkl (XGBoost)
   → outputs: risk_probability, risk_score_100, risk_level, action_suggestion

7. SHAP EXPLANATION
   shap_analysis.py
   → writes data/gold/shap_per_customer.csv

8. MART EXPORT
   export_risk_dashboard_table.py
   gold features + ML scores + SHAP
   → writes data/companies/{id}/marts/risk_dashboard_table_v2.csv

9. DASHBOARD SERVING
   dashboard_api.py reads marts CSV
   → GET /api/dashboard/risk-customers
   → GET /api/dashboard/risk-explain/{customer_id}
   → React frontend renders risk table + SHAP chart
```

---

## 5. Login / Auth Flow

```
REGISTRATION & COMPANY ONBOARDING
──────────────────────────────────
1. User → POST /api/register
   → users table: role=NULL, status=active
   → No company access yet

2. User creates company profile
   → companies table: status=pending

3. SuperAdmin reviews → POST /api/companies/{id}/status (approved)
   → companies.status=active
   → user.role=CompanyAdmin
   → Email: "company_approved" sent to owner

4. CompanyAdmin → POST /api/invite {email, role}
   → invitations table: token=UUID, expires_at=+72h
   → Email: invite link → /accept-invite?token=...

5. Invitee → POST /api/accept-invitation {token, password}
   → users table: status=active
   → user_companies table: linked
   → Email: "welcome" sent

LOGIN FLOW
──────────
1. User → POST /api/login {username, password}

2. auth_api.py:
   a. Fetch user by username
   b. verify_password(plain, stored_hash) via security_service
      - If stored is plaintext → bcrypt-upgrade on the fly
   c. If OK → generate 64-byte hex token
   d. INSERT login_sessions (token, user_id, company_id, expires_at=+24h)
   e. Return {token, user, company_id, role, redirect_url}
      - redirect_url points to React route under FRONTEND_URL (e.g. /admin, /platform/overview)

3. React authStore:
   - Stores token + user in localStorage
   - All subsequent requests: Authorization: Bearer {token}

4. Backend token verification (core/auth.py):
   - @require_auth decorator on protected routes
   - SELECT login_sessions WHERE token=? AND expires_at > NOW()
   - Attaches g.user, g.company_id, g.role to request context

5. Logout:
   - DELETE FROM login_sessions WHERE token=?
   - authStore.logout() → clears localStorage

SESSION MANAGEMENT
──────────────────
- GET /api/me/sessions → list all active sessions (for device management)
- POST /api/logout-others → DELETE all sessions except current token
- No JWT — server-side session table only
```

---

## 6. ML Pipeline

```
DATA GENERATION (one-time synthetic data)
──────────────────────────────────────────
src/data_generation/generate_data.py
  → 360,000 invoice rows (12 months, ~3,000 customers)
  → 500 customers with varied payment behaviors
  → Saved as: data/raw/invoices.parquet, data/raw/customers.parquet

FEATURE ENGINEERING
────────────────────
Bronze → Silver → Gold (see Section 7)

Final gold features:
  - late_ratio_1m / _3m / _6m / _12m    (payment behavior trends)
  - avg_delay_3m / _6m                   (average days late)
  - collection_ratio / collection_ratio_3m
  - overdue_amt_3m                        (absolute overdue amount)
  - total_invoiced_3m                     (scale indicator)
  - trend_late_1m_vs_3m                   (momentum: getting better/worse)
  - invoice_count                         (activity level)
  - label_high_risk                       (0/1 binary target)

TRAINING (src/modeling/train_risk_model.py)
────────────────────────────────────────────
Split: time-based 70% train / 15% val / 15% test (by month)
Models evaluated:
  1. Logistic Regression (baseline)
  2. Random Forest
  3. XGBoost ← selected if AUC ≥ 0.80

MLflow tracking: experiment runs logged to mlruns/
Outputs:
  models/risk_model_best.pkl       ← serialized model
  models/risk_model_meta.json      ← feature list, threshold, AUC score

ADDITIONAL MODELS
──────────────────
train_early_warning_model.py  → early-warning signals (leading indicators)
train_forecast_model.py       → 6-month cashflow projection
shap_analysis.py              → SHAP values per customer → CSV

INFERENCE (runtime)
────────────────────
app/services/ml_model_service.py
  - Lazy-loads model on first request, caches in module-level dict
  - Thread-safe reads (write only on restart)
  - score_customers_with_model(df) → risk_probability, risk_score_100

app/services/risk_ml_inference.py
  - Tenant-aware wrapper: resolves gold path per company_id
  - Enriches DataFrame with risk columns
  - Silently returns empty if model file missing

RISK LEVELS
────────────
risk_score_100  Risk Level    Action
> 70            HIGH          Immediate collection call
40–70           MEDIUM        Follow-up within 7 days
< 40            LOW           Monitor only

SHAP EXPLANATIONS
──────────────────
GET /api/dashboard/risk-explain/{customer_id}
  → Reads data/gold/shap_per_customer.csv
  → Returns top contributing features for that customer
```

---

## 7. Spark ETL Pipeline

```
SparkSession Factory: src/common/spark_session.py
  - App name: "FIAM-Pipeline"
  - Config: hive.exec.dynamic.partition.mode=nonstrict
  - Local mode (1 JVM, not cluster)

INGESTION
─────────
src/ingestion/excel_to_raw.py
  Input:  data/companies/{id}/uploads/{category}/*.xlsx or .csv
  Output: data/companies/{id}/raw/{category}.parquet
  Action: read with pandas → validate schema → write Parquet

BRONZE LAYER
─────────────
src/bronze/ingest_invoices.py
  Input:  data/raw/invoices.parquet (or tenant raw)
  Output: data/bronze/invoices/ (partitioned by year_month=YYYY-MM)
  Transforms:
    - Null customer_id rows → filtered out with warning
    - Add year_month column from invoice_date
    - Deduplicate by invoice_id

src/bronze/bronze_cong_no.py
  Debt-specific extraction (cong_no = accounts receivable)
  Reads from raw, applies domain validation rules

SILVER LAYER
─────────────
src/silver/silver_from_invoices.py
  Input:  data/bronze/invoices/
  Output: data/silver/silver_invoices_monthly/ (Parquet)
  Aggregation per (customer_id, year_month):
    - invoice_count, total_invoiced, total_paid
    - overdue_amount = invoiced - paid (where past due date)
    - late_ratio = overdue / invoiced
    - collection_ratio = paid / invoiced
    - avg_delay_days = mean(payment_date - due_date)

GOLD LAYER
───────────
src/gold/gold_features_from_invoices.py
  Input:  data/silver/silver_invoices_monthly/
  Output: data/gold/gold_features_invoices/ (Parquet)
  Window functions (ordered by year_month per customer):
    - 1-month, 3-month, 6-month, 12-month rolling averages
    - Trend indicators (recent vs historical)
    - Label: label_high_risk (binary)

MART EXPORT
────────────
src/marts/export_risk_dashboard_table.py
  Joins: gold features + ML predictions + SHAP values
  Output: data/companies/{id}/marts/risk_dashboard_table_v2.csv
  Columns: customer_id, name, risk_score_100, risk_level,
           action_suggestion, top_features, last_updated

PIPELINE ORCHESTRATION (Makefile)
───────────────────────────────────
make data    → generate synthetic data
make etl     → bronze + silver + gold (sequential)
make train   → all model training + MLflow logging
make serve   → mart export
make all     → data + etl + train + serve
```

---

## 8. API Flow

### Route Map

```
Flask App (app/main.py)
│
├── Blueprint: auth_api  (registered at /)
│   │
│   ├── POST   /api/login                    public
│   ├── POST   /api/me                       @require_auth
│   ├── GET    /api/me/sessions              @require_auth
│   ├── POST   /api/logout-others            @require_auth
│   ├── POST   /api/register                 public
│   ├── POST   /api/invite                   @CompanyAdmin+
│   ├── GET    /api/invitations              @CompanyAdmin+
│   ├── PATCH  /api/invitations/{id}         @CompanyAdmin+
│   ├── POST   /api/accept-invitation        public (token-based)
│   ├── GET    /api/companies                @require_auth
│   ├── PATCH  /api/companies/{id}           @CompanyAdmin+
│   ├── GET    /api/permissions              @require_auth
│   ├── PATCH  /api/permissions              @SuperAdmin
│   │
│   └── SuperAdmin only:
│       ├── GET    /api/companies/superadmin
│       ├── PATCH  /api/companies/{id}/status
│       ├── GET    /api/users/superadmin
│       ├── GET    /api/audit
│       ├── GET    /api/tenants/directory
│       └── GET    /api/pipeline/jobs
│
├── Blueprint: dashboard_api (registered at /)
│   │
│   ├── GET    /api/dashboard/mart-meta          @require_auth
│   ├── GET    /api/dashboard/kpi                @require_auth
│   ├── GET    /api/dashboard/debt-trend         @require_auth
│   ├── GET    /api/dashboard/risk-customers     @require_auth
│   ├── GET    /api/dashboard/top-risks          @require_auth
│   ├── GET    /api/dashboard/distribution       @require_auth
│   ├── GET    /api/dashboard/alerts             @require_auth
│   ├── GET    /api/dashboard/tasks              @require_auth
│   ├── PATCH  /api/dashboard/tasks/{id}         @require_auth
│   ├── GET    /api/dashboard/ai-insights        @require_auth
│   ├── GET    /api/dashboard/cashflow-forecast  @require_auth
│   ├── GET    /api/dashboard/risk-explain/{id}  @require_auth
│   ├── POST   /api/dashboard/simulate           @require_auth
│   ├── GET    /api/dashboard/timeline/{id}      @require_auth
│   ├── GET    /api/dashboard/customer-directory @require_auth
│   └── GET    /api/dashboard/customers/{id}/payments @require_auth
│
├── Blueprint: upload_api (registered at /)
│   ├── POST   /api/data/upload        @require_auth (multipart, ≤20 MB)
│   ├── GET    /api/data/jobs          @require_auth
│   ├── GET    /api/data/jobs/{id}     @require_auth
│   └── POST   /api/data/jobs/{id}/cancel @require_auth
│
└── Health:
    ├── GET    /healthz    liveness probe (always 200)
    └── GET    /readyz     readiness probe (checks DB connection)
```

### Request/Response Pattern

```
Browser
  → Axios (lib/axios.ts, Authorization: Bearer {token})
  → Nginx (80/443)
  → Gunicorn → Flask
  → @require_auth decorator → lookup login_sessions
  → Route handler → service layer → MySQL / disk CSV
  → JSON response
```

---

## 9. Docker Orchestration

### Services

```yaml
# docker-compose.yml (dev)

services:
  db:
    image: mysql:8.0
    ports: "3307:3306"              # exposed on 3307 to avoid local conflicts
    volumes:
      - fiam_mysql_data:/var/lib/mysql
      - ./sql/fiam_schema_FULL.sql:/docker-entrypoint-initdb.d/
    environment: MYSQL_DATABASE, MYSQL_ROOT_PASSWORD, ...
    healthcheck: mysqladmin ping every 10s

  api:
    build: . (Dockerfile: python:3.11-slim + Java 17 for Spark)
    ports: "5000:5000"
    command: gunicorn app.main:app -w ${GUNICORN_WORKERS:-2} -b 0.0.0.0:5000
    volumes:
      - ./data:/app/data           # tenant workspaces
      - ./models:/app/models       # trained model artifacts
    depends_on: db (healthcheck)
    environment: all DB_*, JWT_SECRET, SESSION_SECRET, SMTP_*, FIAM_ENV

  frontend:
    build: fiam-frontend/
    ports: "5173:5173"             # dev only
    depends_on: api

  nginx:
    image: nginx:alpine
    ports: "80:80" (or 80+443 for SSL)
    volumes: ./deploy/nginx/default.conf
    depends_on: api, frontend
```

### Startup Order

```
db (healthcheck: ping) 
  → api (depends_on: db healthy)
    → frontend (depends_on: api)
      → nginx (depends_on: api, frontend)
```

### Dockerfile Layers

```
FROM python:3.11-slim
  → Install Java 17 (required for PySpark local mode)
  → Install Python dependencies (requirements.txt)
  → Copy app/ src/ models/
  → Expose 5000
  → CMD gunicorn
```

### Volume Mounts

| Volume | Purpose |
|---|---|
| `fiam_mysql_data` | MySQL data persistence across restarts |
| `./data:/app/data` | Tenant workspaces, pipeline outputs |
| `./models:/app/models` | Trained ML model files |
| `./deploy/nginx/` | Nginx config |
| `./deploy/certs/` | TLS certificates (HTTPS compose only) |

---

## 10. Key Entrypoints

| File | Purpose | How it starts |
|---|---|---|
| [app/main.py](app/main.py) | Flask API entrypoint | `python app/main.py` or `gunicorn app.main:app` |
| [fiam-frontend/src/App.tsx](fiam-frontend/src/App.tsx) | **Primary UI** — React SPA | `cd fiam-frontend && npm run dev` |
| [archive/legacy_streamlit/streamlit_app.py](archive/legacy_streamlit/streamlit_app.py) | Legacy Streamlit UI (optional, not in prod) | `pip install -r requirements.legacy-streamlit.txt && make dashboard` |
| [sql/fiam_schema_FULL.sql](sql/fiam_schema_FULL.sql) | DB schema init | Auto-run by MySQL container on first boot |
| [Makefile](Makefile) | Pipeline orchestration | `make all` for full pipeline |
| [scripts/preflight_check.py](scripts/preflight_check.py) | Pre-deploy validation | `python scripts/preflight_check.py` |
| [src/data_generation/generate_data.py](src/data_generation/generate_data.py) | Synthetic data | `make data` |
| [src/modeling/train_risk_model.py](src/modeling/train_risk_model.py) | ML training | `make train` |

---

## 11. Dependency Graph

```
React Frontend (fiam-frontend/)
  └── lib/axios.ts (Axios + Bearer token)
       └── services/*.service.ts
            └── Flask API (app/main.py)
                 ├── app/api/auth_api.py
                 │    └── app/services/
                 │         ├── db_service.py ──────────── MySQL
                 │         ├── security_service.py
                 │         ├── invitation_service.py ──── email_service.py → SMTP
                 │         ├── permission_matrix_service.py
                 │         ├── company_admin_service.py
                 │         └── system_admin_service.py
                 │
                 ├── app/api/dashboard_api.py
                 │    └── app/services/
                 │         ├── ml_model_service.py ─────── models/risk_model_best.pkl
                 │         │                               data/gold/shap_per_customer.csv
                 │         └── risk_ml_inference.py ──────  data/companies/{id}/marts/*.csv
                 │
                 └── app/api/upload_api.py
                      └── tenant_workspace.py
                           └── company_paths.py
                                └── data/companies/{id}/

Spark Pipeline (src/) ─ standalone, not called by Flask at runtime
  src/ingestion/excel_to_raw.py
    └── src/bronze/ingest_invoices.py
         └── src/silver/silver_from_invoices.py
              └── src/gold/gold_features_from_invoices.py
                   └── src/modeling/train_risk_model.py ── MLflow (mlruns/)
                        └── src/modeling/shap_analysis.py
                             └── src/marts/export_risk_dashboard_table.py
                                  └── data/companies/{id}/marts/  (read by dashboard_api)

Zustand Store (authStore.ts)
  └── localStorage (fiam_token, fiam_user)
       └── axios interceptor (injected on every request)
```

---

## 12. Inter-Service Communication

```
┌──────────────────┐    HTTP REST       ┌──────────────────┐
│  React Frontend  │ ─────────────────► │   Flask API       │
│  (Vite :5173)    │   Bearer token     │   (Gunicorn :5000)│
└──────────────────┘                    └────────┬─────────┘
                                                  │
                          ┌───────────────────────┼───────────────────────┐
                          │                       │                       │
                          ▼                       ▼                       ▼
                    ┌──────────┐         ┌──────────────┐       ┌──────────────┐
                    │  MySQL   │         │  Disk: data/ │       │  SMTP Server │
                    │  :3306   │         │  companies/  │       │  (external)  │
                    └──────────┘         │  models/     │       └──────────────┘
                                         └──────────────┘

Nginx reverse proxy:
  /api/*  → http://api:5000
  /*      → http://frontend:5173  (dev) or static files (prod)

Internal Docker network: fiam_network (bridge)
All services communicate by service name (db, api, frontend)

Spark ETL:
  - Runs locally (JVM in-process), not a separate service
  - Triggered manually via Makefile or upload_api.py subprocess call
  - Reads/writes to shared ./data volume
  - No inter-process communication with Flask at runtime

Email:
  - Flask → SMTP (external, e.g., Gmail, SendGrid)
  - Outbound only, port 587 TLS
```

---

## 13. Missing Pieces & Danger Zones

### Critical Issues

| # | Issue | Location | Risk |
|---|---|---|---|
| 1 | **ETL job state is in-memory** | `upload_api.py` job tracker | With Gunicorn 2+ workers, each worker has its own job dict → jobs invisible across workers. Needs Redis or DB. |
| 2 | **Tenant status race condition** | `tenant_workspace.py` | `tenant_status.json` has no atomic multi-field update. Concurrent uploads can corrupt status. |
| 3 | **Plaintext password backward compat** | `security_service.py` | Old plaintext passwords still accepted. Migration script exists but is not enforced automatically. |
| 4 | **ML model global cache** | `ml_model_service.py` | Module-level `_model_cache` dict. Model updates require a full Gunicorn restart — no hot-reload mechanism. |
| 5 | **ML inference silent failure** | `risk_ml_inference.py` | Returns empty DataFrame if `models/risk_model_best.pkl` is missing. No error surfaced to user. |
| 6 | **File upload size limit is hard-coded** | `upload_api.py` | Max 20 MB. Large enterprise files (1M+ rows) will fail silently or with a cryptic 413 error. |
| 7 | **Dual company mapping system** | `company_paths.py` | `COMPANY_FOLDER_MAP` + `TAX_CODE_TO_FOLDER` coexist. A new company with same MST as a seed entry gets the wrong folder. |
| 8 | **SMTP failure is silent** | `email_service.py` | Missing SMTP credentials → invitations sent but emails never delivered. No fallback, no dead-letter queue. |

### Missing Components

| Component | Status | Impact |
|---|---|---|
| Redis / message queue | Not present | ETL job status unreliable in multi-worker setup |
| Background job worker | Not present | ETL runs in subprocess; no retry, no queue |
| Audit log for data ops | Partial | Only auth/admin events are audited; data uploads are not |
| Rate limiting | Not present | Login endpoint has no brute-force protection |
| CSRF protection | Not verified | POST endpoints use Bearer token (mitigates some CSRF) |
| API versioning | Not present | All routes at `/api/` with no version prefix |
| Model versioning | Partial | `risk_model_meta.json` tracks metadata but no A/B testing |
| Monitoring / alerting | Not present | No Prometheus, Grafana, or Sentry integration |
| Automated ETL trigger | Not present | After upload, ETL must be manually triggered or started by subprocess |
| Tenant data isolation at DB level | Not present | All tenants share one MySQL schema, isolated only by `company_id` filter in queries |

### Security Notes

| Item | Note |
|---|---|
| Session tokens | 64-byte random hex, server-side only — good |
| Token storage | Frontend stores in `localStorage` — vulnerable to XSS |
| API_DEBUG guard | `app/main.py` rejects `API_DEBUG=true` in `FIAM_ENV=production` — good |
| SQL injection | Uses parameterized queries via mysql-connector — good |
| File upload | Validates extension but not MIME type — weak |
| CORS | `flask-cors` configured but whitelist not visible in analysis |

---

## 14. How to Run the System

### Prerequisites

```bash
# Required:
- Docker Desktop (Engine 24+, Compose v2)
- Git

# For local development without Docker:
- Python 3.11
- Java 17 (for PySpark)
- Node.js 20
- MySQL 8.0 (local instance)
```

### Quickstart (Docker — Recommended)

```bash
# 1. Clone and configure
git clone <repo>
cd DOAN
cp .env.example .env
# Edit .env: set DB_*, JWT_SECRET, SESSION_SECRET, SMTP_*

# 2. Start full stack (HTTP)
make prod-up
# or directly:
docker compose -f docker-compose.prod.yml up --build

# 3. Verify health
curl http://localhost/healthz   # → {"status":"ok"}
curl http://localhost/readyz    # → {"status":"ok","db":"connected"}

# 4. Access
# Frontend: http://localhost
# API:      http://localhost/api/
```

### HTTPS Production

```bash
# Place certs in deploy/certs/cert.pem and key.pem
make prod-up-ssl
# or:
docker compose -f docker-compose.prod.ssl.yml up --build
```

### Local Development (No Docker)

```bash
# Terminal 1: Backend
pip install -r requirements.txt
cp .env.example .env  # fill in values
python app/main.py    # Flask dev server on :5000

# Terminal 2: Frontend
cd fiam-frontend
npm install
npm run dev           # Vite dev server on :5173 — PRIMARY UI
```

### Optional: Legacy Streamlit UI (reference only)

Not installed in the API/Docker runtime. For local comparison or archaeology only:

```bash
pip install -r requirements.legacy-streamlit.txt
make dashboard      # streamlit run archive/legacy_streamlit/streamlit_app.py
```

Set `LEGACY_STREAMLIT_ENABLED=true` in `.env` to bypass the startup gate in the archived app.

### Run the ML Pipeline

```bash
# Full pipeline (data gen → ETL → train → mart export)
make all

# Step by step:
make data    # generate 360k synthetic rows
make etl     # bronze → silver → gold (Spark)
make train   # train XGBoost + SHAP analysis + MLflow
make serve   # export mart CSVs for dashboard

# View MLflow experiment results:
mlflow ui    # http://localhost:5000 (use different port if Flask is running)
```

### Run Tests

```bash
pytest                          # all tests
pytest tests/test_auth.py       # auth tests only
python scripts/preflight_check.py  # env/DB/SMTP pre-flight check
python scripts/smoke_post_deploy.py  # post-deploy smoke tests
```

### Tenant Onboarding (Manual)

```bash
# After a company is approved by SuperAdmin:
# 1. Workspace is auto-created on first file upload
# 2. Or pre-create manually:
python -c "
from app.tenant_workspace import ensure_company_workspace
ensure_company_workspace(company_id=42)
"
```

### Environment Variables Reference

```bash
# Database
DB_HOST=db              # Docker service name
DB_PORT=3306
DB_NAME=fiam
DB_USER=fiam_user
DB_PASSWORD=...

# Security
JWT_SECRET=...          # 32+ random bytes
SESSION_SECRET=...      # 32+ random bytes

# Application
FIAM_ENV=production     # enables prod guards
API_DEBUG=false         # must be false in production
GUNICORN_WORKERS=2      # adjust for CPU count
FRONTEND_URL=http://localhost:5173  # React app URL (login redirects, invitation links)

# Email
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=...
SMTP_PASSWORD=...
SMTP_FROM_NAME=FIAM

# Optional — legacy Streamlit archive only (not used by Flask API runtime)
LEGACY_STREAMLIT_ENABLED=false  # set true to run `make dashboard`
```

---

*Generated by architectural analysis of the FIAM codebase — last updated 2026-05-22*
