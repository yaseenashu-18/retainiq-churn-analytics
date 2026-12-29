"""Day 1: load the Telco churn data and profile it.

Run from the project root:
    python src/01_eda.py
"""
import pandas as pd

PATH = "data/raw/WA_Fn-UseC_-Telco-Customer-Churn.csv"

df = pd.read_csv(PATH)

print("Shape (rows, columns):", df.shape)
print("\nColumns:\n", list(df.columns))
print("\nData types:\n", df.dtypes)
print("\nMissing values per column:\n", df.isna().sum())
print("\nDuplicate customerIDs:", df["customerID"].duplicated().sum())

# TotalCharges is stored as text; blanks become NaN after conversion.
df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce")
print("\nBlank TotalCharges rows:", df["TotalCharges"].isna().sum())

print("\nChurn counts:\n", df["Churn"].value_counts())
print("\nChurn rate %:", round(100 * (df["Churn"] == "Yes").mean(), 2))

print("\nMonthly revenue at risk (churned customers):",
      round(df.loc[df["Churn"] == "Yes", "MonthlyCharges"].sum(), 2))

print("\nFirst 5 rows:\n", df.head())
