# SKU Attach & Retention ROI Model

Which add-on services do telecom customers buy, which ones go with lower churn, and would it pay to give at-risk customers an add-on for free?

**Live demo: [sku-attach-roi-darpan.streamlit.app](https://sku-attach-roi-darpan.streamlit.app/)**

## The problem

A telecom company sells a core plan plus add-on SKUs (security, backup, tech support, streaming). Customers churn, and the retention team proposes a familiar idea: *"Give at-risk customers an add-on free for six months, since customers with add-ons churn less."* Before anyone spends the budget, finance needs answers to these questions:

- **Which add-ons actually go with lower churn?** Attach rates and churn gaps differ a lot between SKUs, and the dataset has no price list to value them with.
- **Who should get the offer?** Giving it to everyone is expensive. Targeting needs a churn-risk model that is accurate *and* well calibrated, because its scores feed straight into the cost math.
- **Does it pay, and how sure are we?** The ROI depends on guesses: uptake, how much churn actually falls, margin. A single-point spreadsheet hides how wrong those guesses could be.
- **Correlation isn't causation.** Customers who buy security add-ons may simply be more loyal to begin with.

## The solution at a glance

Built on IBM's public Telco Customer Churn dataset (7,043 customers, 7 add-on SKUs), the project answers these in four connected parts:

1. **Attach analysis (SQL + pandas):** attach rates and churn gaps per SKU, chi-square significance, and implied SKU prices recovered by regression.
2. **Churn-risk model (scikit-learn):** a baseline vs logistic regression vs gradient boosting comparison, with out-of-fold, calibrated risk scores for every customer.
3. **Excel ROI model:** a formula-driven workbook (112 formulas, 0 errors) that compares a model-targeted offer with an untargeted one and finds the **break-even churn reduction**.
4. **Monte Carlo risk analysis:** 10,000 scenarios over the uncertain assumptions, checked to match the Excel base case to the cent.

A **Streamlit dashboard** puts it all behind a risk-threshold slider and assumption inputs, so ROI, break-even and the Monte Carlo recalculate live. Its default view matches the Excel base case, and a test checks that.

![Attach rate and churn by add-on](outputs/figures/attach_and_churn.png)

## Architecture

```mermaid
flowchart LR
    SRC[IBM Telco churn CSV<br/>get_data.py] --> LOAD[load + clean<br/>common.py]

    subgraph Analysis["src/run_all.py"]
        LOAD --> SQL[(SQLite in-memory)]
        SQL -->|sql/attach_rates.sql<br/>sql/attach_by_contract.sql| ATT[attach_analysis.py<br/>SQL vs pandas cross-check,<br/>chi-square, implied prices]
        LOAD --> CM[churn_model.py<br/>baseline / logistic / GBM,<br/>out-of-fold risk scores]
        CM -->|risk_scores.csv| WB[build_roi_workbook.py<br/>formula-driven Excel]
        LOAD --> WB
    end

    ATT --> OUT[(outputs/<br/>CSVs, metrics, figures)]
    CM --> OUT
    WB --> XL[Attach_Rate_ROI_Model.xlsx]
    XL -->|base case must match<br/>to the cent| MC[monte_carlo.py<br/>10,000 scenarios + tornado]
    MC --> OUT
    OUT --> APP[Streamlit app<br/>app.py]
    MC -. same ROI functions .-> APP
```

## How it's implemented

- **Data:** [`src/get_data.py`](src/get_data.py) downloads the IBM CSV. [`src/common.py`](src/common.py) fixes the one known data issue (blank `TotalCharges` for the 11 customers with zero tenure), asserts that customer IDs are unique, and loads the data into an in-memory SQLite database.
- **Attach rates:** [`sql/attach_rates.sql`](sql/attach_rates.sql) uses a CTE plus `UNION ALL` to unpivot the 7 SKUs, and [`sql/attach_by_contract.sql`](sql/attach_by_contract.sql) bands add-on counts by contract and ranks them with a window function. [`src/attach_analysis.py`](src/attach_analysis.py) recomputes the same numbers in pandas and asserts they match. It then runs SciPy chi-square tests, and regresses `MonthlyCharges` on the services each customer holds to recover each SKU's implied price.
- **Churn model:** [`src/churn_model.py`](src/churn_model.py) compares a class-prior baseline, logistic regression and gradient boosting using 5-fold stratified CV and a 25% holdout. It writes out-of-fold risk scores (`risk_scores.csv`) and a calibration-by-decile table.
- **ROI workbook:** [`src/build_roi_workbook.py`](src/build_roi_workbook.py) uses openpyxl to write a `Customers` sheet, an `Inputs` sheet (each assumption in a labelled cell with its reason), and model sheets built only from `COUNTIFS` / `AVERAGEIFS` / `IFERROR` formulas. Change any input and Excel recalculates.
- **Monte Carlo:** [`src/monte_carlo.py`](src/monte_carlo.py) rebuilds the Excel formulas in Python and **stops if the base case differs from the workbook**. It then draws 10,000 triangular scenarios (seed 2026) and runs both strategies through the same scenarios.
- **Dashboard:** [`app.py`](app.py) (Streamlit + Altair) imports the same `roi` and `break_even` functions as the Monte Carlo, so the app and the analysis can't drift apart.
- **Tests:** [`tests/test_pipeline.py`](tests/test_pipeline.py) checks the data, SQL vs pandas, the model, Excel vs Python, the Monte Carlo and the app.

## Design decisions and trade-offs

- **Logistic regression over gradient boosting.** They tie on cross-validated AUC (0.844 each), and logistic regression is easier to explain to finance. It also gives an adjusted odds ratio for OnlineSecurity (0.81) that controls for contract and tenure.
- **Calibration matters as much as AUC.** The risk scores feed the cost math directly, so they have to mean what they say. Out-of-fold scores track actual churn within about 5 points per decile.
- **Excel formulas, not pasted values.** Finance can audit every number and change any assumption. The cost is keeping Python and Excel in sync, which is handled by a cent-level match check plus tests.
- **Lead with break-even, not ROI.** ROI depends on guesses. "The offer pays for itself if it cuts churn by about 4% or more" is a claim someone can check with an A/B test.
- **Assume a conservative effect.** The raw churn gap for OnlineSecurity is 27 points, but that's an association. The model uses a 15% relative reduction and states clearly that an A/B test is needed.
- **Same scenarios for both strategies.** Running targeted and untargeted through identical Monte Carlo draws makes the head-to-head comparison fair, rather than mixing in noise from separate random draws.
- **Recover prices from the data.** With no price list, a regression on `MonthlyCharges` recovers SKU prices with R² = 0.9988, which beats hard-coding guesses.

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

## Monte Carlo risk analysis

The Excel model gives one answer from one set of guesses. `src/monte_carlo.py` replaces each guess with a range, draws **10,000 random scenarios** (seed 2026, so the results can be reproduced) and runs the same ROI math in every one. Both strategies are run in the *same* 10,000 scenarios, so the head-to-head comparison is fair.

Before simulating, the script rebuilds the Excel formulas in Python and checks the base case against the workbook: targeted $30,869.06 / 265.9% and untargeted $39,870.31 / 236.4%, matching **to the cent**. If they ever differ, the script stops.

**Ranges used** (triangular: the current Excel value is the most likely value, with hard minimum and maximum; edit `ASSUMPTIONS` at the top of the script):

| Assumption | Range (min / most likely / max) | Why |
|---|---|---|
| Relative churn reduction | 0% / 15% / 30% | The real unknown. 0% allows for the offer doing nothing |
| Uptake | 30% / 50% / 70% | No acceptance data for a free add-on |
| Paid conversion | 10% / 25% / 40% | No data |
| Cost to serve | 20% / 30% / 40% of price | Moderate uncertainty |
| Gross margin | 50% / 60% / 70% | Better known for telecom; narrower |
| Campaign cost | $4,000 / $5,000 / $6,000 | Easy to quote in advance; narrower |

The free months (6), the value window (12 months) and the risk threshold (0.50) stay fixed. They are design choices, not guesses.

![Monte Carlo net benefit](outputs/figures/monte_carlo_net_benefit.png)

| | Model-targeted (1,466) | Untargeted (2,631) |
|---|---|---|
| Median net benefit (5th–95th pct) | $29,864 ($2,160 – $63,352) | $38,553 ($2,641 – $81,903) |
| Median ROI (5th–95th pct) | 260% (20% – 531%) | 231% (17% – 477%) |
| Median net per customer offered | $20.37 | $14.65 |
| Chance the offer loses money | 3.3% | 3.6% |

- **Targeted beats untargeted on net benefit per customer in 96.9% of scenarios, and on ROI in 96.0%.** Untargeted wins per customer only when the offer barely works (churn reduction of about 5% or less), and in 94% of those scenarios both strategies lose money.
- **Untargeted earns more total net benefit in 95.8% of scenarios**, because it reaches 1,165 more customers. Choosing between them depends on whether budget efficiency or total dollars matters more.
- **The offer loses money only when the true churn reduction is below about 5.5%.** So the 3.3% chance of loss mostly reflects how much of the assumed range falls below that level.

![Tornado chart](outputs/figures/monte_carlo_tornado.png)

**What drives the uncertainty:** each input was moved from its 5th to its 95th percentile with all other inputs held at base. That moves targeted net benefit by:
- churn reduction: $56,496
- uptake: $19,652
- gross margin: $9,666
- cost to serve: $3,019
- campaign cost: $1,368
- paid conversion: $1,217

Rank correlation agrees: 0.93 for churn reduction, 0.31 for uptake, under 0.16 for the rest. Paid conversion barely matters because a $5 add-on over 6 paid months adds little next to the revenue of a saved customer. The results hold steady across random seeds: medians within about $500, and the chance of loss stays at 3.2–3.4%.

**Honest limits:** the ranges are assumptions, not data, so the probabilities show what follows from those ranges. They are not measured risk. The same uptake and churn-reduction values are applied to both groups, although high-risk customers may respond differently. Most importantly, the churn-reduction effect still needs an **A/B test** to confirm. Since that one input drives most of the uncertainty, it is the first thing to measure.

## Assumptions and limits

- **Inputs are assumptions, not data.** These include uptake (50%), relative churn reduction (15%), gross margin (60%), cost to serve (30% of add-on price), 12-month value window, 25% paid conversion and a $5,000 campaign cost. Each one sits in its own labeled cell on the `Inputs` sheet with a reason.
- **The 15% churn reduction is deliberately below what the data suggests.** Customers with OnlineSecurity churn at 14.6% vs 41.8% without, but that is an association, not proof the add-on prevents churn. The logistic model, which controls for contract, tenure and other services, puts the adjusted odds ratio at 0.81. Measuring the offer's real effect would need an A/B test.
- **"Churn" in this dataset means leaving within the last month.** The model scores risk at a single snapshot, not over time.
- **The dataset is a public IBM sample**, not live company data.

## Tech stack

Python · SQLite (CTEs, window functions) · pandas · NumPy · SciPy · scikit-learn · openpyxl (Excel) · matplotlib · Streamlit · Altair · pytest

## Run it

```bash
pip install -r requirements.txt
python src/get_data.py      # downloads the CSV into data/
python src/run_all.py       # attach rates -> churn model -> Excel workbook
python src/monte_carlo.py   # 10,000-scenario risk analysis (needs the recalculated workbook)
streamlit run app.py        # interactive dashboard
pytest -q                   # 8 tests, including SQL vs pandas, Excel vs Python, Monte Carlo and app checks
```

Excel recalculates the workbook when you open it. The Excel-vs-Python checks (and `monte_carlo.py`) need calculated values, so the tests are skipped and the script stops until the workbook has been opened and saved in Excel or recalculated with LibreOffice.

## Layout

```
sql/attach_rates.sql          attach rate and churn per SKU (CTE + UNION ALL)
sql/attach_by_contract.sql    add-on bands by contract, ranked with a window function
src/attach_analysis.py        SQLite + pandas cross-check, SciPy chi-square, implied-price regression, chart
src/churn_model.py            baseline vs logistic vs gradient boosting, out-of-fold risk scores, calibration
src/build_roi_workbook.py     builds the formula-driven Excel model with openpyxl
src/monte_carlo.py            Excel-matched ROI rebuild, 10,000-scenario simulation, tornado ranking
app.py                        Streamlit dashboard: threshold slider, assumption inputs, live ROI and Monte Carlo
tests/test_pipeline.py        data, SQL/pandas, model and workbook checks
outputs/                      CSVs, metrics JSON, figures, Excel model
```

Data: [IBM Telco Customer Churn](https://github.com/IBM/telco-customer-churn-on-icp4d) (Apache-2.0).
