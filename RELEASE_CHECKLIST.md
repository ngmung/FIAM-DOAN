# FIAM Release Checklist

## 1) Pre-release validation

- [ ] Pull latest code and verify clean working tree.
- [ ] Copy `.env.example` to `.env` and fill required production values.
- [ ] Run preflight:
  - `python scripts/preflight_check.py`
- [ ] Run tests:
  - `python -m pytest`

## 2) Security and auth checks

- [ ] Confirm `FIAM_ENV=production`.
- [ ] Confirm `API_DEBUG=false`.
- [ ] Confirm `JWT_SECRET` and `SESSION_SECRET` are non-default and strong.
- [ ] Confirm SMTP credentials are valid.
- [ ] Run one-time password migration (if needed):
  - `python scripts/migrate_legacy_passwords.py`

## 3) Deployment (HTTP or HTTPS)

### HTTP profile
- [ ] Deploy:
  - `docker compose -f docker-compose.prod.yml up --build -d`
- [ ] Verify:
  - `GET /healthz` => 200
  - `GET /readyz` => 200

### HTTPS profile
- [ ] Place cert files:
  - `deploy/certs/fullchain.pem`
  - `deploy/certs/privkey.pem`
- [ ] Deploy:
  - `docker compose -f docker-compose.prod.ssl.yml up --build -d`
- [ ] Verify HTTPS endpoint:
  - `https://<domain>/healthz`
  - `https://<domain>/readyz`

## 4) Post-deploy smoke checks

- [ ] Set smoke env in `.env`:
  - `SMOKE_BASE_URL`
  - `SMOKE_USERNAME`
  - `SMOKE_PASSWORD`
- [ ] Run automatic smoke:
  - `python scripts/smoke_post_deploy.py`
  - `python scripts/smoke_post_deploy.py --strict`
- [ ] Register/invite flow sends email successfully.
- [ ] Upload -> ETL job appears in `/api/data/jobs`.
- [ ] Dashboard loads for at least one tenant without errors.

## 5) Rollback readiness

- [ ] Keep previous image tags available.
- [ ] Prepare rollback command:
  - `docker compose -f docker-compose.prod.yml down`
  - redeploy previous known-good image/commit.
- [ ] Verify DB backup is available before high-risk releases.
