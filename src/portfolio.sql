-- One account per row. Reduce each detail table to its parent grain first.
CREATE UNIQUE INDEX customer_key ON customers(customer_id);
CREATE UNIQUE INDEX loan_key ON loan_accounts(account_id);
CREATE UNIQUE INDEX bureau_key ON bureau_credit(bureau_id);
CREATE UNIQUE INDEX month_key ON repayment_history(account_id,payment_month);
CREATE UNIQUE INDEX event_key ON collections_events(collection_event_id);
CREATE INDEX bureau_customer ON bureau_credit(customer_id,date_opened);
CREATE INDEX collection_account ON collections_events(account_id);
UPDATE customers SET gender = CASE gender WHEN 'M' THEN 'Male' WHEN 'F' THEN 'Female' ELSE gender END;
UPDATE customers SET years_employed=NULL WHERE years_employed>age;
UPDATE customers SET years_at_residence=NULL WHERE years_at_residence>age;
CREATE TABLE portfolio AS
WITH repayment AS (
 SELECT account_id, COUNT(*) AS months_seen,
        MAX(CASE WHEN payment_month<=3 THEN days_past_due END) AS early_max_dpd,
        SUM(CASE WHEN payment_month<=3 THEN (payment_status='Missed') END) AS early_missed,
        SUM(CASE WHEN payment_month<=3 THEN emi_paid END) /
        NULLIF(SUM(CASE WHEN payment_month<=3 THEN emi_due END),0) AS early_paid_ratio,
        MAX(CASE WHEN payment_month=12 THEN outstanding_balance END) AS exposure,
        AVG(CASE WHEN payment_month<12 THEN days_past_due END) AS prior_dpd,
        MAX(CASE WHEN payment_month=12 THEN days_past_due END) AS latest_dpd
 FROM repayment_history GROUP BY account_id
), bureau AS (
 SELECT customer_id, COUNT(*) AS bureau_lines, MAX(days_past_due) AS bureau_peak_dpd,
        SUM(days_past_due IS NULL) AS bureau_missing_dpd,
        SUM(account_status='Written-Off') AS bureau_writeoffs
 FROM bureau_credit GROUP BY customer_id
), early_bureau AS (
 SELECT l.account_id, COUNT(b.bureau_id) AS prior_lines,
        SUM(CASE WHEN b.account_status='Written-Off' AND b.date_closed<=date(l.origination_date,'+3 months')
                 THEN 1 ELSE 0 END) AS prior_writeoffs
 FROM loan_accounts l LEFT JOIN bureau_credit b ON b.customer_id=l.customer_id
 AND b.date_opened <= date(l.origination_date,'+3 months') GROUP BY l.account_id
), collections AS (
 SELECT k.account_id, SUM(k.event_date>=l.origination_date) AS collection_actions,
        SUM(CASE WHEN k.event_date>=l.origination_date THEN k.amount_recovered ELSE 0 END) AS recovered,
        SUM(k.event_date<l.origination_date) AS excluded_events
 FROM collections_events k JOIN loan_accounts l USING(account_id) GROUP BY k.account_id
)
SELECT l.*, c.age,c.gender,c.marital_status,c.education_level,c.employment_type,c.occupation_sector,
 c.years_employed,c.annual_income,c.region,c.city_tier,c.num_dependents,c.housing_type,
 c.years_at_residence,CASE WHEN c.customer_since<=l.origination_date THEN c.customer_since END AS customer_since,
 c.customer_since>l.origination_date AS relationship_date_conflict,
 CASE WHEN c.age<30 THEN 'Under 30' WHEN c.age<45 THEN '30–44' WHEN c.age<60 THEN '45–59' ELSE '60+' END AS age_band,
 CASE WHEN c.annual_income<40000 THEN 'Under $40k' WHEN c.annual_income<80000 THEN '$40k–80k'
 WHEN c.annual_income<120000 THEN '$80k–120k' ELSE '$120k+' END AS income_band,
 COALESCE(b.bureau_lines,0) AS bureau_lines,b.bureau_peak_dpd,
 COALESCE(b.bureau_missing_dpd,0) AS bureau_missing_dpd,COALESCE(b.bureau_writeoffs,0) AS bureau_writeoffs,
 e.prior_lines,e.prior_writeoffs, r.months_seen,r.early_max_dpd,r.early_missed,r.early_paid_ratio,r.exposure,r.prior_dpd,r.latest_dpd,
 COALESCE(k.collection_actions,0) AS collection_actions,COALESCE(k.recovered,0) AS recovered,
 COALESCE(k.excluded_events,0) AS excluded_collection_events
FROM loan_accounts l JOIN customers c USING(customer_id)
LEFT JOIN repayment r USING(account_id) LEFT JOIN bureau b USING(customer_id)
JOIN early_bureau e USING(account_id) LEFT JOIN collections k USING(account_id);
CREATE UNIQUE INDEX portfolio_account ON portfolio(account_id);
CREATE INDEX portfolio_region ON portfolio(region,loan_type);
