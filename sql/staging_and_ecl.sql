DROP TABLE IF EXISTS loan_staging;
CREATE TABLE loan_staging AS
WITH classified AS (
    SELECT
        loan_id, reporting_date, segment, ead_eur,
        origination_pd_12m, current_pd_12m, lifetime_pd, lgd, days_past_due,
        CASE
            WHEN days_past_due >= :default_dpd_threshold THEN 3
            WHEN days_past_due >= :sicr_dpd_threshold
                 OR (current_pd_12m / origination_pd_12m) >= :sicr_pd_ratio_threshold THEN 2
            ELSE 1
        END AS ifrs9_stage
    FROM raw_loans
)
SELECT
    loan_id, reporting_date, segment, ifrs9_stage, ead_eur,
    origination_pd_12m, current_pd_12m, lifetime_pd, lgd, days_past_due,
    CASE
        WHEN ifrs9_stage = 1 THEN current_pd_12m
        WHEN ifrs9_stage = 2 THEN lifetime_pd
        ELSE 1.0
    END AS effective_pd
FROM classified;

DROP TABLE IF EXISTS scenario_ecl;
CREATE TABLE scenario_ecl AS
SELECT
    l.loan_id, l.segment, l.ifrs9_stage,
    s.scenario_name, s.scenario_weight, l.ead_eur,
    ROUND(
        l.ead_eur
        * MIN(1.0, l.effective_pd * s.pd_multiplier)
        * MIN(1.0, l.lgd * s.lgd_multiplier),
        4
    ) AS scenario_ecl_eur
FROM loan_staging l
CROSS JOIN macro_scenarios s;

DROP TABLE IF EXISTS loan_weighted_ecl;
CREATE TABLE loan_weighted_ecl AS
SELECT
    loan_id, segment, ifrs9_stage,
    MAX(ead_eur) AS ead_eur,
    ROUND(SUM(scenario_weight * scenario_ecl_eur), 4) AS weighted_ecl_eur
FROM scenario_ecl
GROUP BY loan_id, segment, ifrs9_stage;
