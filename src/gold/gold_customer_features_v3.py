import argparse
import sys
from pathlib import Path

from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

LEGACY_IN_PATH = "data/gold/gold_customer_features_v2"
LEGACY_OUT_PATH = "data/gold/gold_customer_features_v3"


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_IN_PATH, LEGACY_OUT_PATH
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_gold_dir
        gold = get_gold_dir(company_id)
        return (
            str(gold / "gold_customer_features_v2"),
            str(gold / "gold_customer_features_v3"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        gold = _root / "data" / "companies" / company_id / "gold"
        return (
            str(gold / "gold_customer_features_v2"),
            str(gold / "gold_customer_features_v3"),
        )


def main():
    parser = argparse.ArgumentParser(description="Gold layer: customer features v3")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    in_path, out_path = _resolve_paths(company_id)

    if company_id:
        print(f"[gold_features_v3] company_id={company_id}")
    else:
        print("[gold_features_v3] No company_id — using legacy global paths")
    print(f"[gold_features_v3] in ={in_path}")
    print(f"[gold_features_v3] out={out_path}")

    if not Path(in_path).exists():
        print(
            f"ERROR: gold_customer_features_v2 không tồn tại: {in_path}\n"
            f"Hãy chạy gold_customer_features_v2.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    spark = create_spark("gold_features_v3")

    df = spark.read.parquet(in_path)

    w_all = (
        Window.partitionBy("customer_name_std")
        .orderBy("month")
        .rowsBetween(Window.unboundedPreceding, 0)
    )

    # ── Cumulative features ──────────────────────────────────────────
    df = df.withColumn("cum_sales", F.sum("total_sales").over(w_all))
    df = df.withColumn("cum_payment", F.sum("total_payment").over(w_all))

    # collection_gap = tổng nợ lũy kế chưa thu được
    # Định nghĩa: cum_sales - cum_payment
    # > 0: còn nợ chưa thu   |   < 0: thu nhiều hơn bán (trả nợ cũ)
    df = df.withColumn("collection_gap", F.col("cum_sales") - F.col("cum_payment"))

    df = df.withColumn(
        "collection_gap_pos",
        F.when(F.col("collection_gap") > 0, F.col("collection_gap")).otherwise(F.lit(0.0))
    )
    df = df.withColumn(
        "collection_gap_neg",
        F.when(F.col("collection_gap") < 0, F.abs(F.col("collection_gap"))).otherwise(F.lit(0.0))
    )

    # ── FIX 1: Cap payment_ratio về [0, 1] ──────────────────────────
    # payment_ratio > 1 xảy ra khi KH trả nợ cũ → bình thường về nghiệp vụ
    # nhưng nếu để nguyên model sẽ bị méo vì dominate toàn bộ feature space
    df = df.withColumn(
        "payment_ratio_3m_capped",
        F.when(F.col("payment_ratio_3m_avg") > 1, F.lit(1.0))
         .when(F.col("payment_ratio_3m_avg") < 0, F.lit(0.0))
         .otherwise(F.col("payment_ratio_3m_avg"))
    )

    # payment_ratio tháng hiện tại cũng cần cap
    df = df.withColumn(
        "payment_ratio_capped",
        F.when(F.col("payment_ratio") > 1, F.lit(1.0))
         .when(F.col("payment_ratio") < 0, F.lit(0.0))
         .otherwise(F.col("payment_ratio"))
    )

    # ── FIX 2: Log transform để xử lý scale lớn ─────────────────────
    # collection_gap trung bình 76 triệu, max 1.38 tỷ → cần log để normalize
    df = df.withColumn("log_total_sales", F.log1p(F.col("total_sales")))
    df = df.withColumn("log_total_payment", F.log1p(F.col("total_payment")))
    df = df.withColumn("log_collection_gap_pos", F.log1p(F.col("collection_gap_pos")))
    df = df.withColumn("log_gap_3m_avg", F.log1p(F.abs(F.col("gap_3m_avg"))))
    df = df.withColumn("log_sales_3m_sum", F.log1p(F.col("sales_3m_sum")))
    df = df.withColumn("log_payment_3m_sum", F.log1p(F.col("payment_3m_sum")))

    # ── FIX 3: Rule-based chỉ để tham khảo, KHÔNG đưa vào model ─────
    # risk_signal_rule_based: flag đơn giản để debug/so sánh
    df = df.withColumn(
        "risk_signal_rule_based",
        F.when(
            (F.col("collection_gap_pos") > 1e7) |
            (F.col("months_no_payment_3m") >= 3),
            1
        ).otherwise(0)
    )

    # risk_hint_rule_based: heuristic score để so sánh với ML score
    # Giữ nguyên nhưng cap về [0, 1] để cùng thang đo
    raw_hint = (
        F.col("log_collection_gap_pos") / F.lit(25.0) * F.lit(0.5) +
        (F.lit(1.0) - F.col("payment_ratio_3m_capped")) * F.lit(0.3) +
        F.col("months_no_payment_3m") / F.lit(3.0) * F.lit(0.2)
    )
    df = df.withColumn(
        "risk_hint_rule_based",
        F.when(raw_hint > 1.0, F.lit(1.0))
         .when(raw_hint < 0.0, F.lit(0.0))
         .otherwise(raw_hint)
    )

    df.write.mode("overwrite").parquet(out_path)
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
