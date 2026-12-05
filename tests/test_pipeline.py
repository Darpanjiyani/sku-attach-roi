import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from attach_analysis import attach_rates_pandas  # noqa: E402
from common import ADDONS, OUT, load, run_sql, to_sqlite  # noqa: E402


@pytest.fixture(scope="module")
def df():
    return load()


def test_clean_data(df):
    assert len(df) == 7043
    assert df["TotalCharges"].notna().all()
    assert df["customerID"].is_unique


def test_sql_matches_pandas(df):
    sql = run_sql(to_sqlite(df), "attach_rates.sql").set_index("sku")
    pdf = attach_rates_pandas(df).set_index("sku")
    pd.testing.assert_frame_equal(sql.sort_index(), pdf.sort_index(), check_dtype=False)


def test_attach_rates_are_valid(df):
    rates = attach_rates_pandas(df)
    assert set(rates.sku) == set(ADDONS)
    assert rates.attach_rate.between(0, 1).all()
    assert (rates.attached <= rates.eligible).all()


def test_model_beats_baseline():
    m = json.loads((OUT / "model_metrics.json").read_text())
    chosen = m["models"][m["chosen_model"]]
    assert chosen["test_auc"] > m["models"]["baseline (class prior)"]["test_auc"] + 0.25
    assert chosen["test_top_decile_lift"] > 2


def test_workbook_matches_python(df):
    """Excel COUNTIFS results must equal the pandas numbers (run recalc first)."""
    path = OUT / "Attach_Rate_ROI_Model.xlsx"
    wb = load_workbook(path, data_only=True)
    sk = wb["SKU Attach"]
    if sk["B5"].value is None:
        pytest.skip("workbook not recalculated yet (open in Excel or run recalc)")
    rates = attach_rates_pandas(df).set_index("sku")
    for r in range(5, 5 + len(ADDONS)):
        sku = sk.cell(row=r, column=1).value
        assert sk.cell(row=r, column=2).value == rates.loc[sku, "eligible"]
        assert sk.cell(row=r, column=4).value == pytest.approx(rates.loc[sku, "attach_rate"], abs=1e-4)
    risk = pd.read_csv(OUT / "risk_scores.csv")
    seg = df.merge(risk)
    seg = seg[(seg.Contract == "Month-to-month") & (seg.InternetService != "No")
              & (seg.OnlineSecurity == "No") & (seg.churn_risk >= 0.5)]
    assert wb["ROI Model"]["B6"].value == len(seg)


def test_monte_carlo_base_case_matches_excel():
    """The Python ROI rebuild must equal the Excel model before simulating."""
    import monte_carlo as mc
    rm = load_workbook(OUT / "Attach_Rate_ROI_Model.xlsx", data_only=True)["ROI Model"]
    if rm["B20"].value is None:
        pytest.skip("workbook not recalculated yet")
    segs = mc.segments()
    base = {k: v[1] for k, v in mc.ASSUMPTIONS.items()}
    for name, col in [("targeted", "B"), ("untargeted", "C")]:
        py = mc.roi(segs[name], base)
        assert py["net"] == pytest.approx(rm[f"{col}20"].value, abs=0.01)
        assert py["roi"] == pytest.approx(rm[f"{col}21"].value, abs=1e-6)


def test_monte_carlo_is_reproducible():
    import numpy as np
    import monte_carlo as mc
    a = mc.draw(np.random.default_rng(mc.SEED), 1000)
    b = mc.draw(np.random.default_rng(mc.SEED), 1000)
    assert all(np.array_equal(a[k], b[k]) for k in a)
    for k, (lo, _, hi, _) in mc.ASSUMPTIONS.items():
        assert a[k].min() >= lo and a[k].max() <= hi


def test_streamlit_app_base_case_matches_excel():
    """The dashboard's default view must show the Excel base case."""
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app), default_timeout=60).run()
    assert not at.exception
    vals = {(i, m.label): m.value for i, m in enumerate(at.metric)}
    assert vals[(1, "Net benefit")] == "$30,869" and vals[(2, "ROI")] == "266%"
    assert vals[(6, "Net benefit")] == "$39,870" and vals[(7, "ROI")] == "236%"
