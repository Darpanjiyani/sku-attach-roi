"""Shared paths, loading and cleaning for the Telco attach-rate project."""
from pathlib import Path
import sqlite3

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Telco-Customer-Churn.csv"
OUT = ROOT / "outputs"
FIG = OUT / "figures"
SQL = ROOT / "sql"

DATA_URL = (
    "https://raw.githubusercontent.com/IBM/telco-customer-churn-on-icp4d/"
    "master/data/Telco-Customer-Churn.csv"
)

INTERNET_ADDONS = [
    "OnlineSecurity", "OnlineBackup", "DeviceProtection",
    "TechSupport", "StreamingTV", "StreamingMovies",
]
ADDONS = ["MultipleLines"] + INTERNET_ADDONS


def load() -> pd.DataFrame:
    """Read the CSV and fix the one known data issue.

    TotalCharges is text and is blank for the 11 customers with tenure 0
    (they have not been billed yet), so blanks become 0.
    """
    if not DATA.exists():
        raise FileNotFoundError(f"{DATA} missing - run: python src/get_data.py")
    df = pd.read_csv(DATA)
    blank = df["TotalCharges"].str.strip() == ""
    assert (df.loc[blank, "tenure"] == 0).all(), "blank TotalCharges outside tenure 0"
    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"].where(~blank, "0"))
    assert df["customerID"].is_unique, "duplicate customerID"
    return df


def to_sqlite(df: pd.DataFrame) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    df.to_sql("customers", con, index=False)
    return con


def run_sql(con: sqlite3.Connection, name: str) -> pd.DataFrame:
    return pd.read_sql_query((SQL / name).read_text(), con)


APP_DATA = OUT / "app_customers.csv"
APP_COLS = ["Contract", "InternetService", "OnlineSecurity", "MonthlyCharges", "Churn", "churn_risk"]


def build_app_data() -> None:
    """Small file the Streamlit app reads (the raw CSV is not committed)."""
    df = load().merge(pd.read_csv(OUT / "risk_scores.csv"), on="customerID")
    df[APP_COLS].to_csv(APP_DATA, index=False)
