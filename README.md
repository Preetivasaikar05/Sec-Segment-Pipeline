# SEC Segment Revenue & Financial Statement Analytics Pipeline

An end-to-end data pipeline that turns the SEC's raw XBRL filing data into a clean, tested **segment-revenue warehouse** for **Apple, Amazon and Microsoft**, with a Power BI dashboard on top.

It answers questions such as: *How much of Amazon's revenue is AWS? Which regions are growing? How dependent is each company on the US?* Every number in the dashboard can be traced back to the SEC filing it came from.

**Stack:** Databricks Free Edition · PySpark · SQL · Delta Lake · Databricks Jobs · Power BI · Git/GitHub  
**Cost:** $0 (no paid tier or card is needed anywhere)

![Architecture](docs/images/architecture.png)

---

## Why this project is not a tutorial pipeline

Most portfolio pipelines load a clean API into a table. This one starts from messy, as-filed data and has to make decisions about it:

| Problem in the source data | What the pipeline does |
|---|---|
| **64.2 million** numeric facts, of which only a few hundred matter | A documented row funnel from 64,227,182 to 857 facts, with the reason for every drop |
| The same revenue figure appears up to **4 times** in one filing (differing only in a priority rank) | Keeps the lowest `iprx` per key, after a check proves the copies never disagree (D11) |
| A figure appears in several filings, and companies restate old numbers | The most recently filed report wins, per fact (D12) |
| "Segment" means different things: Apple's segments are regions, Amazon's are business units | A hand-built segment map with a type for each member (business unit, geographic, product or service) (D7, D13) |
| Segments from different axes, or rollups plus details, double count when added | Reconciliation per axis and per level against the reported company total (D8, D13) |
| A malformed row in the source file shifts its columns | Kept as-is in Bronze, isolated in a quarantine table in Silver (D9) |
| A company renames or regroups a segment | SCD Type 2 on the segment dimension, tested with a simulated rename (D15) |

---

## Architecture

| Layer | What it holds | Key design choices |
|---|---|---|
| **Source** | SEC *Financial Statement and Notes Data Sets* (`sub`, `num`, `dim`), 8 quarterly files, 2023q1 to 2024q4 | The notes data sets carry the segment dimensions that the simpler SEC data sets and the `companyfacts` API leave out (D2) |
| **Bronze** | Faithful copy of the raw tables, every column as text, plus `load_period`, `_source_file`, `_ingested_at` | Overwrites one period at a time with `replaceWhere`, so a re-run never duplicates rows (D4, D5) |
| **Silver** | Typed, deduplicated, conformed facts and a reconciliation table | Segment map with 56 members, newest filing wins, quarantine for bad rows (D11 to D13) |
| **Gold** | Star schema in Delta: 4 dimensions, 2 fact tables | Two facts because a company total and a segment amount are different grains (D14); SCD Type 2 on `dim_segment` (D15) |
| **Serve** | Power BI report | Slicers for company, segment split and fiscal year; cards, chart, table and share strip |
| **Orchestration** | One Databricks Job: `bronze → silver → silver_checks → gold_build → gold_checks` | A task starts only if the previous one succeeded; any failed check turns the job red (D17, D18) |

### Data model (Gold)

```mermaid
erDiagram
    dim_company ||--o{ fact_segment_revenue : company_key
    dim_segment ||--o{ fact_segment_revenue : segment_key
    dim_filing  ||--o{ fact_segment_revenue : filing_key
    dim_date    ||--o{ fact_segment_revenue : date_key
    dim_company ||--o{ fact_company_revenue : company_key
    dim_filing  ||--o{ fact_company_revenue : filing_key
    dim_date    ||--o{ fact_company_revenue : date_key
    dim_company ||--o{ dim_segment : company_key

    dim_company {
        int company_key PK
        bigint cik
        string company_name
        int fiscal_year_end_month
    }
    dim_filing {
        int filing_key PK
        string accession_number
        string form
        date filed_date
        date period_end_date
    }
    dim_segment {
        int segment_key PK
        int company_key FK
        string axis
        string member_code
        string segment_name
        string segment_type
        date valid_from
        date valid_to
        boolean is_current
    }
    dim_date {
        int date_key PK
        date full_date
        int calendar_year
        int calendar_quarter
    }
    fact_segment_revenue {
        int company_key FK
        int segment_key FK
        int filing_key FK
        int date_key FK
        int period_length_quarters
        decimal revenue_usd
    }
    fact_company_revenue {
        int company_key FK
        int filing_key FK
        int date_key FK
        int period_length_quarters
        decimal revenue_usd
    }
```

Row counts: `dim_company` 3 · `dim_filing` 24 · `dim_segment` 54 · `dim_date` 2,557 · `fact_segment_revenue` 800 · `fact_company_revenue` 57. The two fact tables add up to the 857 facts in Silver.

Full-year figures need `period_length_quarters = 4`, because the facts also hold quarterly values.

---

## Row funnel (Bronze to Silver)

| Step | Rows | What was removed |
|---|---|---|
| All numeric facts in 8 quarters | 64,227,182 | |
| Apple, Amazon, Microsoft only | 24,840 | Every other company |
| Four revenue tags | 1,396 | All non-revenue facts |
| USD, company total or one segment axis | 1,396 | Nothing in this window |
| After removing duplicate copies | 1,202 | Same fact repeated with different `iprx` |
| Newest filing wins, excluded members dropped | **857** | Older versions of a fact; members that are not Amazon's own revenue |

---

## Data quality

Checks run at every layer and their results are **stored**, not just printed, in `dq.dq_results` (`run_id`, `run_ts`, `layer`, `check_name`, `actual`, `expected`, `result`). If any check fails, the notebook raises an error: the job turns red and nothing downstream runs.

| Layer | Checks | Examples |
|---|---|---|
| **Bronze** | Ingestion log, reload test | Status, rows and seconds per period and table; loading a quarter twice leaves row counts unchanged |
| **Silver** | 10 checks | No null values, `qtrs` between 1 and 4, positive revenue, no orphan facts, no duplicate filings, all 3 companies present, 3 or more annual totals each, empty quarantine |
| **Gold** | 29 checks | Unique keys, no orphan foreign keys, valid dates, one current row per segment, facts equal Silver, **Amazon 2023 revenue is exactly $574,785,000,000**, business segments add up to the company total |

Quality dimensions covered: completeness, uniqueness, validity, consistency and referential integrity.

---

## What the dashboard shows

The report has slicers for company, segment split (`BusinessSegments`, `Geographical`, `ProductOrService`) and fiscal year. Cards follow the selected year; the chart, table and share strip show the full history.

![Dashboard](docs/images/dashboard.png)

Findings you can read off it (Amazon, geographic split):

- Revenue grew from **$469.8B (2021)** to **$514.0B (2022)** to **$574.8B (2023)**. Growth was 21.7% in 2021, slowed to 9.4% in 2022, then recovered to 11.8% in 2023.
- The US is **about two thirds of revenue every year** (67% to 69%).
- Germany and the UK **shrank in 2022** (Germany $37.3B to $33.6B, UK $31.9B to $30.1B) while the total grew.
- Microsoft reports only *United States* and *Other countries* geographically (50.4% US in FY2023), so a US-versus-international comparison across all three companies is not possible. This is how the companies disclose, not a gap in the pipeline.

---

## Design decisions

The reasoning behind the pipeline is written down in [`docs/decisions.md`](docs/decisions.md): 18 decisions (D1 to D18) and the open questions, each with what was decided, why, and what it costs. A few worth reading first:

| | Decision | Why it matters |
|---|---|---|
| D2 | Use the Notes data sets, not the JSON APIs | Only they contain segment dimensions |
| D5 | Idempotent loads by period | Safe to re-run any time |
| D12 | Newest filing wins | Companies restate old numbers |
| D13 | Reconcile per partition | Adding every member double counts |
| D16 | Gold moved from Snowflake to Databricks | The Snowflake trial ended and a paid plan was ruled out; the first Snowflake version is kept in `gold_snowflake/` |
| D17 | Stored checks that stop the job | A check that only prints cannot protect a pipeline |

---

## Repository layout

```
Notebooks/
  01_bronze_ingestion       download, unzip, load Bronze, log each period
  02_silver_transform       Silver tables, reference maps, reconciliation, quarantine
  02b_silver_checks         Silver checks, fail the job on any FAIL
  03_gold_build             star schema (dims, facts, SCD Type 2)
  04_gold_checks            29 Gold checks written to dq.dq_results
docs/
  decisions.md              design decisions D1 to D18 and open questions
  data_dictionary.md        tables and columns
  images/                   architecture and dashboard screenshots
gold_snowflake/             first version of Gold on Snowflake (prototype, not in use)
```

---

## How to run it

1. Create a free **Databricks Free Edition** account.
2. Add this repository as a **Git folder** in the workspace.
3. Create a **Job** with five Notebook tasks in this order, each depending on the previous one: `01_bronze_ingestion`, `02_silver_transform`, `02b_silver_checks`, `03_gold_build`, `04_gold_checks`.
4. On the Bronze task set the parameter `sec_contact` to your own contact address. The SEC requires a `User-Agent` that identifies the requester, and it is a parameter so it never ends up in the public repository.
5. Run the job. Expect all tasks green, 857 rows in `silver.facts_revenue_latest`, and every check `PASS` in `dq.dq_results`:

```sql
SELECT layer, result, COUNT(*) AS checks
FROM dq.dq_results
GROUP BY layer, result;
```

The first run downloads about 4 GB from sec.gov, so allow time. Later runs reuse the files already in the Volume.

---

## Limitations

Stated plainly so nobody has to find them:

- **Three companies, 2023q1 to 2024q4.** Adding companies means extending the segment map, not the pipeline (D1).
- **Annual revenue only.** Quarterly segment values exist in the data but the dashboard shows full-year figures.
- **Microsoft's product lines are mapped but not reconciled.** Microsoft renames and regroups them between years, so no detail partition is defined (D13).
- **No real segment rename in the loaded window.** SCD Type 2 is proven by a simulated rename, so every segment currently has one version (D15).
- **Silver and Gold are rebuilt in full on each run.** Only Bronze loads incrementally by period.
- **Free Edition limits.** Serverless compute only, a compute quota, and non-commercial use. Inactive accounts may be deleted, so log in periodically.
- **Power BI refresh is manual.** Scheduled refresh and row-level security need a paid licence and are not claimed.
- **Airflow is not used.** Orchestration is Databricks Jobs. Whether an outside scheduler can trigger jobs on the free tier was not tested.
- **Snowflake was a prototype.** Gold was first built and verified there (29 checks, all passing) before the trial ended and it moved to Databricks (D16).

---

## Roadmap

- Incremental `MERGE` in Silver and Gold, so only newly published SEC periods are processed
- Automatic detection of new SEC files (the SEC moved to monthly files from July 2025)
- Segment operating income, to answer *which segment is most profitable*
- A company-comparison page and a data-quality page in the dashboard
- Unit tests and a GitHub Actions workflow on every pull request
- More companies

---

## About the data

Source: SEC *Financial Statement and Notes Data Sets*, public domain US government data. Figures are **as filed** and are not investment advice. Databricks Free Edition is for non-commercial use, which this portfolio project is.

**Author:** PREETI VASAIKAR · https://www.linkedin.com/in/preeti-vasaikar/ · [GitHub](https://github.com/Preetivasaikar05/Sec-Segment-Pipeline)
