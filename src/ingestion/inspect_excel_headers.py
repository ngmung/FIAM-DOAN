import os
import pandas as pd

LANDING_DIR = "data/landing"

files = [
    "Hoa_don.xlsx",
    "Ban_hang.xlsx",
    "Thu_tien_gui.xlsx",
    "Thu_tien_mat.xlsx",
    "Danh_sach_khach_hang.xlsx",
    "Phan tich cong no phai thu theo tuoi no.xlsx",
]

for file_name in files:
    path = os.path.join(LANDING_DIR, file_name)
    print("\n" + "=" * 80)
    print("FILE:", file_name)

    for skip in [0, 1, 2, 3]:
        try:
            df = pd.read_excel(path, skiprows=skip)
            print(f"\n--- skiprows={skip} ---")
            print("shape:", df.shape)
            print("columns:", list(df.columns))
            print(df.head(3))
        except Exception as e:
            print(f"\n--- skiprows={skip} ---")
            print("ERROR:", e)