# SKU Attach & Retention ROI Model

Which add-on services do telecom customers buy, which ones go with lower churn, and would it pay to give at-risk customers an add-on for free?

This project answers that on IBM's public Telco Customer Churn dataset (7,043 customers, 7 add-on SKUs). It has three parts: SQL and pandas for attach rates, a scikit-learn model for churn risk, and a formula-driven Excel cost-benefit model for the offer.

![Attach rate and churn by add-on](outputs/figures/attach_and_churn.png)

## Results

**Attach rates (SQL, cross-checked against pandas)**

| Add-on | Attach rate | Churn with | Churn without | Implied price |
|---|---|---|---|---|
| StreamingMovies | 49.5% | 29.9% | 33.7% | $9.96 |
| StreamingTV | 49.1% | 30.1% | 33.5% | $9.97 |
| MultipleLines | 46.7% | 28.6% | 25.0% | $5.01 |
| OnlineBackup | 44.0% | 21.5% | 39.9% | $4.99 |
| DeviceProtection | 43.9% | 22.5% | 39.1% | $5.02 |
| TechSupport | 37.1% | 15.2% | 41.6% | $5.03 |
| OnlineSecurity | 36.6% | 14.6% | 41.8% | $5.01 |

- OnlineSecurity and TechSupport have the lowest attach rates but the biggest churn gaps (27 and 26 points). Chi-square p-values for both are below 1e-90.
- The dataset has no price list. A linear regression of MonthlyCharges on the services each customer holds recovers each SKU's implied price with R² = 0.9988. For example, security, backup, protection and support add-ons come out at about $5/month, and each streaming add-on at about $10/month.
- Among month-to-month internet customers, churn falls from 53.6% with no add-ons to 40.3% with three or more.

**Churn model (scikit-learn, 5-fold stratified CV, 25% holdout)**

| Model | CV ROC-AUC | Test ROC-AUC | Test PR-AUC | Top-decile lift |
|---|---|---|---|---|
| Baseline (class prior) | 0.500 | 0.500 | 0.265 | 1.00x |
| Logistic regression | 0.844 | 0.847 | 0.638 | 2.79x |
| Gradient boosting | 0.844 | 0.843 | 0.650 | 2.85x |

Logistic regression was kept: it ties gradient boosting on cross-validated AUC and is easier to explain. Its out-of-fold risk scores are well calibrated: across risk deciles, mean predicted churn tracks actual churn within about 5 points (`outputs/calibration_by_decile.csv`).

**Excel ROI model (`outputs/Attach_Rate_ROI_Model.xlsx`)**

The offer: OnlineSecurity free for 6 months to month-to-month internet customers who don't have it. The model compares two ways of choosing who gets it:

| | Model-targeted (risk ≥ 0.50) | Untargeted |
|---|---|---|
| Customers offered | 1,466 | 2,631 |
| Actual churn rate in segment | 66.3% | 51.0% |
| Offer cost | $11,610 | $16,863 |
| Net benefit | $30,869 | $39,870 |
| ROI | 266% | 236% |
| Net benefit per customer offered | $21.06 | $15.15 |
| **Break-even churn reduction** | **3.8%** | **3.9%** |

- Targeting with the model cuts the offer's cost by 31% and raises net benefit per customer by 39%.
- The untargeted offer earns more in total because it reaches more customers.
- Because ROI depends on the assumptions, the break-even number is the useful one: the offer pays for itself if it cuts churn among takers by about 4% or more (relative).
- A sensitivity table shows ROI across churn reductions of 5–30% and uptake of 30–70%.

All workbook numbers are Excel formulas (`COUNTIFS`, `AVERAGEIFS`, `IFERROR`) over a `Customers` sheet and an `Inputs` sheet. If you change the risk threshold or any assumption, the model recalculates. There are 112 formulas and 0 errors.

## Assumptions and limits

- **Inputs are assumptions, not data.** These include uptake (50%), relative churn reduction (15%), gross margin (60%), cost to serve (30% of add-on price), 12-month value window, 25% paid conversion and a $5,000 campaign cost. Each one sits in its own labeled cell on the `Inputs` sheet with a reason.
- **The 15% churn reduction is deliberately below what the data suggests.** Customers with OnlineSecurity churn at 14.6% vs 41.8% without, but that is an association, not proof the add-on prevents churn. The logistic model, which controls for contract, tenure and other services, puts the adjusted odds ratio at 0.81. Measuring the offer's real effect would need an A/B test.
- **"Churn" in this dataset means leaving within the last month.** The model scores risk at a single snapshot, not over time.
- **The dataset is a public IBM sample**, not live company data.

## Run it

```bash
pip install -r requirements.txt
python src/get_data.py      # downloads the CSV into data/
python src/run_all.py       # attach rates -> churn model -> Excel workbook
pytest -q                   # 5 tests, including SQL vs pandas and Excel vs Python checks
```

Excel recalculates the workbook when you open it. The Excel-vs-Python test needs calculated values, so it is skipped until the workbook has been opened and saved in Excel or recalculated with LibreOffice.

## Layout

```
sql/attach_rates.sql          attach rate and churn per SKU (CTE + UNION ALL)
sql/attach_by_contract.sql    add-on bands by contract, ranked with a window function
src/attach_analysis.py        SQLite + pandas cross-check, SciPy chi-square, implied-price regression, chart
src/churn_model.py            baseline vs logistic vs gradient boosting, out-of-fold risk scores, calibration
src/build_roi_workbook.py     builds the formula-driven Excel model with openpyxl
tests/test_pipeline.py        data, SQL/pandas, model and workbook checks
outputs/                      CSVs, metrics JSON, figures, Excel model
```

Data: [IBM Telco Customer Churn](https://github.com/IBM/telco-customer-churn-on-icp4d) (Apache-2.0).
