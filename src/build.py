"""Ingest the original CSVs, validate their grain, fit models and publish one snapshot."""

import csv
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from contextlib import closing

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local"
DATABASE = STATE / "portfolio.sqlite"
TABLES = (
    "customers",
    "loan_accounts",
    "bureau_credit",
    "repayment_history",
    "collections_events",
)
NUMERIC = set(
    """age years_employed annual_income num_dependents years_at_residence loan_amount
interest_rate_pct tenure_months collateral_flag target_default sanctioned_amount outstanding_amount
days_past_due payment_month emi_due emi_paid outstanding_balance amount_recovered""".split()
)
FEATURES = {
    "early_max_dpd": "Peak days past due · months 1–3",
    "early_missed": "Missed payments · months 1–3",
    "annual_income": "Annual income (USD)",
    "prior_lines": "Bureau lines opened by month 3",
    "prior_writeoffs": "Bureau write-offs closed by month 3",
    "loan_to_income": "Original loan relative to annual income",
}


def ingest(db):
    for table in TABLES:
        with (ROOT / "data/raw" / (table + ".csv")).open(
            encoding="utf-8-sig", newline=""
        ) as stream:
            reader = csv.DictReader(stream)
            columns = reader.fieldnames
            definitions = ", ".join(
                f"{col} {'REAL' if col in NUMERIC else 'TEXT'}" for col in columns
            )
            db.execute(f"CREATE TABLE {table} ({definitions})")
            placeholders = ",".join("?" for _ in columns)
            db.executemany(
                f"INSERT INTO {table} VALUES ({placeholders})",
                ([row[c] if row[c] != "" else None for c in columns] for row in reader),
            )
    for child, parent, key in [
        ("loan_accounts", "customers", "customer_id"),
        ("bureau_credit", "customers", "customer_id"),
        ("repayment_history", "loan_accounts", "account_id"),
        ("collections_events", "loan_accounts", "account_id"),
    ]:
        if db.execute(
            f"SELECT COUNT(*) FROM {child} c LEFT JOIN {parent} p USING({key}) WHERE p.{key} IS NULL"
        ).fetchone()[0]:
            raise ValueError(f"Orphaned {key} in {child}")
    db.executescript((ROOT / "src/portfolio.sql").read_text(encoding="utf-8"))
    invalid = db.execute(
        """SELECT count(*) FROM portfolio WHERE months_seen IS NOT 12
        OR exposure IS NULL OR target_default NOT IN (0,1) OR target_default IS NULL
        OR annual_income<=0 OR annual_income IS NULL"""
    ).fetchone()[0]
    if (
        invalid
        or db.execute("SELECT count(*) FROM portfolio").fetchone()
        != db.execute("SELECT count(*) FROM loan_accounts").fetchone()
    ):
        raise ValueError("Account coverage or target validation failed")
    db.execute("ALTER TABLE portfolio ADD COLUMN loan_to_income REAL")
    db.execute("UPDATE portfolio SET loan_to_income=loan_amount/annual_income")


def fit(db):
    columns = ", ".join(FEATURES)
    rows = db.execute(
        f"SELECT account_id,customer_id,target_default,{columns} FROM portfolio ORDER BY account_id"
    ).fetchall()
    x = np.array([row[3:] for row in rows], dtype=float)
    y = np.array([row[2] for row in rows], dtype=int)
    groups = np.array([row[1] for row in rows])
    if not np.isfinite(x).all():
        raise ValueError("Required month-three model inputs are missing")
    train, test = next(
        GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42).split(
            x, y, groups
        )
    )
    scaler = StandardScaler().fit(x[train])
    scaled = scaler.transform(x)
    logistic = LogisticRegression(max_iter=1000, random_state=42).fit(
        scaled[train], y[train]
    )
    tree = DecisionTreeClassifier(
        max_depth=4, min_samples_leaf=100, random_state=42
    ).fit(x[train], y[train])
    results = []
    for name, prob in [
        ("Logistic regression", logistic.predict_proba(scaled[test])[:, 1]),
        ("Decision tree", tree.predict_proba(x[test])[:, 1]),
    ]:
        auc = roc_auc_score(y[test], prob)
        fpr, tpr, _ = roc_curve(y[test], prob)
        results.append(
            dict(model=name, auc=auc, ks=float(max(tpr - fpr)), gini=2 * auc - 1)
        )
    report = dict(
        metrics=results,
        test_accounts=len(test),
        train_accounts=len(train),
        test_customers=len(set(groups[test])),
        train_customers=len(set(groups[train])),
        importance=[
            dict(feature=label, coefficient=float(weight), tree_importance=float(tw))
            for label, weight, tw in zip(
                FEATURES.values(), logistic.coef_[0], tree.feature_importances_
            )
        ],
    )
    db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT)")
    db.execute("INSERT INTO metadata VALUES ('model',?)", (json.dumps(report),))
    db.execute(
        "CREATE TABLE scores (account_id TEXT PRIMARY KEY, score REAL, risk_band TEXT, drivers TEXT)"
    )
    scores = logistic.predict_proba(scaled)[:, 1]
    contributions = scaled * logistic.coef_[0]
    for row, score, weights in zip(rows, scores, contributions):
        drivers = [
            dict(
                feature=list(FEATURES.values())[i],
                value=row[3 + i],
                effect=float(weights[i]),
            )
            for i in np.argsort(-abs(weights))
        ]
        band = "Elevated" if score >= 0.30 else "Watch" if score >= 0.10 else "Lower"
        db.execute(
            "INSERT INTO scores VALUES (?,?,?,?)",
            (row[0], float(score), band, json.dumps(drivers)),
        )
    db.execute(
        """CREATE VIEW accounts AS SELECT p.*,s.score,s.risk_band,s.drivers
                FROM portfolio p JOIN scores s USING(account_id)"""
    )
    # Require a substantial increase relative to this account's established repayment history.
    db.execute(
        """CREATE VIEW flags AS SELECT *,latest_dpd-prior_dpd AS change_dpd FROM accounts
               WHERE latest_dpd>=30 AND latest_dpd-prior_dpd>=20"""
    )
    return report


def build():
    STATE.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=STATE, delete=False, suffix=".sqlite") as temp:
        path = Path(temp.name)
    try:
        with closing(sqlite3.connect(path)) as db:
            ingest(db)
            report = fit(db)
            db.commit()
        os.replace(path, DATABASE)
    finally:
        path.unlink(missing_ok=True)
    return report


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
    from src.documents import generate

    generate()
