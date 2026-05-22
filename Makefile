# ══════════════════════════════════════════════════════
# FIAM Analytics Pipeline — End-to-End
# Chạy: make all
# ══════════════════════════════════════════════════════

PYTHON = python
PYTHONPATH = .

.PHONY: all data etl bronze silver gold train shap serve test benchmark dashboard clean \
        preflight migrate-passwords smoke-post-deploy smoke-post-deploy-strict prod-up prod-down prod-up-ssl prod-down-ssl prod-logs

# ── Toàn bộ pipeline ──────────────────────────────────
all: data etl train serve
	@echo "✅ Pipeline hoàn thành!"

# ── Bước 1: Sinh dữ liệu ─────────────────────────────
data:
	@echo "⏳ [1/5] Sinh dữ liệu 360k dòng..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/data_generation/generate_data.py
	@echo "✅ Dữ liệu đã sinh xong"

# ── Bước 2: Spark ETL ────────────────────────────────
etl: bronze silver gold
	@echo "✅ ETL hoàn thành: Bronze → Silver → Gold"

bronze:
	@echo "⏳ [2/5] Bronze layer..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/bronze/ingest_invoices.py

silver:
	@echo "⏳ [3/5] Silver layer..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/silver/silver_from_invoices.py

gold:
	@echo "⏳ [4/5] Gold layer + Feature Engineering..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/gold/gold_features_from_invoices.py

# ── Bước 3: Train models ─────────────────────────────
train:
	@echo "⏳ [5/5] Train ML models..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/modeling/train_risk_model.py
	@echo "✅ Models trained + logged to MLflow"

# ── Bước 4: SHAP ─────────────────────────────────────
shap:
	@echo "⏳ SHAP analysis..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/modeling/shap_analysis.py

# ── Bước 5: Serve ────────────────────────────────────
serve:
	@echo "⏳ Building serving tables..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) src/marts/export_risk_dashboard_table.py
	@echo "✅ Serving tables ready"

# ── Test ─────────────────────────────────────────────
test:
	@echo "⏳ Running tests..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m pytest
	@echo "✅ Tests passed"

# ── Benchmark ────────────────────────────────────────
benchmark:
	@echo "⏳ Benchmark Spark vs Pandas..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) notebooks/benchmark_spark_vs_pandas.py

# ── Legacy Streamlit UI (archived — React is the primary frontend) ──
dashboard:
	@echo "⏳ Starting legacy Streamlit UI from archive/legacy_streamlit/ ..."
	@echo "    Primary UI: cd fiam-frontend && npm run dev"
	@echo "    Requires: pip install -r requirements.legacy-streamlit.txt"
	PYTHONPATH=$(PYTHONPATH) streamlit run archive/legacy_streamlit/streamlit_app.py

# ── Clean ────────────────────────────────────────────
clean:
	@echo "⏳ Cleaning data layers..."
	rm -rf data/bronze data/silver data/gold data/modeling
	@echo "✅ Cleaned"

# ── Production ops ────────────────────────────────────
preflight:
	@echo "⏳ Running production preflight checks..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) scripts/preflight_check.py
	@echo "✅ Preflight checks passed"

migrate-passwords:
	@echo "⏳ Migrating legacy plaintext passwords..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) scripts/migrate_legacy_passwords.py
	@echo "✅ Password migration completed"

smoke-post-deploy:
	@echo "⏳ Running post-deploy smoke checks..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) scripts/smoke_post_deploy.py
	@echo "✅ Post-deploy smoke checks passed"

smoke-post-deploy-strict:
	@echo "⏳ Running strict post-deploy smoke checks..."
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) scripts/smoke_post_deploy.py --strict
	@echo "✅ Strict post-deploy smoke checks passed"

prod-up: preflight
	@echo "⏳ Starting production stack (HTTP)..."
	docker compose -f docker-compose.prod.yml up --build -d
	@echo "✅ Production stack started on port 80 (nginx)"

prod-down:
	@echo "⏳ Stopping production stack (HTTP)..."
	docker compose -f docker-compose.prod.yml down
	@echo "✅ Production stack stopped"

prod-up-ssl: preflight
	@echo "⏳ Starting production stack (HTTPS)..."
	docker compose -f docker-compose.prod.ssl.yml up --build -d
	@echo "✅ HTTPS production stack started on ports 80/443"

prod-down-ssl:
	@echo "⏳ Stopping production stack (HTTPS)..."
	docker compose -f docker-compose.prod.ssl.yml down
	@echo "✅ HTTPS production stack stopped"

prod-logs:
	@echo "⏳ Tailing production API logs..."
	docker compose -f docker-compose.prod.yml logs -f api