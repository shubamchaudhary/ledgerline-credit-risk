"""Produce the two required one-page PDFs from the fitted database."""

from contextlib import closing
from html import escape
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfgen.canvas import Canvas
from src.analytics import connect, insights, model_report
from src.build import ROOT

W, H = A4
GREEN = "#174d40"
INK = "#19342d"


def paragraph(c, text, x, y, width, size=10, bold=False, color=INK):
    style = ParagraphStyle(
        "line",
        fontName="Helvetica-Bold" if bold else "Helvetica",
        fontSize=size,
        leading=size * 1.36,
        textColor=HexColor(color),
    )
    p = Paragraph(escape(text), style)
    _, height = p.wrap(width, 700)
    p.drawOn(c, x, y - height)
    return y - height


def page(name, title, subtitle):
    c = Canvas(str(ROOT / "docs" / name), pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setFillColor(HexColor(GREEN))
    c.rect(0, H - 114, W, 114, fill=1, stroke=0)
    paragraph(c, "LEDGERLINE  /  CREDIT RISK", 40, H - 24, 500, 10, True, "#bce6cd")
    paragraph(c, title, 40, H - 46, 510, 26, True, "#ffffff")
    paragraph(c, subtitle, 40, H - 86, 515, 10, False, "#def0e7")
    return c


def section(c, y, title, body):
    y = paragraph(c, title, 40, y, 515, 13, True, GREEN) - 4
    return paragraph(c, body, 40, y, 515) - 12


def generate():
    (ROOT / "docs").mkdir(exist_ok=True)
    c = page(
        "architecture.pdf",
        "System architecture",
        "Five synthetic CSVs feed one account-level dataset and a single FastAPI service.",
    )
    y = H - 134
    cards = [
        (
            "Raw inputs",
            "Customers and bureau lines join by customer ID. Loans, monthly repayments and collection actions join by account ID.",
        ),
        (
            "Ingestion  /  Python + SQLite",
            "Load typed CSVs, normalize gender, preserve missing values and validate keys. Aggregate each detail table before joining it to loans.",
        ),
        (
            "Portfolio analytics  /  SQL",
            "One row per account powers exposure, observed defaults, vintage trends and five segment insights. Month-12 balance measures exposure.",
        ),
        (
            "Default model  /  scikit-learn",
            "Fit logistic regression and a shallow decision tree on customer-disjoint samples. Store logistic scores, signed feature effects and holdout metrics.",
        ),
        (
            "Dashboard  /  FastAPI + React",
            "Serve portfolio filters, segment comparisons, account score explanations, repayment details and the model comparison from the local database.",
        ),
    ]
    for i, (title, body) in enumerate(cards):
        height = 68
        c.setFillColor(HexColor("#eff5ef"))
        c.roundRect(40, y - height, 515, height, 8, fill=1, stroke=0)
        paragraph(c, title, 54, y - 9, 480, 12, True)
        paragraph(c, body, 54, y - 29, 481, 9.5)
        if i < 4:
            c.setStrokeColor(HexColor(GREEN))
            c.line(297, y - height, 297, y - height - 8)
        y -= height + 9
    c.line(297, y + 9, 297, y - 3)
    c.line(164, y - 3, 429, y - 3)
    for x in (164, 429):
        c.line(x, y - 3, x, y - 12)
    y -= 12
    for x, title, body in [
        (
            40,
            "Ask the Portfolio",
            "A submitted question, permitted metrics and category labels go to Groq. The LLM returns a query plan. FastAPI validates it and SQL returns exact figures with their source. Account rows and API keys stay on the server.",
        ),
        (
            303,
            "Anomaly review",
            "SQL compares month-12 delinquency with the prior 11-month average. React shows flagged accounts and the evidence. The analyst confirms or dismisses each flag; SQLite persists the decision separately from rebuilds.",
        ),
    ]:
        c.setFillColor(HexColor("#f6f7f2"))
        c.roundRect(x, y - 142, 252, 142, 8, stroke=0, fill=1)
        paragraph(c, title, x + 12, y - 12, 228, 12, True, GREEN)
        paragraph(c, body, x + 12, y - 36, 228, 10)
    c.showPage()
    c.save()
    with closing(connect()) as db:
        report = model_report(db)
        observations = insights(db, {})
    c = page(
        "solution_overview.pdf",
        "Solution overview",
        "A risk analyst’s guide to the portfolio, model results and review workflow.",
    )
    y = H - 132
    y = section(
        c,
        y,
        "Analyst workflow",
        "Filter Portfolio by region or loan type to compare exposure, risk bands and observed default rates. In Account explorer, inspect the month-three score, signed drivers and monthly payments. Model performance documents separation and feature importance.",
    )
    y = section(
        c,
        y,
        "Two assisted decisions",
        "Ask the Portfolio sends a question to Groq for a constrained query plan. SQL computes the answer. A wrong grouping can answer the wrong question; a valid request can be declined. Analysts verify the source and scope. Anomaly review flags month-12 delays of at least 30 days and at least 20 days above the prior mean. Posting delays can cause false alarms; gradual deterioration can be missed. Inspect the history and confirm or dismiss.",
    )
    numbers = "   |   ".join(
        f"{m['model']}: AUC {m['auc']:.3f}, KS {m['ks']:.3f}, Gini {m['gini']:.3f}"
        for m in report["metrics"]
    )
    y = section(
        c,
        y,
        "Default modelling",
        f"Train on 75% of customers and hold out {report['test_customers']:,} customers ({report['test_accounts']:,} accounts). Use three months of repayments, dated bureau activity and origination inputs. Logistic regression supplies interpretable scores; a depth-four tree is the challenger. {numbers}.",
    )
    y = paragraph(c, "Three portfolio findings", 40, y, 515, 13, True, GREEN) - 5
    for r in (observations[0], observations[3], observations[4]):
        y = paragraph(c, r["title"] + ". " + r["body"], 40, y, 515, 9.8) - 6
    y = section(
        c,
        y - 4,
        "Assumptions and production needs",
        "Income is assumed available at origination and bureau write-off status at closure. Default dates are absent, so scores are retrospective. Ask bank data teams for dated outcomes, point-in-time bureau extracts and a defined forecast horizon. IT must provide access controls, durable review storage, approved LLM access and key rotation. Monitor input drift monthly and calibration, AUC, KS and segment performance as labels mature.",
    )
    if y < 18:
        raise ValueError("Solution overview exceeds one page")
    c.showPage()
    c.save()
