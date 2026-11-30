# A4 — Pareto Analysis of Complaint Categories

**DATA 201 — Database Technologies | NYC 311 Service Requests Database**  
**Environment:** MySQL Workbench, `nyc_311_database`  
**Work date:** November 30, 2026

## 1. Business question and objective

I wanted to identify the complaint categories that collectively account for approximately 80% of service requests. Instead of returning a fixed number of the most common complaints, as in my earlier B2 and A1 queries, I calculated cumulative demand and identified the categories required to reach a defined threshold. I selected 80% as an analytical cutoff, not an instructor requirement.

## 2. Understanding the dataset

I inspected the schemas of `servicerequest` and `problemcategory`. `RequestID` is the service request primary key; `CategoryID` connects requests to the category table. `Problem` is the complaint label. I grouped by `Problem`, not by `CategoryID` or `ProblemDetail`, so several category IDs sharing a problem label contribute to the same result.

The creation-date audit from preparation showed records spanning **2020-01-01 00:00:00 to 2026-10-01 02:05:23**. A4 includes the entire loaded dataset, with no date or status restriction. The denominator is the sum of requests matched by the inner join; it is not a count from the live NYC portal.


## 3. Index and storage investigation

I reviewed the existing indexes before deciding whether A4 needed another one. The relevant service request indexes were:

| Index | Columns | Role |
|---|---|---|
| `idx_servicerequest_category_createddate` | CategoryID, CreatedDate | Existing covering candidate for A4 |
| `idx_servicerequest_category_status` | CategoryID, Status | Created previously for A3; also covers CategoryID |

The A3 preparation recorded 5,262.00 MiB of table data and 1,432.98 MiB of reported total index storage. These are the reported `information_schema` values from that earlier step, not an A4 storage benchmark or an available disk-space measurement. The category-status index had been created in 94.579 seconds with zero warnings during A3. I did not create a new index for A4 or alter existing indexes.

Evidence: [Original indexes](../Advance_query_3/screenshots/07_existing_indexes.png), [prior index creation and storage](../Advance_query_3/screenshots/08_index_creation_and_storage.png), [category-status verification](../Advance_query_3/screenshots/09_new_index_verification.png).

## 4. Query development

I divided the analysis into three CTEs. `ComplaintTotals` joins requests to the category table and counts requests per problem. `RunningTotals` computes the grand total with `SUM(TotalRequests) OVER ()` and the cumulative total with an ordered window frame. `PercentageCalculation` computes individual, cumulative and preceding percentages. I used descending request counts and `Problem` as a deterministic tie-breaker. The final filter uses the unrounded preceding percentage, so the row crossing 80% is included.

```sql
USE nyc_311_database;

-- A4: Complaint categories accounting for
-- approximately 80% of all service requests.

WITH ComplaintTotals AS (
    SELECT
        pc.Problem,
        COUNT(*) AS TotalRequests
    FROM servicerequest sr
    INNER JOIN problemcategory pc
        ON sr.CategoryID = pc.CategoryID
    GROUP BY pc.Problem
),

RunningTotals AS (
    SELECT
        Problem,
        TotalRequests,
        SUM(TotalRequests) OVER () AS GrandTotal,
        SUM(TotalRequests) OVER (
            ORDER BY TotalRequests DESC, Problem
            ROWS BETWEEN UNBOUNDED PRECEDING
            AND CURRENT ROW
        ) AS RunningTotal
    FROM ComplaintTotals
),

PercentageCalculation AS (
    SELECT
        Problem,
        TotalRequests,
        RunningTotal,
        ROUND(
            TotalRequests * 100.0 / GrandTotal, 2
        ) AS RequestPercentage,
        ROUND(
            RunningTotal * 100.0 / GrandTotal, 2
        ) AS CumulativePercentage,
        (RunningTotal - TotalRequests) * 100.0
            / GrandTotal AS PreviousPercentage
    FROM RunningTotals
)

SELECT
    Problem,
    TotalRequests,
    RunningTotal,
    RequestPercentage,
    CumulativePercentage
FROM PercentageCalculation
WHERE PreviousPercentage < 80
ORDER BY TotalRequests DESC, Problem;
```

The `ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW` frame adds all preceding rows and the current row. The grand total is calculated before filtering so the percentages are relative to all matched requests, rather than only the selected complaint types. The displayed percentages are rounded to two decimal places.

## 5. Execution plan and index reuse

I ran `EXPLAIN FORMAT=TREE` on the A4 statement. The complete copied plan is saved in [04_godwin_execution_plan.txt](04_godwin_execution_plan.txt).

| Operation | Estimated rows | Interpretation |
|---|---:|---|
| Covering index scan on category table (`idx_category_lookup`) | 1,439 | Reads category information from an index |
| Covering index lookup on request table (`idx_servicerequest_category_createddate`) | 608 per lookup | Matches by the leading CategoryID column |
| Nested loop inner join | 875,093 | Estimated matching rows, not actual count |
| Group aggregate / materialized ComplaintTotals | 247 | Estimated grouped result |
| Window aggregates, temporary table and sort | 247 at intermediate stages | Computes grand and running totals |
| Materialized RunningTotals and final filter | 0 | Estimation discrepancy; actual query returned 32 rows |

The chosen request index contains `CategoryID` as its leftmost column and covers the request-side columns needed by A4. `CreatedDate` is not referenced by the query. I reused the existing index instead of adding a redundant index. The optimizer's exact reason for choosing it over the category-status index is not established by EXPLAIN alone.

The final estimated cost of 2.85 does not represent the entire workload or elapsed time. The query still aggregates millions of matching requests, and the cardinality estimates differ from actual results. The scans of aggregated CTEs and sorting for the running total are expected operations. I did not use EXPLAIN ANALYZE on the unbounded table.

Evidence: [EXPLAIN screenshot](screenshots/09_a4_explain.png).

## 6. Execution and validation

| Metric | Observed result |
|---|---:|
| Actual result rows | 32 |
| Execution duration | 18.984 seconds |
| Fetch duration | 0.000 seconds |
| Cumulative requests at cutoff | 18,221,755 |
| Cumulative percentage at row 31 | 79.63% |
| Cumulative percentage at row 32 | 80.42% |

The final included category is Noise - Helicopter (178,337 requests). The preceding category, ELECTRIC, ends at 79.63%, confirming the boundary behavior. I checked that the cumulative request count increases with each row. The two result-grid screenshots show all 32 rows; the running totals were cross-checked against the counts.

Evidence: [Rows 1–25](screenshots/07_a4_results_rows_01_25.png), [actual runtime](screenshots/11_a4_execution_duration.png), [rows 26–32 and threshold](screenshots/12_a4_final_threshold.png).

## 7. Business findings

| Complaint category | Requests | Individual share | Cumulative share |
|---|---:|---:|---:|
| Illegal Parking | 2,946,760 | 13.00% | 13.00% |
| Noise - Residential | 2,569,593 | 11.34% | 24.34% |
| HEAT/HOT WATER | 1,656,424 | 7.31% | 31.65% |
| Noise - Street/Sidewalk | 1,171,959 | 5.17% | 36.83% |
| Blocked Driveway | 1,081,408 | 4.77% | 41.60% |

I found that 32 complaint types account for 80.42% of the analyzed requests, or 18,221,755 requests. Illegal Parking alone contributes 13.00%, and together with Noise - Residential it accounts for 24.34%. The top ten categories reach 53.59%. This concentration can inform staffing, resource allocation and further investigation. It does not establish that these categories have the greatest severity, cost or unmet need.

For the dashboard, I recommend a Pareto combination chart: complaint counts as descending bars, cumulative percentage as a line, and an 80% reference line. The dashboard should retain the original cumulative percentages rather than recomputing the denominator using only these 32 rows.

## 8. Limitations and conclusion

The analysis covers the loaded snapshot, not the evolving citywide portal or a population-normalized rate. The query groups the problem labels as stored, without combining related labels. The execution duration is a single observed run; no pre-index A4 runtime or controlled benchmark was collected. I therefore do not claim an A4 speedup or attribute A3's status-query performance improvement to A4. The existing covering index was selected, the query executed successfully, and the final result crossed the intended 80% threshold.

## 9. Package contents

- `04_godwin_advanced_analysis.sql`: final A4 query.
- `investigation_and_indexing.sql`: read-only investigation and EXPLAIN reproduction; no index creation.
- `04_godwin_execution_plan.txt`: complete copied execution plan.
- `screenshots/`: selected original evidence; shared index evidence is linked from A3.
