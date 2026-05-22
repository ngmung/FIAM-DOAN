# FIAM PRO 3.0 — Production Runbook

## 1. Prerequisites

- Docker ≥ 24 + Docker Compose ≥ 2.20
- 4 GB RAM minimum (8 GB recommended — Spark uses ~2 GB)
- Ports `80` (prod) / `5000`, `5173`, `3307` (dev) must be free

---

## 2. Environment Setup

```bash
cp .env.example .env
```

**Required keys** — app refuses to start if any are missing:

| Key | Description |
|-----|-------------|
| `DB_HOST` | `db` for Docker, `127.0.0.1` for local |
| `DB_PORT` | `3306` |
| `DB_USER` | MySQL user |
| `DB_PASSWORD` | MySQL password |
| `DB_NAME` | Database name |
| `JWT_SECRET` | Min 32 chars random string |
| `SESSION_SECRET` | Min 32 chars random string |
| `SMTP_HOST` | e.g. `smtp.gmail.com` |
| `SMTP_USER` | SMTP login |
| `SMTP_PASSWORD` | SMTP password / app password |

**Optional but recommended:**

| Key | Default | Description |
|-----|---------|-------------|
| `GUNICORN_WORKERS` | `4` | Production worker count |
| `FIAM_ENV` | `development` | Set to `production` for prod |
| `COPILOT_MODE` | — | `openai`, `claude`, or `local` |
| `OPENAI_API_KEY` | — | Required if `COPILOT_MODE=openai` |
| `ANTHROPIC_API_KEY` | — | Required if `COPILOT_MODE=claude` |
| `FRONTEND_URL` | `http://localhost:5173` | Used in invitation emails |

---

## 3. Local Development

**Primary UI:** React SPA in `fiam-frontend/`. Flask serves `/api/*` only — no Streamlit in the default dev stack.

```bash
# Backend (API)
python app/main.py

# Frontend — PRIMARY UI (separate terminal)
cd fiam-frontend
npm install
npm run dev
```

Frontend dev proxy: `VITE_API_URL` defaults to `http://localhost:5000` — Vite proxies `/api/*` to Flask.

Open **http://localhost:5173** for login, dashboard, and SuperAdmin flows.

### Optional: Legacy Streamlit UI (reference only)

Not part of production. Not installed in the Docker API image.

```bash
pip install -r requirements.legacy-streamlit.txt
# Set LEGACY_STREAMLIT_ENABLED=true in .env to bypass archive startup gate
make dashboard   # runs archive/legacy_streamlit/streamlit_app.py
```

---

## 4. Docker — Development

```bash
docker compose up --build
```

Startup order: `db` (healthy) → `api` (healthy) → `frontend`

- API: `http://localhost:5000`
- Frontend: `http://localhost:5173`
- DB: `localhost:3307`

---

## 5. Docker — Production (HTTP)

```bash
docker compose -f docker-compose.prod.yml up --build -d
```

What runs:
- **db** — MySQL 8.0 with persisted volume
- **api** — Gunicorn (4 workers by default, configurable via `GUNICORN_WORKERS`)
- **frontend** — Multi-stage build: React → Nginx static serving (port 80 internal)
- **nginx** — Reverse proxy on port `80`; routes `/api/*` to Flask, `/` to frontend

> `VITE_API_URL=/api` is baked into the frontend build at image build time.  
> To change it: rebuild the image with `--build-arg VITE_API_URL=<url>`.

Endpoints:
- `GET /healthz` — liveness check
- `GET /readyz` — DB readiness check
- `API_DEBUG` must be `false`

---

## 6. Docker — Production (HTTPS)

Place TLS certificates in `deploy/certs/`:

```
deploy/certs/fullchain.pem
deploy/certs/privkey.pem
```

```bash
docker compose -f docker-compose.prod.ssl.yml up --build -d
```

Nginx listens on port `80` (redirect → HTTPS) and `443` (TLS 1.2/1.3).

---

## 7. Legacy Password Migration

Run once after deploying password hashing:

```bash
python scripts/migrate_legacy_passwords.py
```

Converts remaining plaintext passwords to bcrypt. Idempotent.

---

## 8. Preflight & Smoke Checks

```bash
# Pre-start: env vars, DB connectivity, SMTP reachability
python scripts/preflight_check.py

# Post-deploy: authenticated API smoke test
make smoke-post-deploy        # basic
make smoke-post-deploy-strict # + /api/me, /api/invitations
```

Configure in `.env`:
```
SMOKE_BASE_URL=http://your-domain
SMOKE_USERNAME=admin@example.com
SMOKE_PASSWORD=...
```

---

## 9. ML Pipeline

Run the full ETL + training pipeline:

```bash
make pipeline            # Bronze → Silver → Gold → Train
make pipeline COMPANY=C1 # single tenant
```

Or step by step:

```bash
python src/bronze/bronze_khach_hang.py --company-id C1
python src/bronze/bronze_cong_no.py --company-id C1
python src/gold/gold_features_from_invoices.py --company-id C1
python src/modeling/train_model_v2.py
```

Output:
- `data/gold/gold_features_invoices/` — feature parquet (per tenant)
- `models/risk_model_best.pkl` — XGBoost model
- `models/risk_model_meta.json` — AUC, feature importance
- `data/gold/shap_per_customer.csv` — per-customer SHAP values

Trigger enrichment via API:

```bash
POST /api/data/run-enrichment
Authorization: Bearer <token>
```

---

## 10. ETL Job Monitoring

```bash
GET /api/data/jobs
```

Job states: `queued` → `running` → `success` / `failed`

Idempotency key format: `company_id:upload_batch_id`

---

## 11. CI Pipeline

Pipeline: `.github/workflows/ci.yml` — 3 jobs run in parallel on every push:

| Job | Tool | What it checks |
|-----|------|----------------|
| `lint-backend` | ruff | Python E/F/W rules in `app/`, `src/` |
| `lint-frontend` | ESLint + tsc | TypeScript lint + type errors in `fiam-frontend/` |
| `test` | pytest + pytest-cov | Unit tests, coverage ≥ 70 % on `app/services/` |

Run locally:

```bash
# Backend lint
ruff check app/ src/

# Frontend lint
cd fiam-frontend && npm run lint && npx tsc --noEmit

# Tests with coverage
pytest --cov --cov-report=term-missing
```

Tests that require pipeline data (ETL / model files) are automatically skipped in CI via `pytest.mark.skipif`.

---

## 12. Scaling

| Lever | How |
|-------|-----|
| API workers | `GUNICORN_WORKERS=8` in `.env` |
| DB connections | Adjust pool in `db_service.py` |
| Model cache | Hot-reload on mtime change — no restart needed after `make train` |
| Session cleanup | Runs at most once per hour on login — no cron needed |
