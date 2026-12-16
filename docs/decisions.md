# Design Decisions and Open Questions

Format: what was decided, why, and what it costs. Newest information at the bottom of each entry. Dates are when the decision was made.

---

## D1. Project scope: segment revenue for a few companies
**Date:** 2026-10 · **Status:** decided

Build a warehouse of **business-segment revenue** (for example AWS versus North America versus International) for a small set of companies: Apple, Amazon and Microsoft. Not total-company comparison across many companies.

- **Why:** segment-level data is rarer and more useful than company totals, and it forces real standardization work (different tags and axes per company).
- **Cost:** harder than the company-totals version because the data lives in dimensional XBRL.
- **Expanding later:** add companies by extending the segment mapping, not the pipeline.

## D2. Data source: Financial Statement and Notes Data Sets
**Date:** 2026-10 · **Status:** decided

Use SEC's bulk **Notes** data sets (ZIPs of `sub`, `num`, `dim`, `tag` tables).

Rejected:
- **SEC `companyfacts` / `companyconcept` JSON APIs:** return company-wide totals only; segment breakdowns are not included.
- **Basic "Financial Statement Data Sets":** no `dim` table, so no segment breakdowns.
- **Raw XBRL instance documents parsed with Arelle:** the "proper" route, but much more work for the same facts. The SEC has already flattened them.

**Cost:** values are "as filed", with duplicates and amendments, so cleaning is on us. That is also the point of the project.

## D3. Platform split
**Date:** 2026-10 · **Status:** planned, not yet verified

Bronze and Silver on **Databricks** (PySpark, Delta Lake). Gold on **Snowflake** (star schema, SCD Type 2). Orchestration with **Airflow**. Dashboard in **Power BI**.

- **Why:** Databricks is built for file handling and Spark transforms; Snowflake serves clean, queryable data. Matches common job postings.
- **Risks to check:** (a) whether the free Databricks tier can download from sec.gov and store the data, (b) Snowflake trial length (start it only when Silver is stable), (c) whether free Databricks allows API access for Airflow.
- **Update 2026-12-04:** (a) held (see D10). (b) bit: the trial ended and Gold moved to Databricks (see D16). (c) is still untested, and orchestration is by Databricks Jobs for now (see D18).

## D4. Bronze is a faithful copy, all strings
**Date:** 2026-10 · **Status:** decided

Bronze tables keep every source column **as text, unchanged**, plus metadata columns: `load_period`, `_source_file`, `_ingested_at`. No type casting, filtering, or deduplication in Bronze.

**Naming lesson (2026-10-11):** the metadata column was first called `period`, which silently overwrote `sub.period` (the balance-sheet date in the source file). Caught by a verification query, fixed by renaming to `load_period` and reloading all 8 quarters. Rule: a metadata column must never share a name with a source column. Metadata columns get a `load_` or `_` prefix.

- **Why:** Bronze must be re-playable. Anything cleaned here cannot be audited later. Duplicates and bad rows are handled in Silver.

## D5. Idempotent loads by period
**Date:** 2026-10 · **Status:** decided

Each period (for example `2024q1`) is loaded by overwriting only that period's partition (`replaceWhere load_period = '...'`), so re-running never duplicates rows. Checked by a test that loads one period twice and compares row counts.

**Verified 2026-10-11:** reloading `2024q1` left `bronze.sub` (48,477 rows), `bronze.num` (16,740,294) and `bronze.dim` (1,186,554) unchanged.

## D6. Time range
**Date:** 2026-10 · **Status:** decided

Start with `2023q1` through `2024q4` (8 quarterly files, about 4 GB compressed). Widen later by changing a list in the config.

- **Why:** a 10-K carries three fiscal years, so this window gives several years of annual segment history without downloading everything.
- **Fiscal-calendar effect:** Amazon's 10-K (February) lands in Q1 files, Apple's (early November) in Q4 files, Microsoft's (late July) in Q3 files.
- **Update 2026-12-15:** the window is no longer fixed. Bronze now finds new SEC periods by itself (see D19), and `2025q1` and `2025q2` were loaded that way, giving 10 periods in total. The original 8-quarter results (857 facts) are the baseline used by the checks (see D20).

## D7. A "segment" is an axis plus a member
**Date:** 2026-10-10 · **Status:** decided (from Phase 0 findings)

The segment dimension stores **axis, member, a clean display name, and a segment type** (business unit, geographic, product or service), per company.

- **Why:** Apple's `BusinessSegments` are geographic regions, while Amazon's are business units. Treating "segment" as one thing would mix incomparable splits.
- **Cost:** a hand-built mapping table per company (see Silver).

## D8. Reconcile per axis and per level
**Date:** 2026-10-10 · **Status:** decided (from Phase 0 findings)

Silver checks that segment values add up to the company-wide total, **one axis at a time**, and only among members at the same level.

- **Why:** `BusinessSegments` and `Geographical` sum exactly to the total (verified for Amazon and Apple). `ProductOrService` mixes a rollup (Product, Service) with finer categories, so summing every member double counts.
- **Rule:** never add members across axes, and never add rollup and detail members together.

## D9. Keep the malformed `dim.tsv` row in Bronze; catch it in Silver
**Date:** 2026-10-10 · **Status:** decided (from Phase 0 gate on Databricks)

In `2024q1`, line 185897 of `dim.tsv` has an extra tab **inside the text** (a loan to Ocular Therapeutix: `...Inc.,<TAB>Pharma-ceuticals, ...`), so it has 4 fields instead of 3. Pandas crashes on it. Spark (with `quote=""`) does not crash and does not drop it (file lines 703,169 = rows parsed 703,169), but it shifts the fields: `segments` is cut after "Inc.," and `segt` receives the second half of the text.

- **Bronze:** load the file as-is. A faithful copy means no repairs here.
- **Silver:** `segt` must be `0` or `1`. Any row that fails goes to a quarantine table instead of being used.
- **Impact:** none on Apple, Amazon or Microsoft (this row is an unrelated investment identifier), but the check protects against similar rows elsewhere.

## D10. Raw files land in a Unity Catalog Volume
**Date:** 2026-10-10 · **Status:** decided

Databricks Free Edition runs on serverless compute, where Spark cannot read local paths outside `/Workspace` (error `LocalFilesystemAccessDeniedException` for `/tmp`). Files are downloaded, unzipped and read from `/Volumes/workspace/default/sec_raw/<period>/`.

- **Verified (2024q1):** download 619 MB in 5 s; Spark read of `sub` 24,364 rows, `dim` 703,169 rows, `num` 9,101,360 rows; Delta write plus `replaceWhere` gives the same row count twice (idempotent).
- **Cost:** none yet. Watch free-tier storage and compute limits when all 8 quarters are loaded.

## D11. Deduplicate facts by keeping the lowest `iprx`
**Date:** 2026-10-14 · **Status:** decided (from Silver investigation)

Amazon's company-wide revenue for each fiscal year appears 4 times in the 2024q1 10-K. The copies differ only in `iprx` (0, 1, 2, 3) and carry the same value. SEC defines `iprx` as a priority rank for facts that would otherwise share a primary key, lower being better.

- **Rule:** per (`adsh`, `tag`, `version`, `period_end`, `qtrs`, `uom`, `dimh`, `coreg`), keep the row with the lowest `iprx`.
- **Safety check:** a query confirms that no key has copies with different values. If it ever does, those rows go to quarantine instead of being silently resolved.
- **Why not `DISTINCT`:** `iprx` differs, so `DISTINCT` on all columns would keep all four copies.
- **Not yet verified:** the same pattern for Apple and Microsoft, and for other quarters.

## D12. One value per fact: the most recently filed report wins
**Date:** 2026-11-16 · **Status:** decided and verified

`silver.facts_revenue` keeps every fact as reported in each filing, so a figure appears in several filings (a 10-K carries three fiscal years). `silver.facts_revenue_latest` keeps one row per (company, `period_end`, `qtrs`, `dimn`, `axis`, `member`): the row from the filing with the latest `filed_date`, because that is where a company restates an old number.

- **Verified:** 857 rows, 857 distinct facts. Amazon's annual revenue appears once per year: 2020 from the FY2022 10-K (filed 2023-02-03), 2021 to 2023 from the FY2023 10-K (filed 2024-02-02). Values for 2021 and 2022 were identical in both filings, so no restatement occurred in this window.
- **Tag tie-break:** a check found no filing that reports the same fact under two tags, so the tag order in the ranking (`RevenueFromContractWithCustomerExcludingAssessedTax`, then `Revenues`) is only a safety net (closes Q3 for this data).
- **Members marked `include = false`** in `ref_segment_map` (the equity-method investee, `MicrosoftCloud`) are dropped here.

## D13. Reconcile per partition, using a hand-built segment map
**Date:** 2026-11-16 · **Status:** decided and verified

`silver.ref_segment_map` (56 members) turns SEC member codes into clean names with a type (`business_unit`, `geographic`, `product_service`, `excluded`) and two flags: `in_top_level` and `in_detail_level`. `silver.reconciliation` sums included members per filing, tag, period, axis and partition, and compares them with the reported total.

- **Result:** every check visible in the summary passed (Amazon, Apple and Microsoft `BusinessSegments`; `Geographical`; Amazon and Apple `ProductOrService` in both partitions; Microsoft `ProductOrService` top partition). No `FAIL` or `NO_TOTAL`.
- **Known limit:** Microsoft's `ProductOrService` product lines are renamed and regrouped between years, so no detail partition is defined for them. They are mapped to clean names but not reconciled. Product-level history for Microsoft is therefore not claimed to be complete.
- **Quarantine:** `silver.quarantine` (non-numeric value, malformed segment text, unmapped member) is empty.

## D14. Gold is a star schema with two fact tables
**Date:** 2026-11 · **Status:** decided and verified

Four dimensions (`dim_company`, `dim_filing`, `dim_segment`, `dim_date`) and two facts: `fact_segment_revenue` (one row per segment, period and filing) and `fact_company_revenue` (the company-wide total). Every key is a generated surrogate key.

- **Why two facts:** a company total and a segment amount are different grains. Putting both in one table would need a fake "total" segment, and a sum over the table would count revenue twice.
- **Verified:** 3 / 24 / 54 / 2,557 / 800 / 57 rows. The segment facts add up to the company total for `BusinessSegments` and `Geographical`.
- **Cost:** Power BI measures must filter on `period_length_quarters = 4` to show full-year figures.

## D15. SCD Type 2 on the segment dimension
**Date:** 2026-11 · **Status:** decided, tested by simulation (closes Q7)

`dim_segment` carries `valid_from`, `valid_to` and `is_current`. Facts join to the segment version that was valid on the fact's period end date.

- **Test:** in a copy of the table, Amazon's International segment was renamed from 2024-01-01. Facts up to 2023-12-31 kept the old name and later facts took the new one.
- **Limit:** no real segment rename occurs in the loaded window, so every segment currently has one version (1900-01-01 to 9999-12-31).

## D16. Gold moved from Snowflake to Databricks
**Date:** 2026-12-04 · **Status:** decided

Gold was first built and verified on a Snowflake trial (29 checks, all PASS). When the 30-day trial ended, continuing would have needed a payment card, which this project rules out. Gold was reimplemented as Delta tables in a `gold` schema, reading straight from Silver.

- **Changes:** `IFF` to `IF`, `TRY_TO_NUMBER` to `TRY_CAST`, `GENERATOR` to `sequence()`, and the CSV hop from Databricks to Snowflake is gone.
- **Kept:** the Snowflake SQL stays in the repo as the first version.
- **Cost:** Snowflake is no longer part of the live pipeline, so it is described as a prototype and not as a platform in use.

## D17. Data quality is stored, and it stops the run
**Date:** 2026-12-04 · **Status:** decided and verified

`dq.dq_results` stores one row per check per run (`run_id`, `run_ts`, `layer`, `check_name`, `actual`, `expected`, `result`). The Gold checks notebook runs 29 checks and raises an error if any fail, which turns the job red.

- **Row funnel (Bronze to Silver):** 64,227,182 numeric facts, then 24,840 for our 3 companies, 1,396 for the 4 revenue tags, 1,396 for USD and `dimn` 0 or 1, 1,202 after duplicate copies, 857 after keeping the newest filing and dropping excluded members.
- **Why a table:** a check that only prints cannot be compared between runs or fail a job.
- **Update 2026-12-15:** Silver now has the same treatment. The `02b_silver_checks` notebook runs 10 checks, writes them to `dq.dq_results` with `layer = 'silver'`, and raises an error on any FAIL. Before this, the Silver checks only displayed their result and could not stop the job. Total stored checks: 39 (10 Silver, 29 Gold), plus the Bronze ingestion log.

## D18. Orchestration with Databricks Jobs
**Date:** 2026-12-04 · **Status:** decided; Airflow not tested

One job, `sec_pipeline`, runs `bronze`, `silver`, `silver_checks`, `gold_build` and `gold_checks` in order. Each task starts only if the one before it succeeded. (Updated 2026-12-15: `silver_checks` was added between Silver and Gold, so Gold is never built from data that failed a Silver check.)

- **Bronze fix:** the notebook was cleaned so a fresh machine can run it. A leftover cell read a file from `/tmp` that does not exist on a new run, and an old loader wrote a column named `period` instead of `load_period` (see D4). The contact email for the SEC `User-Agent` is a job parameter, so it is not in the public repo.
- **Airflow:** not yet tested against the Free Edition. Whether an outside scheduler can trigger Databricks jobs there is unknown, so Airflow is not claimed.

## D19. Bronze finds new SEC periods by itself
**Date:** 2026-12-15 · **Status:** decided and verified for quarterly files

The Bronze `periods` widget defaults to `auto`. In that mode the notebook builds the list of periods the SEC could have published (quarterly files `YYYYqN` up to 2025q2, monthly files `YYYY_MM` from 2025-07), removes the ones already present in all three Bronze tables, and tries the rest. A period that is not published yet returns a 404, is logged as `SKIPPED` in `bronze.ingestion_log`, and is tried again on the next run. A list typed into the widget still forces specific periods to be reloaded.

- **Why:** the earlier version loaded a fixed list, so new SEC releases needed a code edit. The job now picks them up without one.
- **Verified:** a run loaded `2025q1` (23,929 filings) and `2025q2` (28,785 filings) with no change to the code. Already loaded periods were not downloaded again.
- **A period counts as loaded only if it is in `sub`, `num` and `dim`,** so a half-loaded period is retried.
- **Not verified:** the monthly files from 2025-07. They were not loaded in this run, and whether the file names follow the `YYYY_MM` pattern is still open (Q8).

## D20. Checks compare against a baseline, not an exact count
**Date:** 2026-12-15 · **Status:** decided and verified

The first full run after D19 failed at `silver_checks`: `silver.facts_revenue_latest` held 1,008 rows and the check expected exactly 857. The other nine Silver checks passed, and 1,008 rows had 1,008 distinct keys, so the extra 151 rows were not duplicates. They were the facts from the two new periods. Gold was not built, which is what the failure is for.

- **Change:** the Silver check is now `rows >= 857`, the verified result for the original 8 quarters. In Gold, the filing-count check compares `dim_filing` with `silver.filings`, and the cross-layer check keeps a floor of 857 for Silver rows. Gold fact counts were already compared against Silver.
- **Why:** an exact count protects a fixed data set, but a pipeline that ingests new data would then fail on every release. A floor still fails if data disappears, and the comparisons between layers still fail if rows are lost between them.
- **Kept exact:** values that should not change with new data, such as `dim_segment` (54), `dim_date` (2,557) and Amazon's 2023 revenue ($574,785,000,000).
- **Cost:** the floor does not notice if new data fails to arrive. A freshness check is still missing.

## D21. Incremental Silver with `MERGE` (in testing)
**Date:** 2026-12-15 · **Status:** written, not yet verified or in the job

`02_silver_incremental` processes only new periods. `silver.filings` and `silver.facts_revenue` are replaced by period (`INSERT ... REPLACE WHERE`), `silver.facts_revenue_latest` is updated with `MERGE` on its natural key (null-safe on `axis` and `member`), and `reconciliation` and `quarantine` are deleted and reinserted for the new filings only. `02_silver_transform` stays as the full rebuild and creates the reference tables.

- **Why `MERGE` for the latest table:** a new filing can restate an older fact, so a new period can change a row that belongs to an old period.
- **Gate before using it:** run it with `periods = all`, compare every Silver table with a snapshot of the full rebuild (the difference must be 0 in both directions), run it again with `auto` (it must say "No new periods"), and pass all 10 Silver checks. If it fails, the full rebuild stays in the job and incremental stays on the roadmap.
- **Known weakness:** `auto` decides what is new by comparing with `silver.filings`. A period in which none of the three companies filed is never added there, so it would look new on every run. A small log of processed periods would fix this.
- **Gold:** still rebuilt in full. Incremental Gold needs stable surrogate keys, because the current `ROW_NUMBER` keys change when the table is rebuilt.

## D22. Dashboard design
**Date:** 2026-12 · **Status:** decided

- **Cards follow one fiscal year; the trend visuals show all years.** The Year slicer is single select, and the chart, table and share strip ignore it. A multi-year selection made the cards add years together (a three-year sum shown as one year's revenue, and a meaningless +60.1% growth).
- **Year-over-year compares year numbers, not dates.** The prior-year measure looks up `CALENDAR_YEAR - 1` instead of shifting dates, because a 52-week fiscal year such as Apple's does not end on the same calendar date each year.
- **"Source filings" counts filings that supplied the numbers in view,** not every filing loaded. It is calculated through the fact table, because `dim_filing` has no company column.
- **Slicers show only years that have data** for the selected company.
- **Different companies disclose different breakdowns.** Microsoft reports geography only as United States and Other countries, Amazon as five lines, and Apple as regions. Cross-company comparisons use totals and growth only.
- **Data source:** the report was first built on a Snowflake import. Before screenshots are published it must be reloaded from the Gold tables in Databricks, so that the dashboard and the pipeline show the same numbers.

---

## Open questions

| # | Question | Where it matters | Status |
|---|---|---|---|
| Q1 | **Why are company totals duplicated?** | Silver dedupe rule | RESOLVED, see D11 |
| Q2 | **How should the malformed `dim.tsv` row be handled in Bronze?** | Bronze loader | RESOLVED, see D9 |
| Q3 | **Which tag wins** when a company reports revenue under more than one tag for the same period? | Silver totals | RESOLVED for this data: no filing reports a fact under two tags (see D12) |
| Q4 | **Microsoft's segment members.** | Segment mapping | RESOLVED: Intelligent Cloud, More Personal Computing, Productivity and Business Processes |
| Q5 | **Apple's full-year numbers.** Its 10-K is in the Q4 files. | Segment history | RESOLVED: every company has 3 or more annual totals in Silver |
| Q6 | **Can the Databricks tier in use download from sec.gov and hold the data?** | Phase 1 platform | RESOLVED, see D10 |
| Q7 | **How to handle a segment definition that changes between years** (companies do restructure segments). | SCD Type 2 on the segment dimension | RESOLVED, see D15 |
| Q8 | **Are the monthly SEC files (from 2025-07) published as `YYYY_MM_notes.zip`, and do they load?** | Bronze auto-detect (D19) | OPEN: they did not load in the 2026-12-15 run; check `bronze.ingestion_log` for their status |
| Q9 | **How should Silver remember which periods it has processed,** so that a period with no filings from our companies is not treated as new every run? | Incremental Silver (D21) | OPEN: a small log table is the likely answer |
| Q10 | **Does the free Power BI setup allow a scheduled refresh from Databricks?** | Dashboard freshness (D22) | OPEN: for now the Gold tables are exported and reloaded by hand |
