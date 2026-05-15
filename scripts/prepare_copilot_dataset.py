"""
scripts/prepare_copilot_dataset.py
Tạo dataset QA từ dữ liệu mart thực của từng công ty.
Output: data/copilot_train.json + data/copilot_test.json (alpaca format)

Chạy: python scripts/prepare_copilot_dataset.py
"""
import json
import random
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))

DATA_DIR = ROOT / "data" / "companies"
OUT_DIR = ROOT / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SYSTEM_PROMPT = (
    "Bạn là AI Copilot FIAM — chuyên gia phân tích công nợ doanh nghiệp. "
    "Trả lời ngắn gọn, trọng tâm bằng tiếng Việt. "
    "Luôn dựa vào số liệu cụ thể. Đề xuất hành động nếu cần."
)

# ─── helpers ──────────────────────────────────────────────────────────────────

def fmt_bn(v: float) -> str:
    if v >= 1e9:
        return f"{v/1e9:.2f} tỷ"
    if v >= 1e6:
        return f"{v/1e6:.0f} triệu"
    return f"{v:,.0f} đ"


def load_mart(company_dir: Path) -> pd.DataFrame:
    for sub in ["mart", "data", ""]:
        p = company_dir / sub if sub else company_dir
        for f in p.glob("*.csv"):
            try:
                df = pd.read_csv(f)
                if {"customer_id", "total_sales", "total_payment"}.issubset(df.columns):
                    return df
            except Exception:
                continue
    return pd.DataFrame()


def latest_per_customer(df: pd.DataFrame) -> pd.DataFrame:
    if "month" in df.columns:
        return df.sort_values("month").groupby("customer_id").last().reset_index()
    return df.groupby("customer_id").last().reset_index()


def make_outstanding(df: pd.DataFrame, latest: pd.DataFrame) -> pd.DataFrame:
    cum = df.groupby("customer_id").agg(
        cum_sales=("total_sales", "sum"),
        cum_payment=("total_payment", "sum"),
    ).reset_index()
    cum["outstanding"] = (cum["cum_sales"] - cum["cum_payment"]).clip(lower=0)
    return latest.merge(cum[["customer_id", "outstanding", "cum_sales"]], on="customer_id", how="left")


def safe_name(row: Any) -> str:
    n = row.get("customer_name", None)
    if n is None or (isinstance(n, float) and pd.isna(n)):
        return f"KH-{row['customer_id']}"
    return str(n).strip() or f"KH-{row['customer_id']}"


# ─── QA generators (mỗi hàm trả list[dict] với instruction/input/output) ──────

def gen_overview(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0
    n_kh = len(latest)
    risk_col = "risk_score_100" if "risk_score_100" in latest.columns else None
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0

    answer = (
        f"Tổng công nợ chưa thu: {fmt_bn(total_out)}. "
        f"Tổng {n_kh} khách hàng, trong đó {high_risk} KH rủi ro cao (điểm ≥70). "
        f"Hành động ưu tiên: liên hệ {min(high_risk, 3)} KH có risk cao nhất."
    )
    questions = [
        "Tổng quan công nợ công ty hiện tại?",
        "Tình hình công nợ hôm nay thế nào?",
        "Báo cáo tóm tắt công nợ nhanh.",
        "Cho tôi cái nhìn tổng thể về công nợ.",
    ]
    if role == "accountant":
        questions += ["Công nợ hôm nay tôi cần biết gì?", "Tình trạng thu hồi tháng này?"]
    else:
        questions += ["Tổng quan tình hình công ty?", "Dashboard công nợ đang như thế nào?"]

    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "overview"}
            for q in questions]


def gen_top_risk(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    if "risk_score_100" not in latest.columns or "outstanding" not in latest.columns:
        return []
    top5 = latest.nlargest(5, "risk_score_100")
    lines = []
    for _, row in top5.iterrows():
        lines.append(
            f"• {safe_name(row)}: risk {int(row['risk_score_100'])}/100, "
            f"nợ {fmt_bn(float(row['outstanding']))}"
        )
    answer = "Top 5 KH rủi ro cao nhất:\n" + "\n".join(lines) + "\nƯu tiên liên hệ ngay nhóm này."

    questions = [
        "Khách hàng nào rủi ro cao nhất?",
        "Liệt kê top KH rủi ro.",
        "Ai đang có risk score cao?",
        "Nhóm khách hàng nguy hiểm nhất là ai?",
        "KH nào cần chú ý nhất về rủi ro?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "risk"}
            for q in questions]


def gen_overdue(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    if "collection_gap" not in latest.columns:
        return []
    od = latest[latest["collection_gap"] > 0].sort_values("collection_gap", ascending=False).head(5)
    if od.empty:
        answer = "Hiện không có khách hàng quá hạn đáng kể."
    else:
        lines = [
            f"• {safe_name(row)}: quá hạn {int(row['collection_gap'])} ngày, "
            f"nợ {fmt_bn(float(row.get('outstanding', 0)))}"
            for _, row in od.iterrows()
        ]
        answer = "KH quá hạn cần xử lý gấp:\n" + "\n".join(lines) + "\nGọi điện xác nhận cam kết thanh toán."

    questions = [
        "Khách hàng nào quá hạn cần gọi ngay?",
        "Ai chưa thanh toán đúng hạn?",
        "Danh sách KH trễ nợ.",
        "KH nào đang chây ì không trả?",
        "Hôm nay tôi nên gọi điện cho ai?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "overdue"}
            for q in questions]


def gen_action(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    if "outstanding" not in latest.columns:
        return []
    top3 = latest.nlargest(3, "outstanding")
    lines = [f"• Liên hệ {safe_name(row)}: nợ {fmt_bn(float(row['outstanding']))}" for _, row in top3.iterrows()]
    answer = (
        "Hành động ưu tiên hôm nay:\n"
        + "\n".join(lines)
        + "\n• Tạo việc nhắc nợ cho top 3 KH này."
    )
    questions = [
        "Tôi nên làm gì hôm nay?",
        "Hành động ưu tiên tiếp theo là gì?",
        "Bắt đầu từ đâu hôm nay?",
        "Việc gì cần xử lý gấp nhất?",
        "Kế toán nên làm gì hôm nay?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "action"}
            for q in questions]


def gen_forecast(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    if "total_payment" not in df.columns or "month" not in df.columns:
        return []
    monthly = df.groupby("month")["total_payment"].sum()
    if len(monthly) < 3:
        return []
    avg = float(monthly.tail(3).mean())
    answer = (
        f"Dự báo dòng tiền 30 ngày tới: khoảng {fmt_bn(avg)} "
        f"(dựa trên trung bình 3 tháng gần nhất). "
        f"Thực tế phụ thuộc tiến độ thu hồi các KH hiện tại."
    )
    questions = [
        "Dự báo dòng tiền 30 ngày tới?",
        "Tháng sau thu về bao nhiêu?",
        "Tiền về tháng tới dự kiến?",
        "Forecast thu tiền kỳ tới?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "forecast"}
            for q in questions]


def gen_revenue(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    if "total_sales" not in df.columns:
        return []
    total = float(df["total_sales"].sum())
    n_months = df["month"].nunique() if "month" in df.columns else 1
    avg = total / max(n_months, 1)
    answer = (
        f"Tổng doanh thu tích lũy: {fmt_bn(total)}. "
        f"Trung bình tháng: {fmt_bn(avg)}."
    )
    questions = [
        "Doanh thu tổng cộng là bao nhiêu?",
        "Doanh số bán hàng hiện tại?",
        "Tổng bán hàng tích lũy?",
        "Revenue công ty tháng này?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "revenue"}
            for q in questions]


def gen_debt_trend(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    if "total_payment" not in df.columns or "month" not in df.columns:
        return []
    monthly = df.groupby("month")["total_payment"].sum().sort_index()
    if len(monthly) < 2:
        return []
    last_v, prev_v = float(monthly.iloc[-1]), float(monthly.iloc[-2])
    pct = (last_v - prev_v) / max(prev_v, 1) * 100
    direction = "TĂNG" if pct > 0 else "GIẢM"
    answer = (
        f"Thu tiền tháng mới nhất {direction} {abs(pct):.1f}% so với tháng trước "
        f"({fmt_bn(last_v)} vs {fmt_bn(prev_v)}). "
        + ("Tốt — duy trì đà thu hồi." if pct > 0 else "Cần đẩy mạnh thu hồi ngay.")
    )
    questions = [
        "Công nợ đang tăng hay giảm?",
        "Xu hướng thu tiền tháng này?",
        "Tại sao công nợ thay đổi?",
        "So sánh thu tiền tháng này với tháng trước?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "trend"}
            for q in questions]


def gen_strategy(df: pd.DataFrame, latest: pd.DataFrame, role: str) -> list[dict]:
    answer = (
        "5 chiến lược giảm công nợ:\n"
        "1. Phân loại KH theo risk score — ưu tiên thu hồi từ nhóm ≥70 điểm.\n"
        "2. Gửi email nhắc nợ tự động 7 ngày trước hạn.\n"
        "3. Thỏa thuận lịch trả dần với KH nợ lớn.\n"
        "4. Hạn chế bán chịu KH có collection_gap > 30 ngày.\n"
        "5. Review tháng: đối chiếu công nợ vs cam kết thanh toán."
    )
    questions = [
        "Làm thế nào để giảm công nợ?",
        "Chiến lược thu hồi công nợ hiệu quả?",
        "Gợi ý cách cải thiện tình hình công nợ?",
        "Phương án giảm nợ quá hạn?",
    ]
    return [{"instruction": q, "input": "", "output": answer, "role": role, "category": "strategy"}
            for q in questions]


# ─── main ─────────────────────────────────────────────────────────────────────

def build_alpaca_entry(item: dict) -> dict:
    return {
        "instruction": item["instruction"],
        "input": item.get("input", ""),
        "output": item["output"],
        "system": SYSTEM_PROMPT,
        "metadata": {
            "role": item.get("role", "accountant"),
            "category": item.get("category", "general"),
        },
    }


def main():
    all_samples: list[dict] = []
    company_dirs = sorted([d for d in DATA_DIR.iterdir() if d.is_dir()])

    if not company_dirs:
        print(f"[warn] Không tìm thấy company dir trong {DATA_DIR}")
        company_dirs = []

    generators = [gen_overview, gen_top_risk, gen_overdue, gen_action,
                  gen_forecast, gen_revenue, gen_debt_trend, gen_strategy]

    for cdir in company_dirs:
        df = load_mart(cdir)
        if df.empty:
            print(f"[skip] {cdir.name} — không có mart CSV hợp lệ")
            continue
        latest = latest_per_customer(df)
        latest = make_outstanding(df, latest)
        print(f"[ok]   {cdir.name}: {len(df)} rows, {len(latest)} KH")

        for role in ["admin", "accountant"]:
            for gen_fn in generators:
                try:
                    samples = gen_fn(df, latest, role)
                    all_samples.extend(samples)
                except Exception as e:
                    print(f"  [warn] {gen_fn.__name__} failed for {cdir.name}: {e}")

    # Thêm generic QA không phụ thuộc data
    generic = [
        {
            "instruction": "AI Copilot FIAM là gì?",
            "input": "",
            "output": "AI Copilot FIAM là trợ lý phân tích công nợ thông minh — giúp bạn hiểu tình hình tài chính, xác định rủi ro và đề xuất hành động thu hồi ưu tiên.",
            "role": "admin",
            "category": "general",
        },
        {
            "instruction": "Kế toán cần làm gì khi KH quá hạn 30 ngày?",
            "input": "",
            "output": "Khi KH quá hạn 30 ngày: (1) Gọi điện xác nhận lý do chưa thanh toán, (2) Gửi email nhắc kèm sao kê, (3) Tạo task theo dõi với deadline 7 ngày, (4) Báo cáo lên quản lý nếu không phản hồi.",
            "role": "accountant",
            "category": "action",
        },
    ]
    for g in generic:
        all_samples.append(g)

    # Format alpaca
    dataset = [build_alpaca_entry(s) for s in all_samples]
    random.seed(42)
    random.shuffle(dataset)

    n_test = max(1, int(len(dataset) * 0.1))
    test_set = dataset[:n_test]
    train_set = dataset[n_test:]

    (OUT_DIR / "copilot_train.json").write_text(
        json.dumps(train_set, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "copilot_test.json").write_text(
        json.dumps(test_set, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n✅ Dataset: {len(train_set)} train / {len(test_set)} test")
    print(f"   → data/copilot_train.json, data/copilot_test.json")


if __name__ == "__main__":
    main()
