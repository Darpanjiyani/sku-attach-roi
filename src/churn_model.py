"""Step 2: churn model with scikit-learn.

Compares a no-skill baseline, logistic regression and gradient boosting with
5-fold stratified cross-validation on a training split, then scores the
held-out test split once. Risk scores for every customer are out-of-fold
predictions, so no customer is scored by a model that saw its label.
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import (StratifiedKFold, cross_val_predict,
                                     cross_val_score, train_test_split)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from common import FIG, OUT, load

SEED = 42
NUMERIC = ["tenure", "MonthlyCharges", "TotalCharges", "SeniorCitizen"]


def features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, list[str]]:
    y = (df.Churn == "Yes").astype(int)
    X = df.drop(columns=["customerID", "Churn"])
    categorical = [c for c in X.columns if c not in NUMERIC]
    return X, y, categorical


def models(categorical: list[str]) -> dict:
    prep = ColumnTransformer([
        ("num", StandardScaler(), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="ignore"), categorical),
    ])
    return {
        "baseline (class prior)": Pipeline([("prep", prep), ("m", DummyClassifier(strategy="prior"))]),
        "logistic regression": Pipeline([("prep", prep), ("m", LogisticRegression(max_iter=2000, C=1.0))]),
        "gradient boosting": Pipeline([("prep", prep), ("m", HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=300, max_depth=3, l2_regularization=1.0, random_state=SEED))]),
    }


def top_decile_lift(y: np.ndarray, p: np.ndarray) -> float:
    cut = np.quantile(p, 0.9)
    return float(y[p >= cut].mean() / y.mean())


def main() -> dict:
    df = load()
    X, y, cat = features(df)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.25, stratify=y, random_state=SEED)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)

    results = {}
    for name, pipe in models(cat).items():
        cv_auc = cross_val_score(pipe, X_tr, y_tr, cv=cv, scoring="roc_auc")
        pipe.fit(X_tr, y_tr)
        p = pipe.predict_proba(X_te)[:, 1]
        results[name] = {
            "cv_auc_mean": round(float(cv_auc.mean()), 4),
            "cv_auc_std": round(float(cv_auc.std()), 4),
            "test_auc": round(float(roc_auc_score(y_te, p)), 4),
            "test_pr_auc": round(float(average_precision_score(y_te, p)), 4),
            "test_top_decile_lift": round(top_decile_lift(y_te.to_numpy(), p), 2),
        }

    best = max((n for n in results if "baseline" not in n), key=lambda n: results[n]["cv_auc_mean"])

    # Out-of-fold risk scores for all 7,043 customers with the chosen model.
    oof = cross_val_predict(models(cat)[best], X, y, cv=cv, method="predict_proba")[:, 1]
    scored = df[["customerID"]].copy()
    scored["churn_risk"] = oof.round(4)
    scored.to_csv(OUT / "risk_scores.csv", index=False)

    # Calibration check: mean predicted risk vs actual churn per risk decile.
    dec = pd.qcut(oof, 10, labels=False, duplicates="drop")
    calib = (pd.DataFrame({"decile": dec + 1, "pred": oof, "actual": y})
             .groupby("decile").agg(mean_pred=("pred", "mean"), actual_rate=("actual", "mean"))
             .round(3).reset_index())
    calib.to_csv(OUT / "calibration_by_decile.csv", index=False)

    # Logistic regression coefficients for the add-on features (direction check).
    lr = models(cat)["logistic regression"].fit(X, y)
    names = lr.named_steps["prep"].get_feature_names_out()
    coefs = pd.Series(lr.named_steps["m"].coef_[0], index=names)
    addon_coefs = {k.replace("cat__", ""): round(float(v), 3)
                   for k, v in coefs.items() if k.endswith("_Yes") and any(
                       a in k for a in ["Security", "TechSupport", "Backup", "Protection", "Streaming"])}

    summary = {"models": results, "chosen_model": best,
               "oof_auc_all_customers": round(float(roc_auc_score(y, oof)), 4),
               "logit_addon_coefficients": addon_coefs}
    (OUT / "model_metrics.json").write_text(json.dumps(summary, indent=2))

    fig, ax = plt.subplots(figsize=(5, 4))
    ax.plot(calib.mean_pred * 100, calib.actual_rate * 100, "o-", color="#4C72B0")
    ax.plot([0, 80], [0, 80], "--", color="grey", lw=1)
    ax.set_xlabel("Mean predicted churn risk (%)")
    ax.set_ylabel("Actual churn rate (%)")
    ax.set_title(f"Calibration by risk decile ({best})")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "calibration.png", dpi=150)
    plt.close(fig)

    print(json.dumps(summary, indent=2))
    print(calib.to_string(index=False))
    return summary


if __name__ == "__main__":
    main()
