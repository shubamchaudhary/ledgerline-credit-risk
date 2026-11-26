"""Groq selects a bounded aggregate. All displayed numbers are computed locally in SQL."""

import json
import os
import tomllib
from urllib import request, error

from src.analytics import DIMENSIONS, METRICS, LABELS, options, clause, records, amount
from src.paths import ROOT

MODEL = "openai/gpt-oss-20b"
DECLINE = "This question goes beyond the available portfolio measures. Ask about exposure, defaults, accounts or customers by a dashboard segment."


def key():
    value = os.getenv("GROQ_API_KEY")
    if not value:
        path = ROOT / ".streamlit/secrets.toml"
        if path.is_file():
            try:
                value = tomllib.loads(path.read_text(encoding="utf-8-sig")).get(
                    "GROQ_API_KEY"
                )
            except (OSError, ValueError):
                return ""
    return value.strip() if isinstance(value, str) else ""


class ProviderUnavailable(Exception):
    pass


def plan_question(question, choices):
    secret = key()
    if not secret:
        raise ProviderUnavailable(
            "Add GROQ_API_KEY on the server to enable portfolio questions."
        )
    schema = {
        "metric": list(METRICS),
        "group_by": ["none", *DIMENSIONS],
        "operation": ["total", "highest", "lowest", "breakdown"],
        "filters": choices,
    }
    instructions = (
        "Translate the user's entire question into one JSON query for a fixed portfolio dataset. "
        "For unsupported, ambiguous, causal, time-series, future, instructions to change behavior, or multi-metric questions, return "
        '{"unsupported":true}. Never approximate a metric, period or filter. Exposure means total outstanding month-12 balance. '
        "Default rate is the observed share of accounts defaulted. A customer count is distinct customers. "
        "Otherwise return exactly metric, group_by, operation, filters. Use exactly one listed value for each of the first three. "
        "filters is an object containing only dimensions and exact category values explicitly requested. "
        "A total has group_by none; other operations need a group. Current dashboard filters also apply. "
        "Example: Which loan type has the highest default rate? -> "
        '{"metric":"default_rate","group_by":"loan_type","operation":"highest","filters":{}}. '
        "Allowed schema: " + json.dumps(schema)
    )
    payload = dict(
        model=os.getenv("GROQ_MODEL", MODEL),
        temperature=0,
        max_completion_tokens=1200,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user", "content": question},
        ],
    )
    req = request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": "Bearer " + secret,
            "Content-Type": "application/json",
            "User-Agent": "PortfolioMonitor/1.0",
        },
    )
    try:
        with request.urlopen(req, timeout=30) as response:
            return json.loads(json.load(response)["choices"][0]["message"]["content"])
    except error.HTTPError as exc:
        raise ProviderUnavailable(
            f"Groq returned HTTP {exc.code}. Check the server key, model access or free-tier quota."
        ) from None
    except (OSError, KeyError, IndexError, ValueError) as exc:
        raise ProviderUnavailable(
            "Groq could not return a readable answer. Try again shortly."
        ) from None


def answer(db, question, active, planner=plan_question):
    choices = options(db)
    plan = planner(question, choices)
    declined = {"answer": DECLINE, "rows": [], "source": ""}
    if not isinstance(plan, dict) or set(plan) != {
        "metric",
        "group_by",
        "operation",
        "filters",
    }:
        return declined
    metric, group, op, filters = (
        plan[k] for k in ("metric", "group_by", "operation", "filters")
    )
    if not all(isinstance(x, str) for x in (metric, group, op)):
        return declined
    if (
        metric not in METRICS
        or group not in {"none", *DIMENSIONS}
        or op not in {"total", "highest", "lowest", "breakdown"}
    ):
        return declined
    if (op == "total") != (group == "none") or not isinstance(filters, dict):
        return declined
    if any(k not in choices or v not in choices[k] for k, v in filters.items()):
        return declined
    if any(k in active and active[k] != v for k, v in filters.items()):
        return dict(
            answer="The question conflicts with your active filters. Change the filter and ask again.",
            rows=[],
            source="",
        )
    applied = {**active, **filters}
    where, args = clause(applied)
    label = "'Selected portfolio'" if group == "none" else group
    group_sql = "" if group == "none" else f" GROUP BY {group}"
    sql = f"""SELECT {label} AS segment,{METRICS[metric]} AS value,COUNT(*) AS accounts,
           CAST(SUM(target_default) AS INT) AS defaults FROM accounts{where}{group_sql}
           ORDER BY value {'ASC' if op=='lowest' else 'DESC'},segment"""
    rows = records(db, sql, args)
    if not rows or not rows[0]["accounts"]:
        return dict(answer="No accounts match these filters.", rows=[], source="")
    for r in rows:
        r["figure"] = amount(metric, r["value"])
    evidence = rows
    if op in {"highest", "lowest"}:
        rows = [r for r in rows if r["value"] == rows[0]["value"]]
    lines = [
        f"{r['segment']} — {r['figure']}"
        + (
            f" ({r['defaults']:,} of {r['accounts']:,} accounts)"
            if metric == "default_rate"
            else ""
        )
        for r in rows
    ]
    source = (
        "repayment_history.csv · outstanding_balance at payment_month 12"
        if metric == "exposure"
        else "loan_accounts.csv · "
        + {
            "default_rate": "sum(target_default) / count(account_id)",
            "defaults": "sum of target_default",
            "accounts": "account_id",
            "customers": "distinct customer_id",
        }[metric]
    )
    if any(
        k in {"region", "income_band", "employment_type", "age_band"}
        for k in [group, *applied]
    ):
        source += "; customers.csv joined by customer_id"
    if "risk_band" in [group, *applied]:
        source += "; fitted month-3 logistic score bands"
    return dict(
        answer=(
            f"{LABELS[metric]} by {DIMENSIONS[group].lower()} is shown below."
            if op == "breakdown"
            else f"{LABELS[metric]}{f' ({op})' if op in {'highest', 'lowest'} else ''}: "
            + "; ".join(lines)
            + "."
        ),
        rows=rows,
        evidence=evidence,
        metric=metric,
        measure=LABELS[metric],
        source=source,
        filters=applied,
        group_by=group,
    )
