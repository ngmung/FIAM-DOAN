# FIAM Production Runbook

## 1) Environment

1. Copy `.env.example` to `.env`.
2. Fill required keys:
   - `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`
   - `JWT_SECRET`, `SESSION_SECRET`
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`

Backend will fail fast if critical keys are missing.

## 2) Local startup (recommended)

- API:
  - `python app/main.py`
- Frontend:
  - `cd fiam-frontend`
  - `npm install`
  - `npm run dev`

## 3) Docker startup

- `docker compose up --build`

Expected startup order:
- `db` -> `api` (healthcheck `/healthz`) -> `frontend`

Production profile:
- `docker compose -f docker-compose.prod.yml up --build -d`
- API serves with Gunicorn.
- `API_DEBUG` must remain `false`.
- Nginx is the single public entrypoint on port `80`.
- `GET /healthz` for liveness, `GET /readyz` for DB readiness.

HTTPS-ready profile:
- Put TLS cert files into `deploy/certs/`:
  - `deploy/certs/fullchain.pem`
  - `deploy/certs/privkey.pem`
- Run:
  - `docker compose -f docker-compose.prod.ssl.yml up --build -d`

## 4) Legacy password migration

Run once after deploying hashing migration:

- `python scripts/migrate_legacy_passwords.py`

This converts remaining plaintext passwords to bcrypt hashes.

## 4b) Preflight checks

Before production startup:

- `python scripts/preflight_check.py`

Checks:
- required env vars
- DB connectivity
- SMTP host/port reachability

## 4c) Post-deploy smoke checks

Set in `.env`:
- `SMOKE_BASE_URL`
- `SMOKE_USERNAME`
- `SMOKE_PASSWORD`

Run:
- `python scripts/smoke_post_deploy.py`

Or via make:
- `make smoke-post-deploy`
- `make smoke-post-deploy-strict`

Strict mode adds:
- authenticated `GET /api/me`
- `GET /api/invitations` when smoke account role is `SuperAdmin` or `CompanyAdmin`

## 5) ETL jobs monitoring

- Trigger ingestion via existing endpoint.
- Check job status:
  - `GET /api/data/jobs`

Job states:
- `queued`
- `running`
- `success`
- `failed`

Idempotency key format:
- `company_id:upload_batch_id`

## 6) CI

Pipeline file:
- `.github/workflows/ci.yml`

Runs:
- dependency install
- `pytest`
