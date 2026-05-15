"""Quick check: doanh thu vs cong no."""
import pandas as pd

sales = pd.read_parquet("data/bronze/bronze_ban_hang")
cong_no = pd.read_parquet("data/bronze/bronze_cong_no")

print("=" * 60)
print("DOANH THU (bronze_ban_hang)")
print("=" * 60)
total_sales = sales["sale_amount"].sum()
print(f"Tổng doanh thu toàn kỳ: {total_sales:>20,.0f} VND")
print(f"Số tháng:               {sales['month'].nunique():>20}")
print(f"Số khách hàng:          {sales['customer_name_std'].nunique():>20}")
print(f"Doanh thu TB/tháng:     {total_sales / sales['month'].nunique():>20,.0f} VND")

print()
print("=" * 60)
print("CÔNG NỢ (bronze_cong_no, snapshot 31/12/2025)")
print("=" * 60)
total_debt = cong_no["total_debt"].sum()
print(f"Tổng dư nợ:             {total_debt:>20,.0f} VND")
print(f"Số KH có nợ:            {(cong_no['total_debt'] > 0).sum():>20}")
print(f"Nợ TB/KH:               {total_debt / max((cong_no['total_debt'] > 0).sum(), 1):>20,.0f} VND")

print()
print("=" * 60)
print("PHÂN LOẠI THEO MÃ ĐẦU")
print("=" * 60)
cong_no_copy = cong_no.copy()
cong_no_copy["type"] = cong_no_copy["customer_code"].str[:3]
group = cong_no_copy.groupby("type").agg(
    so_dong=("customer_code", "count"),
    tong_no=("total_debt", "sum")
).sort_values("tong_no", ascending=False)
print(group.to_string())

print()
print("=" * 60)
print("TỶ LỆ NỢ / DOANH THU")
print("=" * 60)
ratio = total_debt / total_sales * 100 if total_sales > 0 else 0
print(f"Nợ / Doanh thu toàn kỳ: {ratio:.1f}%")
months = sales["month"].nunique()
days_outstanding = total_debt / (total_sales / months / 30) if total_sales > 0 else 0
print(f"DSO (Days Sales Outstanding): ~{days_outstanding:.0f} ngày")

print()
print("=" * 60)
print("TOP 5 KH CÓ NỢ CAO NHẤT")
print("=" * 60)
top5 = cong_no.nlargest(5, "total_debt")[["customer_code", "customer_name", "total_debt"]]
print(top5.to_string(index=False))