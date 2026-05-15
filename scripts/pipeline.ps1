# Chay pipeline FIAM tren Windows khong can lenh "make".
# Vi du: .\\scripts\\pipeline.ps1 -Target train
# Targets: api, data, bronze, silver, gold, train, benchmark, scale, pipeline, pipeline-lite, test-spark, help

param(
    [ValidateSet("help","api","data","bronze","silver","gold","train","export-mart","benchmark","scale","pipeline","pipeline-lite","test-spark")]
    [string]$Target = "help"
)

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:PYTHONPATH = $Root
$py = if ($env:PYTHON) { $env:PYTHON } else { "python" }

function Invoke-Py {
    param([string[]]$Args)
    & $py @Args
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

switch ($Target) {
    "help" {
        Write-Host "Working directory: $Root"
        Write-Host "Targets: api data bronze silver gold train export-mart benchmark scale pipeline pipeline-lite test-spark"
        Write-Host "Vi du: .\scripts\pipeline.ps1 -Target silver"
    }
    "api" { Set-Location "$Root\app"; Invoke-Py "api/auth_api.py" }
    "data" { Invoke-Py "src/data_generation/generate_data.py" }
    "bronze" { Invoke-Py "src/bronze/ingest_invoices.py" }
    "silver" { Invoke-Py "src/silver/silver_from_invoices.py" }
    "gold" { Invoke-Py "src/gold/gold_features_from_invoices.py" }
    "train" { Invoke-Py "src/modeling/train_risk_model.py" }
    "export-mart" { Invoke-Py "src/marts/export_tenant_mart_from_invoices.py" }
    "benchmark" { Invoke-Py "notebooks/benchmark_spark_vs_pandas.py" }
    "scale" { Invoke-Py "notebooks/scale_test_spark_vs_pandas.py" }
    "test-spark" { Invoke-Py "src/test_spark_read.py" }
    "pipeline" {
        Invoke-Py "src/data_generation/generate_data.py"
        Invoke-Py "src/bronze/ingest_invoices.py"
        Invoke-Py "src/silver/silver_from_invoices.py"
        Invoke-Py "src/gold/gold_features_from_invoices.py"
        Invoke-Py "src/modeling/train_risk_model.py"
        Invoke-Py "src/marts/export_tenant_mart_from_invoices.py"
    }
    "pipeline-lite" {
        Invoke-Py "src/silver/silver_from_invoices.py"
        Invoke-Py "src/gold/gold_features_from_invoices.py"
        Invoke-Py "src/modeling/train_risk_model.py"
        Invoke-Py "src/marts/export_tenant_mart_from_invoices.py"
    }
}
