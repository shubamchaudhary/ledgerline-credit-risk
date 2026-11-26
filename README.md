---
title: Ledgerline Credit Risk Monitor
emoji: 📊
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
---

# Ledgerline · Credit Risk Portfolio Analytics

A local React dashboard and FastAPI service for a synthetic lending portfolio. Python 3.11.3, SQLite and scikit-learn. All five supplied CSVs remain byte-for-byte intact in `data/raw/`. The compiled React client ships with the app so a reviewer can start it in three commands.

## Run locally

From the repository root in a Python 3.11 environment:

```sh
python -m pip install -r requirements.txt
python -m src.build
python -m uvicorn app.app:app --host 127.0.0.1 --port 7860
```

Open http://127.0.0.1:7860. The build regenerates the analysis database, risk scores and both one-page PDFs. Existing review decisions are stored separately in `.local/reviews.sqlite`. An explicit `REVIEW_DB` path can point to a persistent volume. Rebuilding while the app is idle is recommended on Windows. For changes to the React source, use Node and the locked dependencies with `npm ci`, then `npm run build`.

## Groq setup

Set the server environment variable `GROQ_API_KEY`, or save it in a local, git-ignored `.streamlit/secrets.toml` as `GROQ_API_KEY = "your-key"`. This file is just a local secrets-file convention. The FastAPI server reads it on demand. Refresh the browser after saving. The default model is `openai/gpt-oss-20b`; override with `GROQ_MODEL` if your Groq account uses another model with JSON support. `.env.example` lists the key name. Environment variables must be exported by the shell or provided by the hosting platform.

Without a key, every portfolio, model, account and anomaly view works. The Q&A view displays the setup status. With a key, the server sends the submitted question and the public synthetic category vocabulary to Groq. The model proposes a metric, grouping, operation and optional filters. The server validates these against fixed choices and executes a parameterized SQL aggregate. Only locally computed figures reach the answer. Unsupported plans are declined. The assistant supports totals, rankings and breakdowns of accounts, customers, default counts/rates and month-12 exposure. Review the displayed interpretation and source. Analysts should compare answers with the dashboard, especially when their question has multiple qualifiers.

## Where to find each requirement

| Brief item | Implementation |
|---|---|
| Raw data, column descriptions | `data/raw/`, supplied `data/DATA_DICTIONARY.md` |
| Reproducible ingestion, joins, quality | `src/build.py`, `src/portfolio.sql`, decisions below |
| Clean account dataset | `.local/portfolio.sqlite`, table `portfolio`; view `accounts` adds model scores and drivers |
| Five profile dimensions, five findings, cross-dimensional cut | Portfolio overview, `src/analytics.py` |
| Logistic and tree models, AUC/KS/Gini, feature importance, monitoring | Model performance, `src/build.py` |
| Account score, key drivers and payment history | Account explorer, `app/app.py`, `app/ui/main.jsx` |
| Grounded assistant, source, trigger and human check | Ask the portfolio, `src/assistant.py` |
| Explainable anomaly flags, false alarms/misses, persisted decisions | Anomaly review, `flags` SQL view, `/api/flags` endpoints |
| Entry point, browser assets | `app/app.py`, `app/ui/main.jsx`, `app/static/` |
| Architecture and solution summary | `docs/architecture.pdf`, `docs/solution_overview.pdf`; reproducible via `src/documents.py` |
| Regression checks | `python -m unittest discover -s tests -v` after building |

## Grain and data-quality decisions

- Load all records. Unique keys validate customers, loans, bureau lines, events and the composite account/payment-month grain. Check for orphaned foreign keys before joining. Duplicate keys, incomplete account coverage or invalid required model inputs stop the build, keeping the previous completed snapshot.
- Start from loans and join customers many-to-one. Aggregate repayments and collection events by account. Aggregate bureau histories by customer for current profiles. Compute dated bureau model features per account using that loan’s origination date. Only then join summaries. This preserves 14,685 rows for 14,685 loans.
- Normalize 358 `M` and 242 `F` codes to the full labels. Preserve unknown customer tenure, dependents and residence duration (500 blanks in each column) and 294 missing interest rates as SQL NULL. None is a model input. Keep 689 missing bureau delinquency values unknown. A maximum ignores unknown values and remains NULL if all values are unknown. Store the count of missing values separately.
- An open bureau line legitimately lacks a closure date. Missing external histories and collection actions contribute zero **counts**. An absent collections history contributes zero recovered dollars. No borrower is dropped for lacking either history. Keep supplied synthetic dates, including future closures, for descriptive analysis. Use only date-eligible bureau events for scoring.
- Set 54 employment durations and 5 residence durations greater than the person's age to unknown. For 7,293 loans that predate the stated customer relationship, preserve the loan origination date, mark the relationship date unknown at account grain and set `relationship_date_conflict`. Exclude 3,875 collections events dated before loan origination from reported action and recovery totals. Keep their per-account count in `excluded_collection_events` and all source rows for audit. Include chronologically valid collections across the supplied history; this lifetime total can extend beyond payment month 12.
- All loans in this pack have one observation for each month 1–12. Exposure is each loan’s remaining month-12 balance. Because origination dates differ, this is a common loan-age snapshot, not exposure on one calendar date. Default rate uses accounts as the denominator. Customer counts are distinct. Income bands use USD boundaries 40k, 80k and 120k; age boundaries are 30, 45 and 60. Each boundary starts the next band. Insights describe observed associations. The product × employment ranking requires 50 accounts to limit tiny-cell effects.

## Model and interpretation

The target is `loan_accounts.target_default`. The month-three observation cutoff admits months 1–3 repayment behavior and bureau lines opened by that cutoff. Count written-off lines only when closed by the cutoff, assuming their terminal status was known at closure. Use annual income and original loan-to-income under the assumption that the supplied income was available at origination. Later payments, full bureau status/DPD snapshots, collections, recovered amounts and the default label are excluded from model inputs. Gender, age and region are available for descriptive analysis only.

Hold out 25% of customers with a fixed seed of 42, so their loans cannot occur in both sets. Fit a scaler on training data only. Compare logistic regression with a depth-four decision tree (minimum 100 training accounts per leaf). The dashboard serves the evaluated logistic model’s estimates for all accounts; reported evaluation uses the 3,681 held-out accounts only. Logistic coefficients multiplied by each account’s standardized feature values give additive log-odds contributions relative to the training mean. The signed effects explain the displayed score. Elevated starts at 30%, watch at 10%. These illustrative thresholds need validation before operational use.

| Customer-disjoint holdout | AUC | KS | Gini |
|---|---:|---:|---:|
| Logistic regression | 0.640 | 0.218 | 0.280 |
| Decision tree | 0.614 | 0.180 | 0.228 |

AUC measures ranking across defaulted and performing accounts. KS is the maximum gap between true- and false-positive rates. Gini equals twice AUC minus one. These results show modest separation. The pack omits default event dates and an explicit outcome horizon; some defaults may precede the cutoff. Historical bureau snapshots and income timestamps are also missing. A prospective deployment needs timestamped outcomes and features, an explicit horizon and an out-of-time holdout. Monthly monitoring should compare feature missingness, score distributions and mix by segment/vintage, then compare observed and predicted rates, calibration, AUC, KS and Gini after outcomes mature. Investigate drift and threshold changes with the risk team.

## Review workflow

The anomaly rule compares month 12 with each account’s own prior eleven months. Flag at least 30 days late and an increase of at least 20 days. Display both inputs and the increase. Confirm or dismiss saves an idempotent account-level decision. An updated decision replaces the previous status. A production bank would need authenticated reviewers, an audit log, concurrency/version policy, persistent storage and governed access to a vetted model endpoint.

## Host the reviewer dashboard on Vercel

Import this repository into Vercel with the project root set to the repository root and the **FastAPI** preset. Use Hobby for a personal, non-commercial demo. Set `GROQ_API_KEY` in the Production environment. The server reads a prepared 35 MB SQLite snapshot containing portfolio data, predictions and explanations. The Python 3.12 production environment uses the serving dependencies in `pyproject.toml`; the local data build and tests use the pins in `requirements.txt`.

Connect a free Upstash Redis database for review decisions. Use the database's HTTPS REST endpoint and read/write token as Production environment variables `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN`. The default Vercel Marketplace names `KV_REST_API_URL` and `KV_REST_API_TOKEN` also work. Deploy again after changing environment variables. Confirm or dismiss writes one Redis hash field per account and survives function restarts. [Vercel FastAPI hosting](https://vercel.com/docs/frameworks/backend/fastapi) · [Upstash Redis on Vercel](https://vercel.com/marketplace/upstash)

Open the production URL in a signed-out browser. Run `python tests/check_live.py https://YOUR-PROJECT.vercel.app`. Then confirm a flag, refresh the dashboard, and check the Confirmed queue. Keep the deployment, its Groq key and Redis available for 14 days after submission.

The committed `data/serving/portfolio.db` is a read-only copy of the generated analytical database. When raw data or the model changes, run `python -m src.build`, then copy `.local/portfolio.sqlite` to `data/serving/portfolio.db` before committing. Local review decisions are kept in a different file.

## Alternative Docker deployment on Render

Open the deployment link, sign in to Render, enter the value of `GROQ_API_KEY` when prompted, and deploy. The repository's `render.yaml` selects a Free Docker web service on port 7860. The Dockerfile builds the portfolio from the five CSVs and runs the regression checks. When the service is Live, copy its public `onrender.com` URL. [Deploy Ledgerline to Render](https://render.com/deploy?repo=https://github.com/shubamchaudhary/ledgerline-credit-risk)

Open the app URL in a signed-out browser. Ask which loan type has the highest default rate. With all filters cleared the expected result is **Mortgage, 353 of 1,432 accounts (24.65%)**. Ask a future-rate question to check a decline. Open a flagged account, inspect its payment record, record a decision, and verify its review status after refreshing. If the host uses ephemeral disk, review decisions survive page refreshes but reset when the container is replaced. For durable history, set `REVIEW_DB` to a writable database path on a persistent mount.

To check the hosted Groq integration, run `python tests/check_live.py https://YOUR-SERVICE.onrender.com` using the actual public URL. The check compares the answer to the portfolio API, verifies its source and asks an unsupported forecast question.

Keep the app and Groq key available for the 14-day review period. The free service sleeps after 15 minutes of inactivity and can take about a minute to wake on a visit. Sleep resets local review decisions. The portfolio and model are built into the image and load on every start. [Render Free limits](https://render.com/docs/free)
