"""Legacy Streamlit data scoping — not imported by Flask API runtime."""
import streamlit as st
import pandas as pd


def filter_by_role(df):
    if df is None or df.empty:
        return pd.DataFrame()

    role = st.session_state.get("role", "")
    username = st.session_state.get("username", "")
    user_id = st.session_state.get("user_id")
    company = st.session_state.get("company", {})
    company_id = company.get("id")

    # SuperAdmin xem toàn hệ thống
    if role == "SuperAdmin":
        return df

    # Lọc theo công ty nếu dashboard có company_id
    if company_id and company_id != "ALL" and "company_id" in df.columns:
        df = df[df["company_id"] == company_id]

    # CompanyAdmin và Manager xem toàn bộ công ty
    if role in ["CompanyAdmin", "Manager"]:
        return df

    # Accountant chỉ xem khách được giao
    if role == "Accountant":
        if "assigned_user_id" in df.columns:
            return df[df["assigned_user_id"] == user_id]

        if "assigned_collector" in df.columns:
            return df[df["assigned_collector"] == username]

        return df.iloc[0:0]

    return df.iloc[0:0]