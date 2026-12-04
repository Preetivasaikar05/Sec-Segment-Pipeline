# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # 03 Gold build
# MAGIC Builds the star schema in `gold` from the Silver tables: 4 dimensions and 2 facts.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Schema for the Gold tables
# MAGIC CREATE SCHEMA IF NOT EXISTS gold

# COMMAND ----------

# MAGIC %sql
# MAGIC -- dim_company: one row per company, with a generated key
# MAGIC CREATE OR REPLACE TABLE gold.dim_company AS
# MAGIC SELECT
# MAGIC     ROW_NUMBER() OVER (ORDER BY company)  AS company_key,
# MAGIC     CAST(cik AS BIGINT)                   AS cik,
# MAGIC     company                               AS company_name,
# MAGIC     CASE
# MAGIC         WHEN company ILIKE 'Apple%'     THEN 9     -- fiscal year ends in September
# MAGIC         WHEN company ILIKE 'Amazon%'    THEN 12    -- December
# MAGIC         WHEN company ILIKE 'Microsoft%' THEN 6     -- June
# MAGIC     END                                   AS fiscal_year_end_month
# MAGIC FROM silver.ref_companies

# COMMAND ----------

# MAGIC %sql
# MAGIC -- dim_filing: one row per 10-K or 10-Q
# MAGIC CREATE OR REPLACE TABLE gold.dim_filing AS
# MAGIC SELECT
# MAGIC     ROW_NUMBER() OVER (ORDER BY adsh)  AS filing_key,
# MAGIC     adsh                               AS accession_number,
# MAGIC     form,
# MAGIC     CAST(filed_date AS DATE)           AS filed_date,
# MAGIC     CAST(balance_date AS DATE)         AS period_end_date,
# MAGIC     fiscal_year,
# MAGIC     fiscal_period
# MAGIC FROM silver.filings

# COMMAND ----------

# MAGIC %sql
# MAGIC -- dim_segment: SCD Type 2 columns (valid_from, valid_to, is_current), included members only
# MAGIC CREATE OR REPLACE TABLE gold.dim_segment AS
# MAGIC SELECT
# MAGIC     ROW_NUMBER() OVER (ORDER BY c.company_key, m.axis, m.member) AS segment_key,
# MAGIC     c.company_key,
# MAGIC     m.axis,
# MAGIC     m.member                  AS member_code,
# MAGIC     m.segment_name,
# MAGIC     m.segment_type,
# MAGIC     m.in_top_level,
# MAGIC     m.in_detail_level,
# MAGIC     DATE '1900-01-01'         AS valid_from,
# MAGIC     DATE '9999-12-31'         AS valid_to,
# MAGIC     TRUE                      AS is_current
# MAGIC FROM silver.ref_segment_map m
# MAGIC JOIN gold.dim_company c ON m.company = c.company_name
# MAGIC WHERE m.`include` = TRUE

# COMMAND ----------

# MAGIC %sql
# MAGIC -- dim_date: one row per day, 2019-01-01 to 2025-12-31
# MAGIC CREATE OR REPLACE TABLE gold.dim_date AS
# MAGIC SELECT
# MAGIC     CAST(date_format(d, 'yyyyMMdd') AS INT) AS date_key,
# MAGIC     d                                       AS full_date,
# MAGIC     YEAR(d)                                 AS calendar_year,
# MAGIC     QUARTER(d)                              AS calendar_quarter,
# MAGIC     MONTH(d)                                AS calendar_month,
# MAGIC     date_format(d, 'MMM')                   AS month_name,
# MAGIC     (d = LAST_DAY(d))                       AS is_month_end
# MAGIC FROM (SELECT explode(sequence(DATE '2019-01-01', DATE '2025-12-31', INTERVAL 1 DAY)) AS d)

# COMMAND ----------

# MAGIC %sql
# MAGIC -- fact_segment_revenue: facts with one breakdown (dimn = 1), joined to the dimensions
# MAGIC CREATE OR REPLACE TABLE gold.fact_segment_revenue AS
# MAGIC WITH f AS (
# MAGIC     SELECT company, adsh, CAST(period_end AS DATE) AS period_end, CAST(qtrs AS INT) AS qtrs,
# MAGIC            CAST(value AS DECIMAL(38,4)) AS revenue_usd,
# MAGIC            TRY_CAST(dimn AS INT) AS dimn, axis, member
# MAGIC     FROM silver.facts_revenue_latest
# MAGIC )
# MAGIC SELECT c.company_key,
# MAGIC        s.segment_key,
# MAGIC        fl.filing_key,
# MAGIC        d.date_key,
# MAGIC        f.qtrs        AS period_length_quarters,
# MAGIC        f.revenue_usd
# MAGIC FROM f
# MAGIC JOIN gold.dim_company c ON f.company = c.company_name
# MAGIC JOIN gold.dim_segment s
# MAGIC      ON s.company_key = c.company_key AND s.axis = f.axis AND s.member_code = f.member
# MAGIC     AND f.period_end BETWEEN s.valid_from AND s.valid_to
# MAGIC JOIN gold.dim_filing fl ON fl.accession_number = f.adsh
# MAGIC JOIN gold.dim_date d    ON d.full_date = f.period_end
# MAGIC WHERE f.dimn = 1

# COMMAND ----------

# MAGIC %sql
# MAGIC -- fact_company_revenue: company-wide totals (dimn = 0)
# MAGIC CREATE OR REPLACE TABLE gold.fact_company_revenue AS
# MAGIC WITH f AS (
# MAGIC     SELECT company, adsh, CAST(period_end AS DATE) AS period_end, CAST(qtrs AS INT) AS qtrs,
# MAGIC            CAST(value AS DECIMAL(38,4)) AS revenue_usd,
# MAGIC            TRY_CAST(dimn AS INT) AS dimn
# MAGIC     FROM silver.facts_revenue_latest
# MAGIC )
# MAGIC SELECT c.company_key,
# MAGIC        fl.filing_key,
# MAGIC        d.date_key,
# MAGIC        f.qtrs        AS period_length_quarters,
# MAGIC        f.revenue_usd
# MAGIC FROM f
# MAGIC JOIN gold.dim_company c ON f.company = c.company_name
# MAGIC JOIN gold.dim_filing fl ON fl.accession_number = f.adsh
# MAGIC JOIN gold.dim_date d    ON d.full_date = f.period_end
# MAGIC WHERE f.dimn = 0

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Row counts of the six Gold tables (expect 3, 24, 54, 2557, 800, 57)
# MAGIC SELECT 'dim_company' AS table_name, COUNT(*) AS row_count FROM gold.dim_company
# MAGIC UNION ALL SELECT 'dim_filing', COUNT(*) FROM gold.dim_filing
# MAGIC UNION ALL SELECT 'dim_segment', COUNT(*) FROM gold.dim_segment
# MAGIC UNION ALL SELECT 'dim_date', COUNT(*) FROM gold.dim_date
# MAGIC UNION ALL SELECT 'fact_segment_revenue', COUNT(*) FROM gold.fact_segment_revenue
# MAGIC UNION ALL SELECT 'fact_company_revenue', COUNT(*) FROM gold.fact_company_revenue