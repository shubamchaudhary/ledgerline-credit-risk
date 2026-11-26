"""FastAPI entry point. Run with python -m uvicorn app.app:app."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src import analytics as a
from src import assistant
from src.paths import ROOT, STATE
from src import hosted_reviews

app = FastAPI(title="Ledgerline | Portfolio monitor")
STATIC = ROOT / "app/static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def dashboard():
    return FileResponse(STATIC / "index.html")


def filters(region="", loan_type=""):
    return {k: v for k, v in (("region", region), ("loan_type", loan_type)) if v}


@app.get("/api/settings")
def settings():
    with closing(a.connect()) as db:
        return dict(
            choices=a.options(db),
            ask_enabled=bool(assistant.key()),
            model=a.model_report(db),
        )


@app.get("/api/portfolio")
def portfolio(region: str = "", loan_type: str = "", dimension: str = "loan_type"):
    if dimension not in a.DIMENSIONS:
        raise HTTPException(400, "Unknown dimension")
    with closing(a.connect()) as db:
        return a.overview(db, filters(region, loan_type), dimension)


@app.get("/api/accounts")
def accounts(
    region: str = "",
    loan_type: str = "",
    search: str = Query("", max_length=40),
    offset: int = Query(0, ge=0),
):
    where, args = a.clause(filters(region, loan_type))
    where += (" AND " if where else " WHERE ") + "instr(lower(account_id),lower(?))>0"
    args.append(search)
    with closing(a.connect()) as db:
        total = db.execute("SELECT count(*) FROM accounts" + where, args).fetchone()[0]
        rows = a.records(
            db,
            "SELECT account_id,loan_type,region,score,risk_band,exposure FROM accounts"
            + where
            + " ORDER BY score DESC,account_id LIMIT 20 OFFSET ?",
            [*args, offset],
        )
        return dict(total=total, rows=rows)


@app.get("/api/accounts/{account_id}")
def account(account_id: str):
    with closing(a.connect()) as db:
        r = db.execute(
            "SELECT * FROM accounts WHERE account_id=?", (account_id,)
        ).fetchone()
        if r is None:
            raise HTTPException(404, "Unknown account")
        item = dict(r)
        item["drivers"] = json.loads(item["drivers"])
        item["payments"] = a.records(
            db,
            "SELECT payment_month,emi_due,emi_paid,days_past_due FROM repayment_history WHERE account_id=? ORDER BY payment_month",
            (account_id,),
        )
        return item


def review_db():
    path = Path(os.getenv("REVIEW_DB", str(STATE / "reviews.sqlite")))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute(
        """CREATE TABLE IF NOT EXISTS reviews (account_id TEXT PRIMARY KEY,
            decision TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    db.commit()
    return db


@app.get("/api/flags")
def flags(
    region: str = "",
    loan_type: str = "",
    status: Literal["All", "Pending", "Confirmed", "Dismissed"] = "Pending",
    offset: int = Query(0, ge=0),
):
    where, args = a.clause(filters(region, loan_type))
    with closing(a.connect()) as db:
        items = a.records(
            db,
            "SELECT account_id,loan_type,region,prior_dpd,latest_dpd,change_dpd FROM flags"
            + where
            + " ORDER BY change_dpd DESC,account_id",
            args,
        )
    if os.getenv("VERCEL") == "1":
        decisions = hosted_reviews.decisions()
    else:
        with closing(review_db()) as db:
            decisions = dict(db.execute("SELECT account_id,decision FROM reviews"))
    for item in items:
        item["decision"] = decisions.get(item["account_id"], "Pending")
    items = [r for r in items if status == "All" or r["decision"] == status]
    return dict(rows=items[offset : offset + 20], total=len(items))


class Decision(BaseModel):
    decision: Literal["Confirmed", "Dismissed"]


@app.put("/api/flags/{account_id}")
def decide(account_id: str, body: Decision):
    with closing(a.connect()) as db:
        if not db.execute(
            "SELECT 1 FROM flags WHERE account_id=?", (account_id,)
        ).fetchone():
            raise HTTPException(404, "Unknown flag")
    if os.getenv("VERCEL") == "1":
        hosted_reviews.save(account_id, body.decision)
    else:
        with closing(review_db()) as db, db:
            db.execute(
                """INSERT INTO reviews (account_id,decision) VALUES (?,?)
           ON CONFLICT(account_id) DO UPDATE SET decision=excluded.decision,updated_at=CURRENT_TIMESTAMP""",
                (account_id, body.decision),
            )
    return {"decision": body.decision}


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    region: str = ""
    loan_type: str = ""


@app.post("/api/ask")
def ask(body: Question):
    with closing(a.connect()) as db:
        try:
            return assistant.answer(
                db, body.question, filters(body.region, body.loan_type)
            )
        except assistant.ProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from None
