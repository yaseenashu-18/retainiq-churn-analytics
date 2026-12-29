"""Day 3: EDA charts with one-line insights.

Run from the project root:
    python src/03_eda_charts.py
Charts are saved to reports/charts/.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

RED, TEAL, GREY, INK = "#D64545", "#0E7C7B", "#8A97A5", "#1A2B3C"
OUT = Path("reports/charts")
OUT.mkdir(parents=True, exist_ok=True)

df = pd.read_csv("data/processed/customers_clean.csv")
overall = 100 * df["churn_flag"].mean()


def churn_by(col, order=None):
    s = df.groupby(col)["churn_flag"].mean() * 100
    return s.reindex(order) if order else s.sort_values(ascending=False)


def bar(series, title, xlabel, filename):
    fig, ax = plt.subplots(figsize=(8, 4.5))
    colors = [RED if v >= overall else TEAL for v in series.values]
    bars = ax.bar(series.index.astype(str), series.values, color=colors)
    ax.axhline(overall, color=GREY, linestyle="--", linewidth=1,
               label=f"Overall churn {overall:.1f}%")
    for b, v in zip(bars, series.values):
        ax.text(b.get_x() + b.get_width() / 2, v + 1, f"{v:.1f}%",
                ha="center", fontsize=10, color=INK)
    ax.set_title(title, fontsize=13, fontweight="bold", color=INK)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Churn rate (%)")
    ax.set_ylim(0, max(series.values) * 1.2)
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    plt.xticks(rotation=15, ha="right")
    plt.tight_layout()
    fig.savefig(OUT / filename, dpi=200)
    plt.close(fig)
    print(filename, dict(series.round(2)))


bar(churn_by("Contract", ["Month-to-month", "One year", "Two year"]),
    "Month-to-month customers churn 15x more than two-year",
    "Contract type", "01_churn_by_contract.png")

bar(churn_by("tenure_band",
             ["0-6 months", "7-12 months", "13-24 months", "25-48 months", "49+ months"]),
    "Over half of new customers churn in 6 months",
    "Tenure band", "02_churn_by_tenure.png")

bar(churn_by("InternetService"),
    "Fiber optic customers churn most",
    "Internet service", "03_churn_by_internet.png")

bar(churn_by("PaymentMethod"),
    "Electronic check payers churn 3x automatic payers",
    "Payment method", "04_churn_by_payment.png")

df["charge_band"] = pd.cut(df["MonthlyCharges"], bins=[0, 35, 55, 75, 95, 200],
                           labels=["0-35", "36-55", "56-75", "76-95", "96+"])
bar(churn_by("charge_band", ["0-35", "36-55", "56-75", "76-95", "96+"]),
    "Higher monthly charges, higher churn",
    "Monthly charges band", "05_churn_by_charges.png")

# Monthly charges distribution: churned vs retained
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.hist(df.loc[df.Churn == "No", "MonthlyCharges"], bins=30, alpha=0.65,
        color=TEAL, label="Retained")
ax.hist(df.loc[df.Churn == "Yes", "MonthlyCharges"], bins=30, alpha=0.65,
        color=RED, label="Churned")
ax.set_title("Churned customers cluster at higher monthly charges",
             fontsize=13, fontweight="bold", color=INK)
ax.set_xlabel("Monthly charges")
ax.set_ylabel("Customers")
ax.legend(frameon=False)
ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout()
fig.savefig(OUT / "06_charges_distribution.png", dpi=200)
plt.close(fig)
print("06_charges_distribution.png saved")

# Extra segment checks for the report
for col in ["SeniorCitizen", "Partner", "Dependents", "PaperlessBilling",
            "TechSupport", "OnlineSecurity"]:
    print(col, dict(churn_by(col).round(2)))
