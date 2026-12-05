"""Monte Carlo risk analysis for the free-OnlineSecurity retention offer.

The Excel model gives one answer from one set of guesses. Here, every
uncertain guess becomes a range. The script draws 10,000 random
"what-if worlds", runs the same ROI math in each one, and reports how the
results spread out.

Steps
1. Rebuild the Excel ROI formulas in Python (roi()).
2. Check that the base-case inputs give Excel's exact numbers. Stop if not.
3. Draw 10,000 sets of assumptions from the ranges in ASSUMPTIONS.
4. Run both strategies (model-targeted vs untargeted) in the SAME worlds,
   so the head-to-head comparison is fair.
5. Summarize: percentiles, chance of losing money, which strategy wins,
   and which assumption moves the answer most (tornado).

Run after src/run_all.py, with the workbook recalculated (open and save it
in Excel, or run LibreOffice recalc), because step 2 reads Excel's values.
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from openpyxl import load_workbook
from scipy.stats import spearmanr

from common import FIG, OUT, load

# ---------------------------------------------------------------------------
# CONFIG: change ranges here. Every range is an ASSUMPTION, not data.
# Triangular(low, mode, high): values near the mode are most likely, values
# outside low..high never happen. The mode is the current Excel value, and
# each range is symmetric around it, so the average draw equals the Excel guess.
# ---------------------------------------------------------------------------
ASSUMPTIONS = {
    # key: (low, mode, high, why)
    "uptake": (0.30, 0.50, 0.70,
               "No data on acceptance of a free add-on. Wide: 30-70% covers a weak "
               "and a strong campaign."),
    "reduction": (0.00, 0.15, 0.30,
                  "The big unknown. Low end 0% = the offer does nothing (possible, since the "
                  "churn gap is only an association). High end 30% stays well below the raw "
                  "gap; the model's adjusted odds ratio (0.81) sits inside the range."),
    "conversion": (0.10, 0.25, 0.40,
                   "Unknown share who keep paying after the free months. Wide range."),
    "margin": (0.50, 0.60, 0.70,
               "Telecom service margins are better known; narrower range."),
    "cost_pct": (0.20, 0.30, 0.40,
                 "Cost to serve a software add-on; moderate range."),
    "fixed": (4000.0, 5000.0, 6000.0,
              "Campaign build cost is easy to quote in advance; narrow range."),
}
# Fixed, not simulated: these are offer-design choices or come from data.
FIXED = {
    "months": 6,       # free months: we choose this
    "horizon": 12,     # value window: an accounting choice, not a guess
    "threshold": 0.50, # targeting cut-off: we choose this
}
N_SIMS = 10_000
SEED = 2026
EXCEL = OUT / "Attach_Rate_ROI_Model.xlsx"
LABELS = {"uptake": "Uptake", "reduction": "Churn reduction", "conversion": "Paid conversion",
          "margin": "Gross margin", "cost_pct": "Cost to serve", "fixed": "Campaign cost"}


def segments() -> dict:
    """Same customer filters as the Excel COUNTIFS/AVERAGEIFS formulas."""
    df = load().merge(pd.read_csv(OUT / "risk_scores.csv"), on="customerID")
    price = pd.read_csv(OUT / "attach_rates.csv").set_index("sku").loc["OnlineSecurity", "implied_price"]
    base = df[(df.Contract == "Month-to-month") & (df.InternetService != "No") & (df.OnlineSecurity == "No")]
    out = {}
    for name, th in [("targeted", FIXED["threshold"]), ("untargeted", 0.0)]:
        s = base[base.churn_risk >= th]
        out[name] = {"N": len(s), "R": s.MonthlyCharges.mean(), "p": s.churn_risk.mean(), "price": float(price)}
    return out


def roi(seg: dict, a: dict) -> dict:
    """The Excel 'ROI Model' column, line by line. Works on numbers or numpy arrays."""
    N, R, p, price = seg["N"], seg["R"], seg["p"], seg["price"]
    months, horizon = a.get("months", FIXED["months"]), a.get("horizon", FIXED["horizon"])
    T = N * a["uptake"]                                      # customers who accept
    saved = T * p * a["reduction"]                           # churners saved
    retained = saved * R * a["margin"] * horizon             # margin kept from saved customers
    conversions = T * (1 - p * (1 - a["reduction"])) * a["conversion"]
    addon = conversions * price * a["margin"] * max(horizon - months, 0)
    benefit = retained + addon
    cost = T * price * a["cost_pct"] * months + a["fixed"]
    net = benefit - cost
    return {"net": net, "roi": net / cost, "per_customer": net / N, "cost": cost, "benefit": benefit}


def break_even(seg: dict, a: dict) -> float:
    """Churn reduction at which net benefit = 0 (the Excel 'Break-even' row)."""
    N, R, p, price = seg["N"], seg["R"], seg["p"], seg["price"]
    months, horizon = a.get("months", FIXED["months"]), a.get("horizon", FIXED["horizon"])
    T = N * a["uptake"]
    paid = a["conversion"] * price * a["margin"] * max(horizon - months, 0)
    cost = T * price * a["cost_pct"] * months + a["fixed"]
    denom = T * p * (R * a["margin"] * horizon + paid)
    return (cost - T * (1 - p) * paid) / denom if denom else float("nan")


def check_against_excel(segs: dict) -> None:
    """Step 2: base case must equal Excel, or nothing after this is trustworthy."""
    wb = load_workbook(EXCEL, data_only=True)
    rm, ip = wb["ROI Model"], wb["Inputs"]
    if rm["B20"].value is None:
        sys.exit("Excel values not calculated yet: open and save the workbook in Excel "
                 "(or run LibreOffice recalc), then run this again.")
    excel_inputs = {"threshold": ip["B5"].value, "months": ip["B6"].value, "cost_pct": ip["B7"].value,
                    "uptake": ip["B8"].value, "reduction": ip["B9"].value, "margin": ip["B10"].value,
                    "horizon": ip["B11"].value, "conversion": ip["B12"].value, "fixed": ip["B13"].value}
    base = {k: v[1] for k, v in ASSUMPTIONS.items()}
    for k in base:
        assert abs(base[k] - excel_inputs[k]) < 1e-9, f"config mode for {k} != Excel input"
    for k in FIXED:
        assert FIXED[k] == excel_inputs[k], f"fixed {k} != Excel input"

    problems = []
    for name, col in [("targeted", "B"), ("untargeted", "C")]:
        seg, py = segs[name], roi(segs[name], base)
        pairs = {"customers": (seg["N"], rm[f"{col}6"].value),
                 "avg monthly charges": (seg["R"], rm[f"{col}7"].value),
                 "avg churn risk": (seg["p"], rm[f"{col}8"].value),
                 "net benefit": (py["net"], rm[f"{col}20"].value),
                 "ROI": (py["roi"], rm[f"{col}21"].value)}
        for what, (pv, ev) in pairs.items():
            if abs(pv - ev) > 0.005:
                problems.append(f"{name} {what}: Python {pv} vs Excel {ev}")
        print(f"{name:>10}: Python net ${py['net']:,.2f}, ROI {py['roi']:.1%} | "
              f"Excel net ${rm[f'{col}20'].value:,.2f}, ROI {rm[f'{col}21'].value:.1%}")
    if problems:
        sys.exit("STOP - Python does not match Excel:\n" + "\n".join(problems))
    print("Base case matches Excel to the cent.")


def draw(rng: np.random.Generator, n: int) -> dict:
    """Step 3: one random value per assumption per world."""
    return {k: rng.triangular(lo, mode, hi, size=n) for k, (lo, mode, hi, _) in ASSUMPTIONS.items()}


def summarize(res: dict, name: str) -> dict:
    net, r, per = res["net"], res["roi"], res["per_customer"]
    q = lambda x, k: float(np.percentile(x, k))
    return {"strategy": name,
            "median_net_benefit": q(net, 50), "p5_net_benefit": q(net, 5), "p95_net_benefit": q(net, 95),
            "median_roi": q(r, 50), "p5_roi": q(r, 5), "p95_roi": q(r, 95),
            "median_net_per_customer": q(per, 50),
            "p5_net_per_customer": q(per, 5), "p95_net_per_customer": q(per, 95),
            "prob_loss": float((net < 0).mean())}


def tornado(seg: dict) -> pd.DataFrame:
    """Step 5: move ONE assumption to its 5th / 95th percentile, keep the rest at base."""
    base = {k: v[1] for k, v in ASSUMPTIONS.items()}
    base_net = roi(seg, base)["net"]
    rows = []
    rng = np.random.default_rng(SEED)
    for k, (lo, mode, hi, _) in ASSUMPTIONS.items():
        x = rng.triangular(lo, mode, hi, size=200_000)
        p5, p95 = np.percentile(x, [5, 95])
        low = roi(seg, {**base, k: p5})["net"]
        high = roi(seg, {**base, k: p95})["net"]
        rows.append({"assumption": LABELS[k], "p5_value": p5, "p95_value": p95,
                     "net_at_p5": low, "net_at_p95": high, "swing": abs(high - low),
                     "base_net": base_net})
    return pd.DataFrame(rows).sort_values("swing", ascending=False).reset_index(drop=True)


def plot_hist(t: dict, u: dict, path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.2))
    bins = np.linspace(min(t["net"].min(), u["net"].min()), max(t["net"].max(), u["net"].max()), 70)
    ax.hist(u["net"] / 1000, bins=bins / 1000, alpha=0.55, color="#DD8452", label="Untargeted (2,631 customers)")
    ax.hist(t["net"] / 1000, bins=bins / 1000, alpha=0.55, color="#4C72B0", label="Model-targeted (1,466 customers)")
    ax.axvline(0, color="black", lw=1.5, ls="--")
    ax.text(0, ax.get_ylim()[1] * 0.95, " break-even ($0)", va="top", fontsize=9)
    for res, c, nm in [(t, "#4C72B0", "targeted"), (u, "#DD8452", "untargeted")]:
        ax.axvline(np.median(res["net"]) / 1000, color=c, lw=1, label=f"Median, {nm}")
    ax.set_xlabel("Net benefit ($ thousands)")
    ax.set_ylabel("Simulations (of 10,000)")
    ax.set_title("Monte Carlo: net benefit of the free OnlineSecurity offer")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_tornado(tor: pd.DataFrame, path) -> None:
    d = tor.iloc[::-1]
    base = d.base_net.iloc[0] / 1000
    y = np.arange(len(d))
    fig, ax = plt.subplots(figsize=(7, 3.6))
    lo, hi = d[["net_at_p5", "net_at_p95"]].min(axis=1) / 1000, d[["net_at_p5", "net_at_p95"]].max(axis=1) / 1000
    ax.barh(y, hi - base, left=base, color="#55A868")
    ax.barh(y, lo - base, left=base, color="#C44E52")
    ax.axvline(base, color="black", lw=1)
    ax.set_yticks(y, d.assumption)
    ax.set_xlabel("Net benefit, model-targeted ($ thousands)")
    ax.set_title("What moves net benefit most (input at its 5th vs 95th pct)")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    segs = segments()
    check_against_excel(segs)                                  # step 2

    rng = np.random.default_rng(SEED)
    a = draw(rng, N_SIMS)                                      # step 3
    t, u = roi(segs["targeted"], a), roi(segs["untargeted"], a)  # step 4: same worlds

    summary = pd.DataFrame([summarize(t, "model-targeted"), summarize(u, "untargeted")])
    head = {"prob_targeted_higher_total_net": float((t["net"] > u["net"]).mean()),
            "prob_targeted_higher_net_per_customer": float((t["per_customer"] > u["per_customer"]).mean()),
            "prob_targeted_higher_roi": float((t["roi"] > u["roi"]).mean())}
    tor = tornado(segs["targeted"])                            # step 5
    rank = {LABELS[k]: round(float(spearmanr(a[k], t["net"])[0]), 3) for k in ASSUMPTIONS}

    FIG.mkdir(parents=True, exist_ok=True)
    out = summary.copy()
    for k, v in head.items():
        out[k] = v
    out.to_csv(OUT / "monte_carlo_summary.csv", index=False, float_format="%.4f")
    tor.to_csv(OUT / "monte_carlo_tornado.csv", index=False, float_format="%.4f")
    pd.DataFrame([{"assumption": LABELS[k], "low": lo, "mode": m, "high": hi, "why": why}
                  for k, (lo, m, hi, why) in ASSUMPTIONS.items()]).to_csv(
        OUT / "monte_carlo_assumptions.csv", index=False)
    plot_hist(t, u, FIG / "monte_carlo_net_benefit.png")
    plot_tornado(tor, FIG / "monte_carlo_tornado.png")

    pd.set_option("display.width", 160)
    print(f"\n{N_SIMS:,} simulations, seed {SEED}")
    print(summary.round(3).to_string(index=False))
    print(head)
    print(tor[["assumption", "p5_value", "p95_value", "net_at_p5", "net_at_p95", "swing"]].round(2).to_string(index=False))
    print("Spearman rank correlation with targeted net benefit:", rank)


if __name__ == "__main__":
    main()
