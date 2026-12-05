"""Step 3: Excel cost-benefit / ROI model for a retention offer.

Offer tested: give month-to-month internet customers who lack OnlineSecurity
(the add-on with the biggest churn gap) the add-on free for a few months.

Every number on the 'SKU Attach' and 'ROI Model' sheets is an Excel formula
over the 'Customers' sheet and the 'Inputs' sheet, so changing an input
(risk threshold, uptake, churn reduction...) recalculates the whole model.
Colors follow the usual finance convention: blue = typed input,
black = formula, green = link to another sheet, yellow fill = key assumption.
"""
import json

import pandas as pd
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from common import ADDONS, OUT, load

FONT = "Arial"
BLUE = Font(name=FONT, color="0000FF")
BLACK = Font(name=FONT)
GREEN = Font(name=FONT, color="008000")
BOLD = Font(name=FONT, bold=True)
TITLE = Font(name=FONT, bold=True, size=14)
HEAD = Font(name=FONT, bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="305496")
YELLOW = PatternFill("solid", fgColor="FFFF00")
THIN = Border(bottom=Side(style="thin", color="999999"))
USD = '$#,##0;($#,##0);"-"'
USD2 = '$#,##0.00;($#,##0.00);"-"'
PCT = '0.0%;(0.0%);"-"'
NUM = '#,##0;(#,##0);"-"'
NUM1 = '#,##0.0;(#,##0.0);"-"'

CUST_COLS = ["customerID", "Contract", "InternetService", "PhoneService"] + ADDONS + [
    "tenure", "MonthlyCharges", "Churn", "churn_risk"]


def col_of(name: str) -> str:
    return get_column_letter(CUST_COLS.index(name) + 1)


def rng(name: str, n: int) -> str:
    c = col_of(name)
    return f"Customers!${c}$2:${c}${n + 1}"


def header(ws, row, labels, col=1):
    for i, lab in enumerate(labels):
        c = ws.cell(row=row, column=col + i, value=lab)
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def build() -> str:
    df = load().merge(pd.read_csv(OUT / "risk_scores.csv"), on="customerID")
    summary = json.loads((OUT / "attach_summary.json").read_text())
    metrics = json.loads((OUT / "model_metrics.json").read_text())
    prices = summary["implied_prices"]
    n = len(df)

    wb = Workbook()

    # ------------------------------------------------------------ Guide
    g = wb.active
    g.title = "Guide"
    lines = [
        ("SKU Attach & Retention ROI Model", TITLE),
        ("Data: IBM Telco Customer Churn sample (7,043 customers, public, Apache-2.0).", BLACK),
        ("Question: is it worth giving at-risk customers the OnlineSecurity add-on free for a few months?", BLACK),
        ("", BLACK),
        ("How to use", BOLD),
        ("1. Change the blue cells on 'Inputs' (yellow = key assumptions). Everything else recalculates.", BLACK),
        ("2. 'SKU Attach' shows attach rate and churn per add-on, computed with COUNTIFS over 'Customers'.", BLACK),
        ("3. 'ROI Model' compares model-targeted vs untargeted offers and has a sensitivity table.", BLACK),
        ("", BLACK),
        ("Color legend", BOLD),
        ("Blue text = typed input  |  Black = formula  |  Green = link to another sheet  |  Yellow fill = key assumption", BLACK),
        ("", BLACK),
        ("Where the numbers come from", BOLD),
        (f"churn_risk = out-of-fold churn probability from a scikit-learn {metrics['chosen_model']} "
         f"(test ROC-AUC {metrics['models'][metrics['chosen_model']]['test_auc']}).", BLACK),
        (f"Implied add-on prices = linear regression of MonthlyCharges on services held (R^2 = {summary['price_regression_r2']}).", BLACK),
        ("Uptake, churn reduction, margin, cost to serve and campaign cost are ASSUMPTIONS, not data. "
         "Treat ROI as a scenario, not a forecast.", BLACK),
        ("The churn gap with vs without an add-on is an association; the offer's real effect needs an A/B test.", BLACK),
    ]
    for i, (text, f) in enumerate(lines, start=1):
        g.cell(row=i, column=1, value=text).font = f
    g.column_dimensions["A"].width = 120

    # ------------------------------------------------------------ Customers
    cs = wb.create_sheet("Customers")
    header(cs, 1, CUST_COLS)
    for r, row in enumerate(df[CUST_COLS].itertuples(index=False), start=2):
        for c, v in enumerate(row, start=1):
            cell = cs.cell(row=r, column=c, value=v.item() if hasattr(v, "item") else v)
            cell.font = BLACK
    cs.cell(row=1, column=CUST_COLS.index("churn_risk") + 1).comment = Comment(
        "Out-of-fold predicted churn probability (src/churn_model.py).", "model")
    for c in range(1, len(CUST_COLS) + 1):
        cs.column_dimensions[get_column_letter(c)].width = 14
    for r in range(2, n + 2):
        cs[f"{col_of('MonthlyCharges')}{r}"].number_format = USD2
        cs[f"{col_of('churn_risk')}{r}"].number_format = "0.000"
    cs.freeze_panes = "B2"
    tab = Table(displayName="Customers", ref=f"A1:{get_column_letter(len(CUST_COLS))}{n + 1}")
    tab.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    cs.add_table(tab)

    # ------------------------------------------------------------ Inputs
    ip = wb.create_sheet("Inputs", 1)
    ip["A1"], ip["A1"].font = "Inputs and assumptions", TITLE
    ip["A2"] = "Blue = typed input you can change. Yellow fill = key assumption. Source or reason in column C."
    header(ip, 4, ["Input", "Value", "Source / reason"])
    inputs = [
        # key, label, value, fmt, note, key_assumption
        ("threshold", "Target customers with churn risk at or above", 0.50, "0.00",
         "Model score cut-off. 0 = offer to every eligible customer.", True),
        ("months", "Free months of OnlineSecurity", 6, NUM,
         "Offer design choice.", False),
        ("cost_pct", "Cost to serve add-on (% of its price)", 0.30, PCT,
         "Assumption. Security add-ons are mostly software, so delivery cost is a fraction of price.", True),
        ("uptake", "Share of targeted customers who accept", 0.50, PCT,
         "Assumption. Free offers usually see high acceptance; test it.", True),
        ("reduction", "Relative churn reduction for customers who accept", 0.15, PCT,
         "Assumption. Below the model's adjusted effect: logistic odds ratio for OnlineSecurity = "
         "exp(-0.206) = 0.81. Raw churn is 14.6% with vs 41.8% without, but that gap is not causal.", True),
        ("margin", "Gross margin on monthly service revenue", 0.60, PCT,
         "Assumption for a telecom service line.", True),
        ("horizon", "Months of revenue counted for a saved customer", 12, NUM,
         "Conservative one-year value window.", False),
        ("conversion", "Takers who keep the add-on as paid after the free months", 0.25, PCT,
         "Assumption.", True),
        ("fixed", "Fixed campaign cost ($)", 5000, USD,
         "Assumption: email/in-app campaign build and analysis.", False),
    ]
    cell_of = {}
    for i, (key, label, val, fmt, note, key_assump) in enumerate(inputs, start=5):
        ip.cell(row=i, column=1, value=label).font = BLACK
        v = ip.cell(row=i, column=2, value=val)
        v.font, v.number_format = BLUE, fmt
        if key_assump:
            v.fill = YELLOW
        ip.cell(row=i, column=3, value=note).font = BLACK
        cell_of[key] = f"Inputs!$B${i}"
    ip.column_dimensions["A"].width = 52
    ip.column_dimensions["B"].width = 12
    ip.column_dimensions["C"].width = 110

    # ------------------------------------------------------------ SKU Attach
    sk = wb.create_sheet("SKU Attach", 2)
    sk["A1"], sk["A1"].font = "Attach rate and churn by add-on SKU", TITLE
    sk["A2"] = ("Eligible = customers with the base service (internet, or phone for MultipleLines). "
                "All columns except implied price are COUNTIFS formulas over 'Customers'.")
    header(sk, 4, ["Add-on SKU", "Eligible customers", "Attached", "Attach rate",
                   "Churn with add-on", "Churn without", "Churn gap (pts)", "Implied price ($/mo)"])
    churn = rng("Churn", n)
    for i, sku in enumerate(ADDONS, start=5):
        col = rng(sku, n)
        sk.cell(row=i, column=1, value=sku).font = BLACK
        f = {
            2: f'=COUNTIFS({col},"Yes")+COUNTIFS({col},"No")',
            3: f'=COUNTIFS({col},"Yes")',
            4: f"=IFERROR(C{i}/B{i},0)",
            5: f'=IFERROR(COUNTIFS({col},"Yes",{churn},"Yes")/C{i},0)',
            6: f'=IFERROR(COUNTIFS({col},"No",{churn},"Yes")/(B{i}-C{i}),0)',
            7: f"=(F{i}-E{i})*100",
        }
        fmts = {2: NUM, 3: NUM, 4: PCT, 5: PCT, 6: PCT, 7: NUM1}
        for c, formula in f.items():
            cell = sk.cell(row=i, column=c, value=formula)
            cell.font, cell.number_format = BLACK, fmts[c]
        p = sk.cell(row=i, column=8, value=prices[sku])
        p.font, p.number_format = BLUE, USD2
        p.comment = Comment("Coefficient from LinearRegression(MonthlyCharges ~ services), "
                            f"R^2 = {summary['price_regression_r2']}. src/attach_analysis.py", "model")
    last = 4 + len(ADDONS)
    sk.cell(row=last + 2, column=1, value="Overall churn rate").font = BOLD
    oc = sk.cell(row=last + 2, column=2, value=f'=COUNTIFS({churn},"Yes")/COUNTA({churn})')
    oc.font, oc.number_format = BLACK, PCT
    sec_row = 5 + ADDONS.index("OnlineSecurity")
    sk.column_dimensions["A"].width = 20
    for c in "BCDEFGH":
        sk.column_dimensions[c].width = 15
    sk.row_dimensions[4].height = 32

    # ------------------------------------------------------------ ROI Model
    rm = wb.create_sheet("ROI Model", 3)
    rm["A1"], rm["A1"].font = "Retention offer: free OnlineSecurity for at-risk customers", TITLE
    rm["A2"] = ("Eligible = month-to-month internet customers without OnlineSecurity. "
                "Column B targets by model risk; column C offers to every eligible customer.")
    header(rm, 4, ["Line", "Model-targeted", "Untargeted (all eligible)", "How it is calculated"])
    rm.cell(row=5, column=1, value="Risk threshold used").font = BLACK
    t = rm.cell(row=5, column=2, value=f"={cell_of['threshold']}")
    t.font, t.number_format = GREEN, "0.00"
    t0 = rm.cell(row=5, column=3, value=0)
    t0.font, t0.number_format = BLUE, "0.00"
    rm.cell(row=5, column=4, value="Column C fixed at 0 = no model").font = BLACK

    crit = (f'{rng("Contract", n)},"Month-to-month",{rng("InternetService", n)},"<>No",'
            f'{rng("OnlineSecurity", n)},"No",{rng("churn_risk", n)},">="&{{c}}5')
    I = cell_of
    price = f"'SKU Attach'!$H${sec_row}"
    rows = [
        # label, formula template with {c} for column, fmt, explanation
        ("Targeted customers (N)", "=COUNTIFS(" + crit + ")", NUM, "COUNTIFS over Customers"),
        ("Avg monthly charges (R)", "=IFERROR(AVERAGEIFS(" + rng("MonthlyCharges", n) + "," + crit + "),0)",
         USD2, "AVERAGEIFS over Customers"),
        ("Avg predicted churn risk (p)", "=IFERROR(AVERAGEIFS(" + rng("churn_risk", n) + "," + crit + "),0)",
         PCT, "AVERAGEIFS of model score"),
        ("Actual churn rate in segment", "=IFERROR(COUNTIFS(" + crit + "," + rng("Churn", n) + ',"Yes")/{c}6,0)',
         PCT, "Check that p matches reality"),
        ("Add-on price ($/mo)", f"={price}", USD2, "Implied OnlineSecurity price (SKU Attach)"),
        ("Expected churners without offer", "={c}6*{c}8", NUM1, "N x p"),
        ("Customers who accept (T)", f"={{c}}6*{I['uptake']}", NUM1, "N x uptake"),
        ("Churners saved (S)", f"={{c}}12*{{c}}8*{I['reduction']}", NUM1, "T x p x churn reduction"),
        ("Share of expected churners saved", "=IFERROR({c}13/{c}11,0)", PCT, "S / expected churners"),
        ("Retained gross margin", f"={{c}}13*{{c}}7*{I['margin']}*{I['horizon']}", USD,
         "S x R x margin x horizon"),
        ("Paid add-on conversions", f"={{c}}12*(1-{{c}}8*(1-{I['reduction']}))*{I['conversion']}", NUM1,
         "Takers who stay x conversion rate"),
        ("Add-on gross margin after free months",
         f"={{c}}16*{{c}}10*{I['margin']}*MAX({I['horizon']}-{I['months']},0)", USD,
         "Conversions x price x margin x paid months in horizon"),
        ("Total benefit", "={c}15+{c}17", USD, "Retained + add-on margin"),
        ("Offer cost", f"={{c}}12*{{c}}10*{I['cost_pct']}*{I['months']}+{I['fixed']}", USD,
         "T x price x cost-to-serve % x free months + fixed"),
        ("Net benefit", "={c}18-{c}19", USD, "Benefit - cost"),
        ("ROI", "=IFERROR({c}20/{c}19,0)", PCT, "Net / cost"),
        ("Net benefit per targeted customer", "=IFERROR({c}20/{c}6,0)", USD2, "Net / N"),
        ("Payback (months)", f"=IFERROR({{c}}19/({{c}}18/{I['horizon']}),0)", NUM1,
         "Cost / average monthly benefit"),
        ("Break-even churn reduction",
         f"=IFERROR(({{c}}19-{{c}}12*(1-{{c}}8)*{I['conversion']}*{{c}}10*{I['margin']}*MAX({I['horizon']}-{I['months']},0))"
         f"/({{c}}12*{{c}}8*({{c}}7*{I['margin']}*{I['horizon']}+{I['conversion']}*{{c}}10*{I['margin']}*MAX({I['horizon']}-{I['months']},0))),0)",
         PCT, "Churn reduction where net benefit = 0"),
    ]
    for i, (label, tmpl, fmt, how) in enumerate(rows, start=6):
        rm.cell(row=i, column=1, value=label).font = BOLD if label in ("Net benefit", "ROI") else BLACK
        for col in "BC":
            cell = rm[f"{col}{i}"]
            cell.value = tmpl.replace("{c}", col)
            cell.number_format = fmt
            cell.font = GREEN if label == "Add-on price ($/mo)" else BLACK
        rm.cell(row=i, column=4, value=how).font = BLACK
        if label in ("Total benefit", "Net benefit"):
            for col in "ABCD":
                rm[f"{col}{i}"].border = THIN
    # sanity: row numbers used in templates
    assert rm["A6"].value.startswith("Targeted") and rm["A12"].value.startswith("Customers who accept")
    assert rm["A19"].value == "Offer cost" and rm["A24"].value.startswith("Break-even")

    # Sensitivity: ROI (model-targeted) by churn reduction x uptake
    s0 = 27
    rm.cell(row=s0, column=1, value="Sensitivity: ROI of the model-targeted offer").font = BOLD
    rm.cell(row=s0 + 1, column=1, value="Rows = relative churn reduction, columns = uptake. "
            "Other inputs as on 'Inputs'.").font = BLACK
    rm.cell(row=s0 + 2, column=1, value="Churn reduction \\ Uptake").font = BOLD
    uptakes = [0.3, 0.4, 0.5, 0.6, 0.7]
    reductions = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30]
    for j, u in enumerate(uptakes):
        c = rm.cell(row=s0 + 2, column=2 + j, value=u)
        c.font, c.number_format = BLUE, PCT
    m, h, mo, cv = I["margin"], I["horizon"], I["months"], I["conversion"]
    for k, r in enumerate(reductions):
        row = s0 + 3 + k
        rc = rm.cell(row=row, column=1, value=r)
        rc.font, rc.number_format = BLUE, PCT
        for j in range(len(uptakes)):
            col = get_column_letter(2 + j)
            T = f"$B$6*{col}${s0 + 2}"
            red = f"$A{row}"
            benefit = (f"{T}*$B$8*{red}*$B$7*{m}*{h}"
                       f"+{T}*(1-$B$8*(1-{red}))*{cv}*$B$10*{m}*MAX({h}-{mo},0)")
            cost = f"({T}*$B$10*{I['cost_pct']}*{mo}+{I['fixed']})"
            cell = rm.cell(row=row, column=2 + j, value=f"=IFERROR(({benefit}-{cost})/{cost},0)")
            cell.font, cell.number_format = BLACK, PCT
    rm.column_dimensions["A"].width = 40
    for c in "BC":
        rm.column_dimensions[c].width = 24
    for c in "DEF":
        rm.column_dimensions[c].width = 16
    rm.column_dimensions["D"].width = 46
    rm.freeze_panes = "B5"

    path = OUT / "Attach_Rate_ROI_Model.xlsx"
    wb.save(path)
    print("saved", path)
    return str(path)


if __name__ == "__main__":
    build()
