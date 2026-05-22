# Changelog

All notable changes to **FIAM PRO** are documented here.  
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [Unreleased]

### Changed — Streamlit decoupling (2026-05-22)

- **Primary UI:** React `fiam-frontend/` — production (Docker/nginx) and local dev
- Legacy Streamlit UI archived to `archive/legacy_streamlit/streamlit_app.py` (was `app/streamlit_app.py`, `app/pages/`)
- `streamlit` and `plotly` removed from API/Docker runtime (`requirements.data.txt`); optional via `requirements.legacy-streamlit.txt` + `make dashboard`
- Login API `redirect_url` and public config use `FRONTEND_URL` (React routes, not Streamlit)
- Docs aligned: `ARCHITECTURE.md`, `RUNBOOK.md`, `ROADMAP.md`, `KNOWN_ISSUES.md`, `PROJECT_RULES.md`, `CHANGELOG.md`

---

## [3.0.0] — 2026-05-16

### Sprint 5 · Release Prep & QA

#### Added
- `CHANGELOG.md` (this file) — R1
- `fiam-frontend/Dockerfile` multi-stage production build (Node build → Nginx static) — R2
- `fiam-frontend/nginx-spa.conf` SPA fallback routing — R2
- `tests/test_ml_model_units.py` — 20 unit tests for `ml_model_service` pure functions — QA1
- `tests/test_shap_service.py` — 22 unit tests for `shap_service` with mocked I/O — QA1
- `tests/conftest.py` — shared sys.path fixture for test suite — QA1
- `pytest-cov==5.0.0`, `pytest-mock==3.14.0`, `ruff==0.6.0` to `requirements.txt` — QA1/QA3
- `.coveragerc` — coverage source = `app/services`, threshold ≥ 70 % — QA1
- `ruff.toml` — Python linting (E/F/W rules, `line-length = 120`) — QA3
- CI jobs `lint-backend`, `lint-frontend`, `test` running in parallel — QA2

#### Changed
- `pytest.ini` — added `--cov --cov-report=term-missing --cov-fail-under=70` — QA1
- `.github/workflows/ci.yml` — expanded from 1-job smoke test to 3-job pipeline — QA2
- `docker-compose.prod.yml` — frontend replaced with production build image; Gunicorn `--timeout 120`; `service_healthy` dependency for Nginx — R2
- `deploy/nginx/default.conf` — frontend upstream changed from dev server `:5173` to static Nginx `:80` — R2
- `deploy/nginx/default.ssl.conf` — same frontend upstream fix for HTTPS profile — R2
- `RUNBOOK.md` — updated CI section; added VITE_API_URL note; Sprint 5 features — R3

#### Fixed
- Integration tests (`test_etl_pipeline`, `test_leakage`, `test_business_logic`) now skip gracefully in CI when data files are absent — QA1

---

### Sprint 4 · Medium-Priority Hardening (M1–M4)

#### Added
- **M1** XLSX export endpoint (`?format=xlsx`) generating 3-sheet workbook (KPI / Top Rủi Ro / Nhiệm vụ) via `openpyxl`
- **M1** Frontend "Xuất Excel" button in `AICopilotBox`; `downloadExportSummaryXlsx()` service + `useExportSummaryXlsx()` hook
- **M2** `_assert_role()` guard helper in `dashboard_api.py`; applied to `post_task_custom`, `post_tasks_recovery_batch`, `export_dashboard_summary`
- **M4** `_cleanup_expired_sessions()` — hourly piggyback cleanup of stale DB sessions, triggered on every login

#### Changed
- **M3** `ml_model_service` — `_load_model`, `_load_gold`, `_load_shap` now track `st_mtime` and hot-reload on file change without service restart

---

### Sprint 3 · Data Quality & Email Fixes (H4–H7)

#### Added
- **H5** NaN / Inf logging per feature column during model training (`train_model_v2.py`)
- **H6** Temporal-leakage guard: raises `ValueError` if `train_max >= test_min` (`train_model_v2.py`)
- **H6** Feature-name guard: raises `ValueError` if any selected feature contains `next` or `lead` (`build_modeling_dataset_v2.py`)

#### Changed
- **H4** `bronze_khach_hang.py` — `customer_id` normalized with `F.upper(F.trim(...))`, null rows filtered, duplicate warning logged
- **H4** `gold_features_from_invoices.py` — `fillna(0.0)` + per-column Inf replacement after feature computation
- **H7** `auth_api.py` — import switched from frozen-config `services.email_service` to `email_service` (reads config at call time)
- **H7** `invitation_service.py` — `smtp_config_status()` diagnostic call wrapped in `try/except`
- **H7** `app/services/email_service.py` — marked deprecated; frozen-config wrapper kept for legacy archive compat only (Flask runtime uses `email_service.py`)

---

### Sprint 2 · Analytics Enhancement (H1–H3)

#### Added
- **H1** `POST /dashboard/simulation` — returns 3 presets (conservative / moderate / aggressive) + custom scenario; each includes 5-bar waterfall breakdown
- **H2** `WaterfallChart.tsx` — Recharts stacked `BarChart` with transparent spacer bars and per-bar color
- **H2** `ScenarioSimulationPanel.tsx` rewritten — 4-tab layout (preset × 3 + custom), comparison table, `ScenarioCard` sub-component
- **H3** `shap_service.py` — `get_global_bar_data`, `get_beeswarm_data`, `get_dependence_data` per tenant
- **H3** `SHAPGlobalBarChart.tsx` — horizontal bar chart sorted by `mean_abs_shap`, red/blue coloring
- **H3** `SHAPBeeswarmPlot.tsx` — `ScatterChart` (y = feature index, x = SHAP value), quartile coloring
- **H3** SHAP tab in `AnalyticsRiskPage.tsx`

#### Changed
- `dashboard.service.ts` — added `getSHAPGlobal`, `getSHAPBeeswarm`, `getSHAPDependence`
- `useDashboard.ts` — added `useSHAPGlobal`, `useSHAPBeeswarm` query hooks
- `types/dashboard.ts` — added `WaterfallPoint`, `ScenarioResult`, `SimulationResponse`, SHAP types

---

### Sprint 1 · Stability Fixes (C1–C6)

#### Fixed
- **C1** Multi-worker safe session cleanup (Gunicorn fork-safety)
- **C2** DB connection pool leak on unclosed cursors
- **C3** ETL job store thread-safety (`filelock`)
- **C4** `VITE_API_URL` defaulted to `/api` to avoid hardcoded `localhost:5000` in prod
- **C5** `DB_HOST` defaults to Docker service name `db` instead of `127.0.0.1`
- **C6** MISA Excel header row detection in upload parser

---

## [2.x] — Pre-Sprint History

See `git log` for full pre-3.0 history.

Key milestones leading into 3.0:
- Multi-tenant Bronze/Silver/Gold pipeline with `--company-id`
- Hybrid risk scoring mart
- Company Admin dashboard & workspace routing
- Phase 5 enrichment pipeline (`POST /run-enrichment`)
