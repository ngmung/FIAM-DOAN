from pyspark.sql import functions as F


def standardize_text_column(col_name: str):
    return F.upper(F.trim(F.regexp_replace(F.col(col_name), r"\s+", " ")))


def safe_to_double(col_name: str):
    """
    Chuyển chuỗi số có thể chứa dấu phẩy ngăn cách thành double.
    """
    return F.regexp_replace(F.col(col_name).cast("string"), ",", "").cast("double")


def add_month_column(df, date_col: str, month_col: str = "month"):
    return df.withColumn(month_col, F.date_format(F.col(date_col), "yyyy-MM"))