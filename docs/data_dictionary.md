# Data dictionary

Two parts. Part A describes the **source**: SEC *Financial Statement and Notes Data Sets*, checked against SEC's documentation (`https://www.sec.gov/files/aqfsn_1.pdf`). Part B describes the **tables this project builds** in Bronze, Silver and Gold.

Observations were first made on the **2024q1** release and then checked as the pipeline loaded 10 periods (2023q1 to 2025q2). Row counts quoted for the pipeline refer to the original 8 quarters (2023q1 to 2024q4) unless stated; the two 2025 periods add rows (see `decisions.md`, D19 and D20).

---

# Part A. Source data

## 1. Source

| Item | Value |
|---|---|
| Dataset | Financial Statement and Notes Data Sets (SEC) |
| Landing page | https://www.sec.gov/data-research/sec-markets-data/financial-statement-notes-data-sets |
| Contents | Numeric and text facts from XBRL filings, flattened into tab-separated tables, "as filed" (not corrected) |
| Coverage | 2009 through the latest month published |
| Quarterly files | `{year}q{quarter}_notes.zip`, e.g. `2024q1_notes.zip` (about 400-630 MB each) |
| Monthly files | `{year}_{mm}_notes.zip`, e.g. `2025_08_notes.zip` (published since Nov 2020; consolidated into quarterly files after about a year) |
| Base URL | `https://www.sec.gov/files/dera/data/financial-statement-notes-data-sets/` |
| Access rules | Send a `User-Agent` header with contact details; stay well under 10 requests per second |
| File format (observed) | Tab-delimited `.tsv`, UTF-8, header row in lowercase |

## 2. Tables used by this project

The ZIP contains eight tables. This project loads three.

| Table | One row is... | Observed size (2024q1) |
|---|---|---|
| `sub` | one EDGAR filing (10-K, 10-Q, ...) | 24,364 rows, 40 columns |
| `num` | one numeric fact in a filing | 9,101,360 rows; 3,205 rows for our 3 filings |
| `dim` | one distinct breakdown (axis and member) | 703,169 rows, 3 columns |

Not loaded: `tag` (a tag's definition), `txt` (text facts), `pre` (statement placement, may be useful later), `ren`, `cal`.

### Joins

```
num.adsh                 = sub.adsh                (which filing and company)
num.dimh                 = dim.dimhash             (which breakdown)
```

### `sub` (key columns)

`adsh` (filing ID, primary key), `cik` (company ID), `name`, `sic`, `form`
(10-K, 10-Q...), `period` (balance sheet date, yyyymmdd), `fy`, `fp` (FY, Q1,
Q2, Q3...), `filed` (yyyymmdd), `accepted`, `prevrpt` (1 = later amended).

Full column list (observed): adsh, cik, name, sic, countryba, stprba, cityba,
zipba, bas1, bas2, baph, countryma, stprma, cityma, zipma, mas1, mas2,
countryinc, stprinc, ein, former, changed, afs, wksi, fye, form, period, fy, fp,
filed, accepted, prevrpt, detail, instance, nciks, aciks, pubfloatusd,
floatdate, floataxis, floatmems.

### `num` (all 16 columns, observed)

| Column | Meaning |
|---|---|
| `adsh` | Filing ID |
| `tag` | What the number is, as tagged by the filer (e.g. `RevenueFromContractWithCustomerExcludingAssessedTax`) |
| `version` | Taxonomy the tag comes from; for company-defined (custom) tags it equals the filing's `adsh` |
| `ddate` | Period end date, `yyyymmdd`, rounded to month end |
| `qtrs` | Length of the period in quarters. `0` = a single point in time, `1` = a quarter, `2` = six months, `4` = a year |
| `uom` | Unit of measure (e.g. `USD`) |
| `dimh` | Link to `dim`. `0x00000000` means no breakdown (see section 4) |
| `iprx` | Tie-breaker for facts that are otherwise identical; lower is preferred |
| `value` | The number, **not scaled** (plain dollars), four decimals, e.g. `62202000000.0000` |
| `footnote`, `footlen` | Footnote text and its original length |
| `dimn` | Number of breakdown dimensions on the fact (0 or 1 are the cases we use) |
| `coreg` | Co-registrant; empty means the consolidated company |
| `durp`, `datp`, `dcml` | Precision indicators used to rank duplicate facts |

### `dim` (observed)

| Column | Meaning |
|---|---|
| `dimhash` (`dimh` in `num`) | Key. A hash of the `segments` text |
| `segments` | Breakdown as text in the form `Axis=Member;`, e.g. `BusinessSegments=AmazonWebServicesSegment;`. The words "Statement", "Axis", "Member" and "Domain" are stripped from the names |
| `segt` | Flag: whether `segments` was truncated |

Several dimensions on one fact are concatenated: `Axis1=Member1;Axis2=Member2;`. The pipeline keeps only facts with `dimn` 0 or 1.

## 3. How to read a segment fact

1. Take a `num` row with `dimn = 1`.
2. Look up `dimh` in `dim` to get `segments`.
3. Split `segments` at `=`. The left part is the **axis** (the kind of breakdown),
   the right part without the `;` is the **member** (the specific value).

Example: `BusinessSegments=AmazonWebServicesSegment;` is axis `BusinessSegments`,
member `AmazonWebServicesSegment`.

## 4. The "no breakdown" code

- Company-wide totals have `dimn = 0` and `dimh = 0x00000000`.
- SEC's documentation describes this as `0`. The data actually contains the
  string `0x00000000`. Filter on `dimn = '0'` rather than relying on the code.
- In 2024q1, 1,605 of the 3,205 `num` rows for our three filings were totals.

## 5. Breakdown axes per company (observed, 2024q1)

Number of distinct members under each axis, single-dimension facts only. Only
the axes relevant to revenue are listed; each company has many more
(debt, equity, fair value, taxes...).

| Company | `BusinessSegments` | `ProductOrService` | `Geographical` |
|---|---|---|---|
| Amazon (10-K, FY2023) | 3 | 10 | 5 |
| Apple (10-Q, fiscal Q1 2024) | 5 | 6 | not seen |
| Microsoft (10-Q, fiscal Q2 2024) | 3 | 12 | 2 |

**"Segment" means different things per company.**

- **Amazon `BusinessSegments`**: `AmazonWebServicesSegment`, `InternationalSegment`,
  `NorthAmericaSegment`.
- **Apple `BusinessSegments` are geographic regions**: `AmericasSegment`,
  `EuropeSegment`, `GreaterChinaSegment`, `JapanSegment`,
  `RestOfAsiaPacificSegment`. Apple's Products-versus-Services split sits under
  `ProductOrService`, not `BusinessSegments`.
- **Microsoft `BusinessSegments`**: Productivity and Business Processes,
  Intelligent Cloud, More Personal Computing.
- **Microsoft `Geographical`** has only two members: United States and Other
  countries. This is how Microsoft discloses, not missing data.
- **Amazon `ProductOrService`** members seen: `Advertising`, `AmazonWebServices`,
  `OnlineStores`, `OtherServices`, `PhysicalStores`, `Product`, `Service`,
  `SubscriptionServices`, `ThirdPartySellerServices`.
- **Amazon `Geographical`**: `US`, `DE`, `GB`, `JP`, `NonUs` (here `NonUs` is the
  remaining "rest of world" bucket, not a total of the other countries).

Consequence for the model: the segment dimension needs an `axis` (and a
`segment_type`), not just a name (decision D7).

## 6. Reconciliation results (observed)

Segment sums versus company-wide revenue, in USD millions.

| Company, period | Split | Sum of members | Reported total | Match |
|---|---|---|---|---|
| Amazon FY2021 | BusinessSegments (3) | 469,822 | 469,822 | yes |
| Amazon FY2022 | BusinessSegments (3) | 513,983 | 513,983 | yes |
| Amazon FY2023 | BusinessSegments (3) | 574,785 | 574,785 | yes |
| Amazon FY2022, FY2023 | Geographical (5) | 513,983 / 574,785 | same | yes |
| Amazon FY2021-FY2023 | `Product` + `Service` | equals total | | yes |
| Amazon FY2021, FY2023 | 7 finer `ProductOrService` members | equals total | | yes |
| Apple, quarter ended 2022-12-31 | BusinessSegments (5 regions) | 117,154 | 117,154 | yes |

The Silver table `silver.reconciliation` repeats this check for every filing, period, axis and level. For the original 8 quarters every row visible in its summary was `PASS`, with no `FAIL` or `NO_TOTAL` (decision D13). Microsoft's `ProductOrService` product lines are mapped but not reconciled, because Microsoft renames and regroups them between years.

**Overlap warning.** Amazon's `ProductOrService` axis contains two different
splits of the same revenue: `Product` + `Service`, and seven finer categories
(online stores, AWS, ...). Each split sums to the total on its own. **Adding all
members of the axis counts the revenue twice.** Reconciliation must therefore be
done per axis and per level, and never by summing every member.

## 7. Periods and fiscal calendars (observed)

- A **10-K** carries three years of annual data (Amazon FY2023 filing contains
  2021, 2022 and 2023, all with `qtrs = 4`).
- A **10-Q** carries the current and the prior-year quarter (Apple), and for
  Microsoft also the six-month figures (`qtrs = 2`).
- `fy` and `fp` follow each company's own fiscal calendar: the period ending
  2023-12-31 is `fy 2024 / Q1` for Apple, `fy 2024 / Q2` for Microsoft and
  `fy 2023 / FY` for Amazon. **Use `ddate` and `qtrs` to align periods across
  companies, not `fy` and `fp`.**
- Fiscal year ends: Apple late September (a 52 or 53 week year, so the exact date moves), Amazon 31 December, Microsoft 30 June.
- Which release file contains a filing depends on when it was filed. Amazon's
  10-K (filed 2024-02-02) is in `2024q1`; Apple's 10-K is filed in
  November and appears in the Q4 files; Microsoft's 10-K (late July) appears in
  the Q3 files.

## 8. Data quality findings

| # | Finding | Impact | Status |
|---|---|---|---|
| 1 | `dim.tsv` (2024q1) has a row with an extra tab (line 185897). The extra tab sits inside the text of an unrelated investment identifier. pandas error: `Expected 3 fields in line 185897, saw 4` | Strict parsers fail; lenient ones skip or merge the row, and the fields shift | Resolved: Bronze loads it as-is, Silver rejects it through the `segt` check and the quarantine table (D9). No effect on our three companies |
| 2 | Company-wide revenue appears several times in the joined data (Amazon 4 copies, Microsoft 4, Apple 2), with identical values | Sums would be inflated if not deduplicated | Resolved: the copies differ only in `iprx`; keep the lowest (D11) |
| 3 | The tag `Revenues` also appears under the axis `EquityMethodInvestmentNonconsolidatedInvestee`; that is an investee's revenue, not Amazon's | Filtering on the revenue tag alone pulls in the wrong numbers | Resolved: the member is mapped with `include = false` (D12, D13) |
| 4 | Members within `ProductOrService` overlap (section 6) | Double counting | Resolved: reconcile per axis and level, using `in_top_level` and `in_detail_level` (D8, D13) |
| 5 | Companies use different tags for revenue (`RevenueFromContractWithCustomerExcludingAssessedTax`, `Revenues`, ...) | Needs a tag priority list | Resolved: 4 tags in `ref_revenue_tags`; no filing reports a fact under two tags (D12) |
| 6 | `value` is unscaled and `ddate` is rounded to month end | None if known | Documented here |
| 7 | The same fact appears in several filings (a 10-K carries three years, and later filings repeat earlier figures) | Duplicate periods, and a restated number would conflict with the old one | Resolved: the most recently filed report wins (D12) |
| 8 | Fiscal years differ from calendar years, and Apple's year end moves | `fy` and `fp` cannot align companies; date arithmetic ("same date last year") fails for Apple | Align on `ddate` and `qtrs`; the dashboard compares year numbers (D22) |
| 9 | Monthly files exist beside quarterly ones, and monthly files are later folded into quarterly files | The same filing could be loaded twice under two period names | Open: monthly files are not loaded yet (Q8) |

---

# Part B. Tables built by this project

## 9. Bronze (schema `bronze`)

A faithful copy of the source. Every column is text, unchanged.

| Table | Contents | Added columns |
|---|---|---|
| `bronze.sub` | All filings in the loaded periods | `load_period`, `_source_file`, `_ingested_at` |
| `bronze.num` | All numeric facts (about 64.2 million rows for the original 8 quarters) | same three |
| `bronze.dim` | All breakdowns | same three |
| `bronze.ingestion_log` | One row per period and table: status (`SUCCESS`, `FAILED`, `SKIPPED`), rows, seconds, message | |

`load_period` is the file's period name (for example `2024q1`). It must never share a name with a source column (D4). Each period is replaced as a whole, so reloading never duplicates rows (D5).

## 10. Silver (schema `silver`)

Typed, deduplicated and conformed. Only Apple, Amazon and Microsoft, and only revenue.

| Table | Rows (8 quarters) | One row is... |
|---|---|---|
| `ref_companies` | 3 | a company: `cik` (BIGINT), `company` |
| `ref_revenue_tags` | 4 | an accepted revenue tag: `tag` |
| `ref_segment_map` | 56 | a segment member and its clean name (see below) |
| `filings` | 24 | a 10-K or 10-Q of one of the three companies |
| `facts_revenue` | 1,202 | a revenue fact as reported in one filing, after removing duplicate copies |
| `facts_revenue_latest` | 857 | one fact per company, period and segment, taken from the most recently filed report |
| `reconciliation` | | a comparison of segment sum and reported total, per filing, period, axis and level |
| `quarantine` | 0 | a fact that failed a validity rule, with a `reason` |

### `silver.filings`

`adsh`, `company`, `cik`, `registrant_name`, `form` (10-K or 10-Q), `balance_date`, `filed_date`, `fiscal_year`, `fiscal_period`, `load_period`.

### `silver.facts_revenue`

| Column | Meaning |
|---|---|
| `company`, `cik`, `adsh`, `form`, `fiscal_year`, `fiscal_period`, `load_period` | Which company and filing the fact comes from |
| `tag`, `version`, `uom` | The revenue tag, its taxonomy version and the unit (USD only) |
| `period_end` | Period end date (DATE) |
| `qtrs` | Period length in quarters (INT); `4` is a full year |
| `value` | Revenue in USD, `DECIMAL(24,4)`, unscaled |
| `dimn` | `0` = company total, `1` = one segment breakdown |
| `axis`, `member` | The breakdown (NULL for company totals) |

### `silver.facts_revenue_latest`

The columns of `facts_revenue` plus `filed_date`, `segment_name` and `segment_type`. Unique on (`company`, `period_end`, `qtrs`, `dimn`, `axis`, `member`).

### `silver.ref_segment_map`

| Column | Meaning |
|---|---|
| `company`, `axis`, `member` | The SEC code |
| `segment_name` | Clean display name, for example "AWS" |
| `segment_type` | `business_unit`, `geographic`, `product_service` or `excluded` |
| `in_top_level` | True if the member belongs to the top level of its axis (for example `Product`, `Service`) |
| `in_detail_level` | True if the member belongs to the finer level (for example `Online stores`) |
| `include` | False for members that are not the company's own revenue (kept out of Silver's latest table and Gold) |

### `silver.reconciliation`

`company`, `adsh`, `form`, `tag`, `period_end`, `qtrs`, `axis`, `partition_name` (`top` or `detail`), `segment_sum`, `members`, `reported_total`, `diff`, `status` (`PASS`, `FAIL` or `NO_TOTAL`).

### `silver.quarantine`

The columns of `facts_revenue` plus `reason`: `value_not_numeric`, `segment_text_malformed` or `unmapped_member`.

## 11. Gold (schema `gold`)

A star schema. Every key is a generated surrogate key (decision D14).

| Table | Rows (8 quarters) | Columns |
|---|---|---|
| `dim_company` | 3 | `company_key`, `cik`, `company_name`, `fiscal_year_end_month` (Apple 9, Amazon 12, Microsoft 6) |
| `dim_filing` | 24 | `filing_key`, `accession_number`, `form`, `fiscal_year`, `fiscal_period`, `filed_date`, `period_end_date` |
| `dim_segment` | 54 | `segment_key`, `company_key`, `axis`, `member_code`, `segment_name`, `segment_type`, `in_top_level`, `in_detail_level`, `valid_from`, `valid_to`, `is_current` |
| `dim_date` | 2,557 | `date_key` (yyyymmdd), `full_date`, `calendar_year`, `calendar_quarter`, `calendar_month`, `month_name`, `is_month_end`; covers 2019-01-01 to 2025-12-31 |
| `fact_segment_revenue` | 800 | `company_key`, `segment_key`, `filing_key`, `date_key`, `period_length_quarters`, `revenue_usd` (`DECIMAL(38,4)`) |
| `fact_company_revenue` | 57 | `company_key`, `filing_key`, `date_key`, `period_length_quarters`, `revenue_usd` |

Notes:

- The two fact tables together hold the 857 facts of `silver.facts_revenue_latest`: segment facts have `dimn = 1`, company totals `dimn = 0`.
- `dim_segment` is SCD Type 2. Every segment currently has one version, from `1900-01-01` to `9999-12-31` (D15).
- Facts join to the segment version valid on the fact's period end date.
- Full-year figures need `period_length_quarters = 4`, because the facts also hold quarterly values.
- Loading 2025q1 and 2025q2 increases `dim_filing` and both fact tables. The dates in `dim_date` end on 2025-12-31, so any period ending after that needs the range extended first.

## 12. Data quality tables

### `dq.dq_results`

One row per check per run.

| Column | Meaning |
|---|---|
| `run_id` | One id for all checks of a notebook run |
| `run_ts` | Timestamp (UTC) |
| `layer` | `silver` or `gold` |
| `check_name` | Name of the check |
| `actual`, `expected` | The measured value and the value it must equal (or reach, for baseline checks) |
| `result` | `PASS` or `FAIL` |

A notebook raises an error if any of its checks fails, which turns the job red and stops the tasks after it (D17, D20).
