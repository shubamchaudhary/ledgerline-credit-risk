"""Read-only, parameterized portfolio analytics shared by the API and the assistant."""

from contextlib import closing
import json
import sqlite3

from src.paths import portfolio_path

DIMENSIONS = {
    "loan_type": "Loan type",
    "region": "Region",
    "employment_type": "Employment",
    "income_band": "Annual income",
    "age_band": "Age",
    "risk_band": "Risk segment",
}
METRICS = {
    "default_rate": "AVG(target_default)",
    "exposure": "SUM(exposure)",
    "accounts": "COUNT(*)",
    "defaults": "SUM(target_default)",
    "customers": "COUNT(DISTINCT customer_id)",
}
LABELS = {
    "default_rate": "Observed default rate",
    "exposure": "Outstanding exposure",
    "accounts": "Accounts",
    "defaults": "Defaulted accounts",
    "customers": "Customers",
}


def connect():
    db = sqlite3.connect(f"{portfolio_path().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def records(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def clause(filters):
    if any(k not in DIMENSIONS for k in filters):
        raise ValueError("Unknown filter")
    return (
        " WHERE " + " AND ".join(f"{k}=?" for k in filters) if filters else "",
        list(filters.values()),
    )


def options(db):
    return {
        key: [
            row[0]
            for row in db.execute(f"SELECT DISTINCT {key} FROM accounts ORDER BY 1")
        ]
        for key in DIMENSIONS
    }


def slices(db, dimension, filters):
    if dimension not in DIMENSIONS:
        raise ValueError("Unknown dimension")
    where, args = clause(filters)
    return records(
        db,
        f"""SELECT {dimension} AS label,COUNT(*) AS accounts,SUM(target_default) AS defaults,
        AVG(target_default) AS rate,SUM(exposure) AS exposure FROM accounts {where}
        GROUP BY {dimension} ORDER BY rate DESC,label""",
        args,
    )


def insights(db, filters):
    where, args = clause(filters)
    result = []
    for dimension, implication in [
        ("income_band", "Use the income split when reviewing affordability."),
        (
            "employment_type",
            "Compare repayment performance within this employment group.",
        ),
        (
            "loan_type",
            "Prioritize product-level review where observed defaults are most frequent.",
        ),
    ]:
        groups = slices(db, dimension, filters)
        if groups:
            r = groups[0]
            result.append(
                dict(
                    title=f"{r['label']} · {r['rate']:.1%} default rate",
                    body=f"{int(r['defaults']):,} of {r['accounts']:,} accounts defaulted, the highest observed rate in the selected {DIMENSIONS[dimension].lower()} breakdown. {implication}",
                )
            )
    regions = slices(db, "region", filters)
    if regions:
        r = max(regions, key=lambda v: v["exposure"])
        result.append(
            dict(
                title=f"{r['label']} · largest outstanding balance",
                body=f"${r['exposure']:,.2f} remains across {r['accounts']:,} accounts. Include this region in concentration stress tests.",
            )
        )
    cross = records(
        db,
        f"""SELECT loan_type,employment_type,COUNT(*) n,SUM(target_default) d,
        AVG(target_default) rate FROM accounts {where} GROUP BY loan_type,employment_type
        HAVING COUNT(*)>=50 ORDER BY rate DESC,n DESC,loan_type,employment_type LIMIT 1""",
        args,
    )
    if cross:
        r = cross[0]
        result.append(
            dict(
                title=f"{r['loan_type']} × {r['employment_type']} · {r['rate']:.1%}",
                body=f"{int(r['d']):,} of {r['n']:,} accounts defaulted. Compare this product and employment combination with its broader product before changing review policy. Only groups of 50+ are ranked.",
            )
        )
    return result


def overview(db, filters, dimension):
    where, args = clause(filters)
    summary = dict(
        db.execute(
            f"""SELECT COUNT(*) AS accounts, COUNT(DISTINCT customer_id) AS customers,
        SUM(exposure) AS exposure,SUM(target_default) AS defaults,AVG(target_default) AS rate FROM accounts {where}""",
            args,
        ).fetchone()
    )
    trend = records(
        db,
        f"""SELECT substr(origination_date,1,4) AS year,COUNT(*) n,AVG(target_default) AS rate
                     FROM accounts {where} GROUP BY year ORDER BY year""",
        args,
    )
    return dict(
        summary=summary,
        segments=slices(db, dimension, filters),
        trend=trend,
        bands=slices(db, "risk_band", filters),
        insights=insights(db, filters),
    )


def model_report(db):
    return json.loads(
        db.execute("SELECT value FROM metadata WHERE key='model'").fetchone()[0]
    )


def amount(metric, value):
    if metric == "default_rate":
        return f"{value:.2%}"
    if metric == "exposure":
        return f"${value:,.2f}"
    return f"{int(value):,}"
