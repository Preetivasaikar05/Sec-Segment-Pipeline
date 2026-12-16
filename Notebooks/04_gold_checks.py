# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # 04 Gold data-quality checks
# MAGIC Runs 29 checks, stores them in `dq.dq_results`, and fails the job if any check fails.

# COMMAND ----------

# Results table for all data-quality runs
spark.sql("CREATE SCHEMA IF NOT EXISTS dq")
spark.sql("""
CREATE TABLE IF NOT EXISTS dq.dq_results (
    run_id     STRING,
    run_ts     TIMESTAMP,
    layer      STRING,
    check_name STRING,
    actual     DECIMAL(38,4),
    expected   DECIMAL(38,4),
    result     STRING
)
""")

# COMMAND ----------

# Run all 29 Gold checks under one run id and store each result as a row
import uuid
run_id = str(uuid.uuid4())

spark.sql(f"""
INSERT INTO dq.dq_results
SELECT '{run_id}', current_timestamp(), 'gold', check_name,
       CAST(actual AS DECIMAL(38,4)), CAST(expected AS DECIMAL(38,4)),
       IF(actual = expected, 'PASS', 'FAIL')
FROM (
    SELECT 'dim_company: rows' AS check_name, COUNT(*) AS actual, 3 AS expected FROM gold.dim_company
    UNION ALL SELECT 'dim_company: duplicate company_key', COUNT(*) - COUNT(DISTINCT company_key), 0 FROM gold.dim_company
    UNION ALL SELECT 'dim_company: duplicate cik', COUNT(*) - COUNT(DISTINCT cik), 0 FROM gold.dim_company
    UNION ALL SELECT 'dim_company: missing fiscal_year_end_month', COUNT_IF(fiscal_year_end_month IS NULL), 0 FROM gold.dim_company
    UNION ALL SELECT 'dim_filing: rows = Silver filings', COUNT(*), (SELECT COUNT(*) FROM silver.filings) FROM gold.dim_filing    
    UNION ALL SELECT 'dim_filing: duplicate accession_number', COUNT(*) - COUNT(DISTINCT accession_number), 0 FROM gold.dim_filing
    UNION ALL SELECT 'dim_filing: forms other than 10-K / 10-Q', COUNT_IF(form NOT IN ('10-K', '10-Q')), 0 FROM gold.dim_filing
    UNION ALL SELECT 'dim_filing: missing dates', COUNT_IF(filed_date IS NULL OR period_end_date IS NULL), 0 FROM gold.dim_filing
    UNION ALL SELECT 'dim_segment: rows', COUNT(*), 54 FROM gold.dim_segment
    UNION ALL SELECT 'dim_segment: duplicate segment_key', COUNT(*) - COUNT(DISTINCT segment_key), 0 FROM gold.dim_segment
    UNION ALL SELECT 'dim_segment: rows with no company', COUNT_IF(company_key IS NULL), 0 FROM gold.dim_segment
    UNION ALL SELECT 'dim_segment: more than one current row per segment',
           COUNT(*) - COUNT(DISTINCT concat_ws('|', company_key, axis, member_code)), 0
           FROM gold.dim_segment WHERE is_current
    UNION ALL SELECT 'dim_segment: unexpected segment_type',
           COUNT_IF(segment_type NOT IN ('business_unit', 'geographic', 'product_service')), 0 FROM gold.dim_segment
    UNION ALL SELECT 'dim_segment: valid_from not before valid_to', COUNT_IF(valid_from >= valid_to), 0 FROM gold.dim_segment
    UNION ALL SELECT 'dim_date: rows', COUNT(*), 2557 FROM gold.dim_date
    UNION ALL SELECT 'dim_date: duplicate date_key', COUNT(*) - COUNT(DISTINCT date_key), 0 FROM gold.dim_date
    UNION ALL SELECT 'dim_date: missing days in the range', (DATEDIFF(MAX(full_date), MIN(full_date)) + 1) - COUNT(*), 0 FROM gold.dim_date
    UNION ALL SELECT 'segment fact rows = Silver rows with a breakdown',
           (SELECT COUNT(*) FROM gold.fact_segment_revenue),
           (SELECT COUNT(*) FROM silver.facts_revenue_latest WHERE TRY_CAST(dimn AS INT) = 1)
    UNION ALL SELECT 'company fact rows = Silver total rows',
           (SELECT COUNT(*) FROM gold.fact_company_revenue),
           (SELECT COUNT(*) FROM silver.facts_revenue_latest WHERE TRY_CAST(dimn AS INT) = 0)
    UNION ALL SELECT 'segment fact: duplicate rows',
           (SELECT COUNT(*) - COUNT(DISTINCT concat_ws('|', company_key, segment_key, date_key, period_length_quarters))
            FROM gold.fact_segment_revenue), 0
    UNION ALL SELECT 'company fact: duplicate rows',
           (SELECT COUNT(*) - COUNT(DISTINCT concat_ws('|', company_key, date_key, period_length_quarters))
            FROM gold.fact_company_revenue), 0
    UNION ALL SELECT 'segment fact: revenue zero or negative',
           (SELECT COUNT_IF(revenue_usd <= 0) FROM gold.fact_segment_revenue), 0
    UNION ALL SELECT 'company fact: revenue zero or negative',
           (SELECT COUNT_IF(revenue_usd <= 0) FROM gold.fact_company_revenue), 0
    UNION ALL SELECT 'companies in segment fact', (SELECT COUNT(DISTINCT company_key) FROM gold.fact_segment_revenue), 3
    UNION ALL SELECT 'companies in company fact', (SELECT COUNT(DISTINCT company_key) FROM gold.fact_company_revenue), 3
    UNION ALL SELECT 'Amazon 2023 total revenue',
           (SELECT SUM(f.revenue_usd) FROM gold.fact_company_revenue f
            JOIN gold.dim_company c ON c.company_key = f.company_key
            WHERE c.company_name ILIKE 'Amazon%' AND f.period_length_quarters = 4 AND f.date_key = 20231231),
           574785000000
    UNION ALL SELECT 'BusinessSegments / Geographical that do not add up to the company total',
           (SELECT COUNT(*) FROM (
                SELECT f.company_key, f.date_key, f.period_length_quarters, s.axis
                FROM gold.fact_segment_revenue f
                JOIN gold.dim_segment s ON s.segment_key = f.segment_key
                JOIN gold.fact_company_revenue t
                  ON t.company_key = f.company_key AND t.date_key = f.date_key
                 AND t.period_length_quarters = f.period_length_quarters
                WHERE s.axis IN ('BusinessSegments', 'Geographical')
                GROUP BY f.company_key, f.date_key, f.period_length_quarters, s.axis
                HAVING SUM(f.revenue_usd) <> MAX(t.revenue_usd))), 0
    UNION ALL SELECT 'cross-layer: Gold fact rows (segment + company) = Silver rows',
           (SELECT COUNT(*) FROM gold.fact_segment_revenue) + (SELECT COUNT(*) FROM gold.fact_company_revenue),
           (SELECT COUNT(*) FROM silver.facts_revenue_latest)
    UNION ALL SELECT 'cross-layer: Silver facts_revenue_latest rows not below baseline 857',
       LEAST((SELECT COUNT(*) FROM silver.facts_revenue_latest), 857), 857
)
""")

# COMMAND ----------

# Show this run's results, failures first
display(spark.sql(f"""
    SELECT check_name, actual, expected, result
    FROM dq.dq_results WHERE run_id = '{run_id}'
    ORDER BY result DESC, check_name
"""))

# COMMAND ----------

# Fail the job (and say which checks) if any check failed
bad = spark.sql(f"""
    SELECT check_name, actual, expected FROM dq.dq_results
    WHERE run_id = '{run_id}' AND result = 'FAIL'
""").collect()
total = spark.sql(f"SELECT COUNT(*) AS n FROM dq.dq_results WHERE run_id = '{run_id}'").first()["n"]

print(f"{total - len(bad)} of {total} checks passed")
if bad:
    raise Exception("Gold checks failed: " + "; ".join(f"{r.check_name} (actual {r.actual}, expected {r.expected})" for r in bad))
