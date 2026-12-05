"""Step 1: attach rates per add-on SKU, churn gap, and implied SKU prices.

- Attach rates come from SQL (SQLite) and are cross-checked against pandas.
- A chi-square test (SciPy) checks whether churn differs with and without each add-on.
- A linear regression of MonthlyCharges on the services a customer has gives
  the implied monthly price of each add-on (the dataset publishes no price list).
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency
from sklearn.linear_model import LinearRegression

from common import ADDONS, FIG, INTERNET_ADDONS, OUT, load, run_sql, to_sqlite


def attach_rates_pandas(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for sku in ADDONS:
        elig = df[df[sku].isin(["Yes", "No"])]
        att = elig[elig[sku] == "Yes"]
        no = elig[elig[sku] == "No"]
        rows.append({
            "sku": sku,
            "eligible": len(elig),
            "attached": len(att),
            "attach_rate": round(len(att) / len(elig), 4),
            "churn_if_attached": round((att.Churn == "Yes").mean(), 4),
            "churn_if_not": round((no.Churn == "Yes").mean(), 4),
        })
    return pd.DataFrame(rows).sort_values("attach_rate", ascending=False).reset_index(drop=True)


def chi_square(df: pd.DataFrame) -> dict:
    out = {}
    for sku in ADDONS:
        elig = df[df[sku].isin(["Yes", "No"])]
        table = pd.crosstab(elig[sku], elig["Churn"])
        chi2, p, _, _ = chi2_contingency(table)
        out[sku] = {"chi2": round(float(chi2), 1), "p_value": float(p)}
    return out


def implied_prices(df: pd.DataFrame) -> tuple[dict, float]:
    """MonthlyCharges ~ phone + internet type + each add-on (Yes = 1)."""
    X = pd.DataFrame({
        "PhoneService": (df.PhoneService == "Yes").astype(int),
        "DSL": (df.InternetService == "DSL").astype(int),
        "FiberOptic": (df.InternetService == "Fiber optic").astype(int),
    })
    for sku in ADDONS:
        X[sku] = (df[sku] == "Yes").astype(int)
    reg = LinearRegression().fit(X, df.MonthlyCharges)
    r2 = reg.score(X, df.MonthlyCharges)
    coefs = {c: round(float(v), 2) for c, v in zip(X.columns, reg.coef_)}
    coefs["intercept"] = round(float(reg.intercept_), 2)
    return coefs, round(float(r2), 4)


def plot(rates: pd.DataFrame) -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    r = rates.sort_values("attach_rate")
    y = np.arange(len(r))
    fig, ax = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
    ax[0].barh(y, r.attach_rate * 100, color="#4C72B0")
    ax[0].set_yticks(y, r.sku)
    ax[0].set_xlabel("Attach rate (% of eligible customers)")
    ax[1].barh(y - 0.2, r.churn_if_not * 100, 0.4, label="Without add-on", color="#DD8452")
    ax[1].barh(y + 0.2, r.churn_if_attached * 100, 0.4, label="With add-on", color="#55A868")
    ax[1].set_xlabel("Churn rate (%)")
    ax[1].legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2, frameon=False)
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Add-on attach rate and churn, IBM Telco (7,043 customers)")
    fig.tight_layout()
    fig.savefig(FIG / "attach_and_churn.png", dpi=150)
    plt.close(fig)


def main() -> dict:
    df = load()
    con = to_sqlite(df)
    sql_rates = run_sql(con, "attach_rates.sql")
    by_contract = run_sql(con, "attach_by_contract.sql")
    pd_rates = attach_rates_pandas(df)

    # Data validation: SQL and pandas must agree exactly.
    merged = sql_rates.merge(pd_rates, on="sku", suffixes=("_sql", "_pd"))
    for col in ["eligible", "attached", "attach_rate", "churn_if_attached", "churn_if_not"]:
        assert np.allclose(merged[f"{col}_sql"], merged[f"{col}_pd"]), col

    tests = chi_square(df)
    prices, r2 = implied_prices(df)
    sql_rates["churn_gap_pts"] = ((sql_rates.churn_if_not - sql_rates.churn_if_attached) * 100).round(1)
    sql_rates["chi2_p_value"] = sql_rates.sku.map(lambda s: tests[s]["p_value"])
    sql_rates["implied_price"] = sql_rates.sku.map(prices)

    OUT.mkdir(exist_ok=True)
    sql_rates.to_csv(OUT / "attach_rates.csv", index=False)
    by_contract.to_csv(OUT / "addons_by_contract.csv", index=False)
    plot(sql_rates)

    summary = {
        "customers": len(df),
        "churn_rate": round(float((df.Churn == "Yes").mean()), 4),
        "internet_customers": int((df.InternetService != "No").sum()),
        "price_regression_r2": r2,
        "implied_prices": prices,
        "biggest_churn_gap_sku": sql_rates.sort_values("churn_gap_pts").iloc[-1].sku,
    }
    (OUT / "attach_summary.json").write_text(json.dumps(summary, indent=2))
    print(sql_rates.to_string(index=False))
    print(by_contract.to_string(index=False))
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    main()
