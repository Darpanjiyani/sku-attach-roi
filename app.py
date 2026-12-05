"""Interactive dashboard: SKU Attach & Retention ROI Model.

Run locally:  streamlit run app.py
Uses the same ROI math as the Excel model and src/monte_carlo.py.
"""
import sys
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from scipy.stats import gaussian_kde

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from monte_carlo import ASSUMPTIONS, LABELS, SEED, break_even, roi  # noqa: E402

REPO = "https://github.com/Darpanjiyani/sku-attach-roi"
BLUE, ORANGE = "#4C72B0", "#DD8452"
BASE = {"threshold": 0.50, "months": 6, "horizon": 12, "uptake": 0.50, "reduction": 0.15,
        "conversion": 0.25, "margin": 0.60, "cost_pct": 0.30, "fixed": 5000}

st.set_page_config(page_title="SKU Attach & Retention ROI", page_icon="📈", layout="wide")


@st.cache_data
def load_data():
    cust = pd.read_csv(ROOT / "outputs" / "app_customers.csv")
    rates = pd.read_csv(ROOT / "outputs" / "attach_rates.csv")
    return cust, rates


cust, rates = load_data()
PRICE = float(rates.set_index("sku").loc["OnlineSecurity", "implied_price"])
eligible = cust[(cust.Contract == "Month-to-month") & (cust.InternetService != "No")
                & (cust.OnlineSecurity == "No")].reset_index(drop=True)


def segment(threshold: float) -> dict:
    s = eligible[eligible.churn_risk >= threshold]
    if s.empty:
        return {"N": 0, "R": 0.0, "p": 0.0, "price": PRICE, "actual": 0.0}
    return {"N": len(s), "R": s.MonthlyCharges.mean(), "p": s.churn_risk.mean(),
            "price": PRICE, "actual": (s.Churn == "Yes").mean()}


# ------------------------------------------------------------------ sidebar
def reset():
    for k, v in BASE.items():
        st.session_state[k] = v


for k, v in BASE.items():
    st.session_state.setdefault(k, v)

sb = st.sidebar
sb.header("Targeting")
sb.slider("Offer to customers with churn risk ≥", 0.0, 0.90, step=0.05, key="threshold",
          help="Model score cut-off. 0 = offer to every eligible customer.")
sb.header("Offer design")
sb.slider("Free months of OnlineSecurity", 1, 12, key="months")
sb.slider("Months of revenue counted per saved customer", 6, 24, key="horizon")
sb.header("Assumptions (not data)")
sb.slider("Uptake: share who accept", 0.0, 1.0, step=0.05, key="uptake", format="%.2f")
sb.slider("Relative churn reduction for takers", 0.0, 0.50, step=0.01, key="reduction", format="%.2f",
          help="The real unknown. Needs an A/B test.")
sb.slider("Paid conversion after free months", 0.0, 1.0, step=0.05, key="conversion", format="%.2f")
sb.slider("Gross margin", 0.20, 0.90, step=0.05, key="margin", format="%.2f")
sb.slider("Cost to serve (share of add-on price)", 0.0, 1.0, step=0.05, key="cost_pct", format="%.2f")
sb.number_input("Fixed campaign cost ($)", 0, 50000, step=500, key="fixed")
sb.button("Reset to Excel base case", on_click=reset)

a = {k: st.session_state[k] for k in BASE if k != "threshold"}
a["fixed"] = float(a["fixed"])
seg_t, seg_u = segment(st.session_state.threshold), segment(0.0)

# ------------------------------------------------------------------ header
st.title("SKU Attach & Retention ROI")
st.markdown(
    "Is it worth giving at-risk telecom customers the **OnlineSecurity** add-on free for a few months? "
    "Data: IBM Telco sample (7,043 customers). Churn risk comes from a scikit-learn logistic regression "
    f"(test ROC-AUC 0.847). Eligible: month-to-month internet customers without OnlineSecurity. [Code]({REPO})"
)
st.caption("On a phone, tap » at the top left to open the inputs. Sidebar assumptions are guesses, not data. The churn-gap behind the offer is an association; "
           "its real effect needs an A/B test.")

def money(x):
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


# Threshold curve (shared by the recommendation and the ROI tab)
rows = []
for th in np.round(np.arange(0.0, 0.86, 0.05), 2):
    s_ = segment(th)
    if s_["N"]:
        r_ = roi(s_, a)
        rows.append({"Risk cut-off": th, "Net benefit ($)": r_["net"], "ROI": r_["roi"], "Customers": s_["N"]})
curve = pd.DataFrame(rows)
best_net = curve.loc[curve["Net benefit ($)"].idxmax()]
best_roi = curve.loc[curve["ROI"].idxmax()]


# Monte Carlo (shared by the recommendation and the Monte Carlo tab)
@st.cache_data
def simulate(a_items: tuple, threshold: float, n_sims: int):
    a_ = dict(a_items)
    rng = np.random.default_rng(SEED)
    draws, ranges = {}, []
    for k, (lo, mode, hi, _) in ASSUMPTIONS.items():
        half = (hi - lo) / 2
        m = float(a_[k])
        lo2, hi2 = max(m - half, 0.0), m + half
        if k != "fixed":
            hi2 = min(hi2, 1.0)
        if hi2 <= lo2:
            hi2 = lo2 + 1e-9
        m = min(max(m, lo2), hi2)
        draws[k] = rng.triangular(lo2, m, hi2, size=n_sims)
        ranges.append({"Assumption": LABELS[k], "Low": lo2, "Most likely": m, "High": hi2})
    sim = {**draws, "months": a_["months"], "horizon": a_["horizon"]}
    return draws, ranges, roi(segment(threshold), sim), roi(segment(0.0), sim)


n_sims = st.session_state.get("n_sims", 10_000)
draws, ranges, t, u = simulate(tuple(sorted(a.items())), st.session_state.threshold, n_sims)
loss_t, loss_u = float((t["net"] < 0).mean()), float((u["net"] < 0).mean())

tab_roi, tab_mc, tab_attach = st.tabs(["ROI calculator", "Monte Carlo risk", "Attach rates"])


# ------------------------------------------------------------------ ROI tab
with tab_roi:
    if seg_t["N"] == 0:
        st.warning("No customers at this threshold. Lower the risk cut-off.")
        st.stop()
    rt, ru = roi(seg_t, a), roi(seg_u, a)
    bt, bu = break_even(seg_t, a), break_even(seg_u, a)

    if best_net["Net benefit ($)"] <= 0:
        st.error("**Recommendation:** under these assumptions no cut-off makes money. Don't run the offer; "
                 "test the churn effect first.")
    else:
        worst = max(loss_t, loss_u)
        th_now = st.session_state.threshold
        risk = (f"At your current cut-off ({th_now:.2f}) or untargeted, the offer loses money in under "
                f"{int(np.ceil(worst * 100))}% of simulated scenarios."
                if worst < 0.05 else
                f"Risk check at your current cut-off ({th_now:.2f}): the offer loses money in {loss_t:.0%} of "
                f"simulated scenarios (untargeted: {loss_u:.0%}).")
        st.success(
            f"**Recommendation:** target at risk ≥ {best_roi['Risk cut-off']:.2f} for the best ROI "
            f"({best_roi['ROI']:.0%}, {best_roi['Customers']:,.0f} customers). If the goal is total dollars, "
            f"use ≥ {best_net['Risk cut-off']:.2f} ({money(best_net['Net benefit ($)'])}, "
            f"{best_net['Customers']:,.0f} customers"
            + (", almost the same as offering to everyone" if best_net["Customers"] >= 0.9 * seg_u["N"] else "")
            + f"). {risk}  \n*Based on the sidebar assumptions, which are guesses until an A/B test measures the churn effect.*"
        )

    for label, seg, r, be, other in [
        (f"Model-targeted (risk ≥ {st.session_state.threshold:.2f})", seg_t, rt, bt, ru),
        ("Untargeted (all eligible)", seg_u, ru, bu, None),
    ]:
        st.subheader(label)
        c = st.columns(5)
        c[0].metric("Customers offered", f"{seg['N']:,}")
        c[1].metric("Net benefit", money(r["net"]),
                    None if other is None else f"{money(r['net'] - other['net'])} vs untargeted")
        c[2].metric("ROI", f"{r['roi']:.0%}",
                    None if other is None else f"{(r['roi'] - other['roi']) * 100:+.0f} pts")
        c[3].metric("Net per customer", f"${r['per_customer']:,.2f}",
                    None if other is None else f"{r['per_customer'] - other['per_customer']:+,.2f}")
        c[4].metric("Break-even churn cut", f"{be:.1%}",
                    help="Relative churn reduction among takers at which net benefit = 0")

    st.markdown("#### How the targeting cut-off changes the answer")
    st.caption("Dashed line = your current cut-off. Labeled points = the best cut-off for each goal.")
    rule = alt.Chart(pd.DataFrame({"x": [st.session_state.threshold]})).mark_rule(
        color="grey", strokeDash=[4, 3]).encode(x="x:Q")
    base = alt.Chart(curve).encode(x=alt.X("Risk cut-off:Q", title="Risk cut-off"))

    def best_mark(row, field, label, fmt, color):
        d = pd.DataFrame([{"Risk cut-off": row["Risk cut-off"], field: row[field],
                           "label": f"{label}: ≥ {row['Risk cut-off']:.2f} ({fmt(row[field])})"}])
        pt = alt.Chart(d).mark_point(size=160, filled=True, color=color, stroke="black", strokeWidth=1).encode(
            x="Risk cut-off:Q", y=f"{field}:Q")
        txt = alt.Chart(d).mark_text(align="left", dx=10, dy=-12, fontWeight="bold", color=color).encode(
            x="Risk cut-off:Q", y=f"{field}:Q", text="label:N")
        return pt + txt

    c1, c2 = st.columns(2)
    c1.altair_chart((base.mark_line(point=True, color=BLUE).encode(
        y=alt.Y("Net benefit ($):Q", title="Net benefit ($)"),
        tooltip=["Risk cut-off", alt.Tooltip("Net benefit ($)", format="$,.0f"), "Customers"]) + rule
        + best_mark(best_net, "Net benefit ($)", "Most dollars", money, BLUE))
        .properties(title="Net benefit: more customers, more total dollars", height=300),
        width="stretch")
    c2.altair_chart((base.mark_line(point=True, color=ORANGE).encode(
        y=alt.Y("ROI:Q", axis=alt.Axis(format="%")),
        tooltip=["Risk cut-off", alt.Tooltip("ROI", format=".0%"), "Customers"]) + rule
        + best_mark(best_roi, "ROI", "Best ROI", lambda v: f"{v:.0%}", ORANGE))
        .properties(title="ROI: tighter targeting, better return per dollar", height=300),
        width="stretch")

    with st.expander("Line-by-line calculation (same as the Excel 'ROI Model' sheet)"):
        def lines(seg, r):
            T = seg["N"] * a["uptake"]
            return [seg["N"], seg["R"], seg["p"], seg["actual"], T, T * seg["p"] * a["reduction"],
                    r["benefit"], r["cost"], r["net"], r["roi"]]
        idx = ["Customers offered", "Avg monthly charges", "Avg predicted churn risk", "Actual churn rate",
               "Customers who accept", "Churners saved", "Total benefit", "Offer cost", "Net benefit", "ROI"]
        tbl = pd.DataFrame({"Model-targeted": lines(seg_t, rt), "Untargeted": lines(seg_u, ru)}, index=idx)
        fmt = ["{:,.0f}", "${:,.2f}", "{:.1%}", "{:.1%}", "{:,.1f}", "{:,.1f}", "${:,.0f}", "${:,.0f}",
               "${:,.0f}", "{:.1%}"]
        st.dataframe(pd.DataFrame({c: [f.format(v) for f, v in zip(fmt, tbl[c])] for c in tbl}, index=idx),
                     width="stretch")

# ------------------------------------------------------------------ Monte Carlo tab
with tab_mc:
    st.markdown(
        "Each assumption becomes a triangular range centred on the sidebar value (same widths as "
        "`src/monte_carlo.py`). Both strategies run in the **same** random scenarios, so the comparison is fair."
    )
    st.select_slider("Simulations", [1_000, 5_000, 10_000], value=10_000, key="n_sims")

    c = st.columns(3)
    c[0].metric("Median net, targeted", money(np.median(t["net"])),
                help=f"5th–95th pct: {money(np.percentile(t['net'], 5))} to {money(np.percentile(t['net'], 95))}")
    c[1].metric("Median net, untargeted", money(np.median(u["net"])),
                help=f"5th–95th pct: {money(np.percentile(u['net'], 5))} to {money(np.percentile(u['net'], 95))}")
    c[2].metric("Chance of loss", f"{loss_t:.1%} / {loss_u:.1%}", help="Targeted / untargeted")
    c = st.columns(3)
    c[0].metric("Targeted wins per customer", f"{(t['per_customer'] > u['per_customer']).mean():.0%} of runs")
    c[1].metric("Targeted wins on ROI", f"{(t['roi'] > u['roi']).mean():.0%} of runs")
    c[2].metric("Untargeted wins on total dollars", f"{(u['net'] > t['net']).mean():.0%} of runs")
    st.caption(f"5th–95th percentile of net benefit: targeted {money(np.percentile(t['net'], 5))} to "
               f"{money(np.percentile(t['net'], 95))}; untargeted {money(np.percentile(u['net'], 5))} to "
               f"{money(np.percentile(u['net'], 95))}.")

    lo_x = min(t["net"].min(), u["net"].min())
    hi_x = max(t["net"].max(), u["net"].max())
    grid = np.linspace(lo_x, hi_x, 240)
    binw = (hi_x - lo_x) / 50
    hist = pd.concat([
        pd.DataFrame({"Net benefit ($)": grid,
                      "Simulations": gaussian_kde(res["net"])(grid) * binw * len(res["net"]),
                      "Strategy": name})
        for res, name in [(t, "Model-targeted"), (u, "Untargeted")]
    ])
    color = alt.Color("Strategy:N", scale=alt.Scale(domain=["Model-targeted", "Untargeted"], range=[BLUE, ORANGE]),
                      legend=alt.Legend(orient="top", title=None))
    hbase = alt.Chart(hist).encode(
        x=alt.X("Net benefit ($):Q", title="Net benefit ($)", axis=alt.Axis(format="$,.0f")),
        y=alt.Y("Simulations:Q", title=f"Simulations per ${binw:,.0f} range"), color=color)
    curves = hbase.mark_line(strokeWidth=3)
    meds = pd.DataFrame({"x": [np.median(t["net"]), np.median(u["net"])], "Strategy": ["Model-targeted", "Untargeted"]})
    med_rules = alt.Chart(meds).mark_rule(strokeWidth=1.5).encode(x="x:Q", color=color)
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="grey", strokeDash=[5, 4], size=2).encode(x="x:Q")
    zero_txt = alt.Chart(pd.DataFrame({"x": [0], "t": ["break-even"]})).mark_text(
        align="left", dx=4, color="grey").encode(x="x:Q", y=alt.value(12), text="t:N")
    st.altair_chart((curves + med_rules + zero + zero_txt).properties(
        title="Net benefit across simulations (thin lines = medians, dashed = break-even)", height=320),
        width="stretch")

    # tornado: each input at its own 5th / 95th percentile, others at sidebar values
    tor = []
    base_net = roi(seg_t, a)["net"]
    for k in ASSUMPTIONS:
        p5, p95 = np.percentile(draws[k], [5, 95])
        lo_net, hi_net = roi(seg_t, {**a, k: p5})["net"], roi(seg_t, {**a, k: p95})["net"]
        tor.append({"Assumption": LABELS[k], "Low": min(lo_net, hi_net), "High": max(lo_net, hi_net),
                    "Swing": abs(hi_net - lo_net)})
    tor = pd.DataFrame(tor).sort_values("Swing", ascending=False)
    order = tor.Assumption.tolist()
    tchart = alt.Chart(tor).mark_bar(color=BLUE).encode(
        y=alt.Y("Assumption:N", sort=order, title=None),
        x=alt.X("Low:Q", title="Net benefit, targeted ($)"), x2="High:Q",
        tooltip=["Assumption", alt.Tooltip("Swing", format="$,.0f")])
    base_rule = alt.Chart(pd.DataFrame({"x": [base_net]})).mark_rule(color="black").encode(x="x:Q")
    st.altair_chart((tchart + base_rule).properties(
        title="What moves the answer most (each input at its 5th vs 95th percentile)", height=240),
        width="stretch")
    with st.expander("Ranges used"):
        st.dataframe(pd.DataFrame(ranges).style.format({"Low": "{:.2f}", "Most likely": "{:.2f}", "High": "{:.2f}"}),
                     width="stretch", hide_index=True)

# ------------------------------------------------------------------ Attach tab
with tab_attach:
    st.markdown("Attach rate = share of eligible customers who buy the add-on. Implied price comes from a "
                "linear regression of monthly charges on services held (R² 0.999), since the data has no price list.")
    long = rates.melt(id_vars="sku", value_vars=["churn_if_attached", "churn_if_not"],
                      var_name="Group", value_name="Churn rate")
    long["Group"] = long.Group.map({"churn_if_attached": "With add-on", "churn_if_not": "Without add-on"})
    order = rates.sort_values("attach_rate", ascending=False).sku.tolist()
    c1, c2 = st.columns(2)
    c1.altair_chart(alt.Chart(rates).mark_bar(color=BLUE).encode(
        y=alt.Y("sku:N", sort=order, title=None),
        x=alt.X("attach_rate:Q", title="Attach rate", axis=alt.Axis(format="%")),
        tooltip=["sku", alt.Tooltip("attach_rate", format=".1%"), alt.Tooltip("implied_price", format="$.2f")])
        .properties(title="Attach rate by add-on", height=380), width="stretch")
    c2.altair_chart(alt.Chart(long).mark_bar().encode(
        y=alt.Y("sku:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False)), yOffset="Group:N",
        x=alt.X("Churn rate:Q", axis=alt.Axis(format="%")),
        color=alt.Color("Group:N", scale=alt.Scale(range=["#55A868", ORANGE]), legend=alt.Legend(orient="top")),
        tooltip=["sku", "Group", alt.Tooltip("Churn rate", format=".1%")])
        .properties(title="Churn with vs without the add-on", height=380), width="stretch")
    show = rates[["sku", "eligible", "attached", "attach_rate", "churn_if_attached", "churn_if_not",
                  "churn_gap_pts", "implied_price"]].rename(columns={
        "sku": "Add-on", "eligible": "Eligible", "attached": "Attached", "attach_rate": "Attach rate",
        "churn_if_attached": "Churn with", "churn_if_not": "Churn without", "churn_gap_pts": "Gap (pts)",
        "implied_price": "Implied price"})
    st.dataframe(show.style.format({"Attach rate": "{:.1%}", "Churn with": "{:.1%}", "Churn without": "{:.1%}",
                                    "Gap (pts)": "{:.1f}", "Implied price": "${:.2f}"}),
                 width="stretch", hide_index=True)
