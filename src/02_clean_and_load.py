"""Day 2: clean the Telco churn data, save processed CSV, load SQLite,
run the SQL KPI queries, and cross-check SQL vs Python (SRS FR-07).

Run from the project root:
    python src/02_clean_and_load.py
"""
import sqlite3
from pathlib import Path

import pandas as pd

RAW = Path("data/raw/WA_Fn-UseC_-Telco-Customer-Churn.csv")
PROCESSED = Path("data/processed/customers_clean.csv")
DB = Path("data/processed/churn.db")
SQL_FILE = Path("sql/01_churn_analysis.sql")

df = pd.read_csv(RAW)
print(f"Loaded raw: {df.shape[0]} rows, {df.shape[1]} columns")

# --- Validations (report, never silently drop) ---
assert df["customerID"].duplicated().sum() == 0, "Duplicate customerIDs found"
assert set(df["Churn"].unique()) <= {"Yes", "No"}, "Unexpected Churn values"
assert (df["MonthlyCharges"] >= 0).all() and (df["tenure"] >= 0).all()

# --- Cleaning ---
# TotalCharges arrives as text. 11 blanks, all tenure=0 (not billed yet),
# so filling 0 is the truthful value, not a guess.
df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce")
blanks = int(df["TotalCharges"].isna().sum())
assert (df.loc[df["TotalCharges"].isna(), "tenure"] == 0).all()
df["TotalCharges"] = df["TotalCharges"].fillna(0)
print(f"TotalCharges: converted to numeric, {blanks} blanks (tenure=0) filled with 0")

# Trim whitespace in text columns.
for col in df.select_dtypes(include="object").columns:
    df[col] = df[col].str.strip()

# --- Derived columns used by dashboard/model ---
df["churn_flag"] = (df["Churn"] == "Yes").astype(int)
df["tenure_band"] = pd.cut(
    df["tenure"],
    bins=[-1, 6, 12, 24, 48, float("inf")],
    labels=["0-6 months", "7-12 months", "13-24 months", "25-48 months", "49+ months"],
)

PROCESSED.parent.mkdir(parents=True, exist_ok=True)
df.to_csv(PROCESSED, index=False)
print(f"Saved processed: {PROCESSED} ({df.shape[0]} rows, {df.shape[1]} columns)")

# --- Load SQLite and run SQL KPIs ---
conn = sqlite3.connect(DB)
df.drop(columns=["tenure_band"]).to_sql("customers", conn, if_exists="replace", index=False)
print(f"Loaded SQLite table 'customers' in {DB}")

statements = [s.strip() for s in SQL_FILE.read_text().split(";") if s.strip()]
sql_results = []
for i, stmt in enumerate(statements, start=1):
    result = pd.read_sql_query(stmt, conn)
    sql_results.append(result)
    print(f"\n--- SQL query {i} ---")
    print(result.to_string(index=False))
conn.close()

# --- Cross-check SQL vs Python (SRS FR-07) ---
kpi = sql_results[0].iloc[0]
py_churn_rate = round(100 * df["churn_flag"].mean(), 2)
py_revenue_at_risk = round(df.loc[df["Churn"] == "Yes", "MonthlyCharges"].sum(), 2)
assert int(kpi["total_customers"]) == len(df)
assert float(kpi["churn_rate_pct"]) == py_churn_rate
assert float(kpi["revenue_at_risk"]) == py_revenue_at_risk
print(f"\nCross-check PASSED: SQL churn {kpi['churn_rate_pct']}% = Python {py_churn_rate}%; "
      f"revenue at risk {kpi['revenue_at_risk']} = {py_revenue_at_risk}")
