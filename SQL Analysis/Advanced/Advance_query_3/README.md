# A3 — Unresolved Service Request Analysis

**DATA 201 — Database Technologies | NYC 311 Service Requests Database**  
**Environment:** MySQL Workbench, `nyc_311_database`  
**Work date:** November 30, 2026

## 1. Business question and objective

I wanted to identify the complaint types with the highest proportion of unresolved service requests. Rather than ranking complaint types by volume alone, I measured outstanding requests relative to the total number of requests for each problem. This can help identify categories that warrant further investigation and resource planning.

## 2. Understanding the dataset

I inspected the `servicerequest`, `problemcategory` and `agency` schemas using `DESCRIBE`. Each service request is identified by `RequestID`; `CategoryID` links the request to its problem category. The `Status` column records the request's reported status and is nullable. The `Problem` column contains the complaint name. The agency table was inspected during preparation but is not required for A3.

I checked the earliest and latest creation dates with `MIN(CreatedDate)` and `MAX(CreatedDate)`. The dataset spans **2020-01-01 00:00:00 to 2026-10-01 02:05:23**. A3 uses the entire loaded dataset, without a date filter or date calculations.


## 3. Understanding request statuses

I grouped service requests by `Status` to determine which values actually appear in the database.

```sql
SELECT Status, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY Status
ORDER BY TotalRequests DESC;
```

| Status | Requests | A3 classification |
|---|---:|---|
| Closed | 22,195,029 | Not counted as unresolved |
| In Progress | 285,535 | Unresolved |
| Open | 83,525 | Unresolved |
| Pending | 63,283 | Unresolved |
| Assigned | 24,507 | Unresolved |
| Started | 4,821 | Unresolved |
| Unspecified | 2,829 | Unknown |
| Cancel | 1 | Cancelled |

I defined unresolved requests as those with one of the five active statuses above. Unspecified and cancelled requests remain in the denominator but do not contribute to the unresolved count. This is an operational definition for this analysis, not proof that every active request is overdue or every closed request was satisfactorily resolved.

The first status query completed in **52.000 seconds**. [Original results and duration](screenshots/05_status_counts_before_index.png).

## 4. Investigating the original execution plan

I used `EXPLAIN FORMAT=TREE` to inspect the status aggregation without running it again. The original plan was:

```text
-> Sort: TotalRequests DESC
    -> Table scan on <temporary>
        -> Aggregate using temporary table
            -> Table scan on servicerequest (cost=2.68e+6 rows=23.4e+6)
```

MySQL estimated a scan of 23.4 million rows. It grouped the records using a temporary table and sorted the resulting status groups. The estimated scan cost of 2.68 million is an optimizer cost, not elapsed seconds. Since the query counts all requests, an exact count requires examining all relevant entries; a full scan is not automatically an incorrect plan.

[Original execution plan](screenshots/06_status_plan_before_index.png).

## 5. Reviewing existing indexes and creating a composite index

I ran `SHOW INDEX FROM servicerequest` and found these existing indexes:

| Index | Columns |
|---|---|
| PRIMARY | RequestID |
| LocationID | LocationID |
| idx_servicerequest_createddate | CreatedDate |
| idx_servicerequest_agency_createddate | AgencyCode, CreatedDate |
| idx_servicerequest_category_createddate | CategoryID, CreatedDate |

None contained `Status`. A3 requires `CategoryID` for the join and `Status` for conditional aggregation. I chose the following composite index to cover both columns, with the join key first:

```sql
CREATE INDEX idx_servicerequest_category_status
ON servicerequest (CategoryID, Status);
```

The index was created in **94.579 seconds**, with zero warnings. I retained the existing indexes. The new index can support covering lookups by `CategoryID` and provide `Status` without an additional lookup into the clustered table for those columns. Its leading column also follows the leftmost-prefix rule; it is not ordered primarily by `Status`.

[Existing indexes](screenshots/07_existing_indexes.png) · [Index creation evidence](screenshots/08_index_creation_and_storage.png).

## 6. Checking storage and verifying the index

After creating the index, I checked the reported table and index allocation:

```sql
SELECT TABLE_NAME,
       ROUND(DATA_LENGTH / 1024 / 1024, 2) AS DataMB,
       ROUND(INDEX_LENGTH / 1024 / 1024, 2) AS IndexMB
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'nyc_311_database'
  AND TABLE_NAME = 'servicerequest';
```

| Metric | Reported size (1024-based MB) |
|---|---:|
| Table data | 5,262.00 |
| Total secondary indexes | 1,432.98 |

These are reported allocations, not a measurement of available disk space or the size of the new index alone. I did not capture a free-disk-space check or a comparable pre-creation storage measurement in this session. Before repeating index creation on another server, I would verify filesystem capacity and workload impact.

I then verified the new index using:

```sql
SHOW INDEX FROM servicerequest
WHERE Key_name = 'idx_servicerequest_category_status';
```

The result confirmed `CategoryID` in position 1 and `Status` in position 2, with a visible, nonunique BTREE index. [Storage and index creation](screenshots/08_index_creation_and_storage.png) · [Index verification](screenshots/09_new_index_verification.png).

## 7. Comparing the status query before and after indexing

I ran the same status query and execution plan again. The optimizer selected a covering index scan on `idx_servicerequest_category_status` instead of the original table scan.

| Metric | Before | After |
|---|---|---|
| Access method | Table scan | Covering index scan |
| Estimated scan rows | 23.4 million | 23.4 million |
| Estimated scan cost | 2.68 million | 2.68 million |
| Temporary aggregation | Yes | Yes |
| Result rows | 8 | 8 |
| Observed duration | 52.000 s | 28.969 s |

The observed reduction was **23.031 seconds (44.29%)**, calculated as `(52.000 - 28.969) / 52.000 × 100`. The status counts remained identical. The index changed the access method, not the number of entries that needed to be examined. These are single-run observations; caching and workload may also affect performance. They are not a controlled benchmark and do not establish the speedup of A3 itself.

[Post-index plan](screenshots/10_status_plan_after_index.png) · [Post-index results and duration](screenshots/11_status_counts_after_index.png).

## 8. Writing the actual advanced query

I used two CTEs, an inner join, conditional aggregation and a percentage calculation to answer the business question.

```sql
WITH ComplaintTotals AS (
    SELECT
        pc.Problem,
        COUNT(*) AS TotalRequests,
        SUM(CASE WHEN sr.Status IN (
            'Open', 'In Progress', 'Pending', 'Assigned', 'Started'
        ) THEN 1 ELSE 0 END) AS UnresolvedRequests
    FROM servicerequest sr
    INNER JOIN problemcategory pc
        ON sr.CategoryID = pc.CategoryID
    GROUP BY pc.Problem
),
UnresolvedPercentage AS (
    SELECT Problem, TotalRequests, UnresolvedRequests,
        ROUND(UnresolvedRequests * 100.0 / TotalRequests, 2)
            AS UnresolvedRate
    FROM ComplaintTotals
    WHERE TotalRequests >= 1000
)
SELECT Problem, TotalRequests, UnresolvedRequests, UnresolvedRate
FROM UnresolvedPercentage
ORDER BY UnresolvedRate DESC
LIMIT 10;
```

The first CTE joins the service requests to problem categories and groups by `Problem`, rather than by the more detailed `CategoryID`. `COUNT(*)` counts every request in each group. `CASE WHEN` returns 1 for an active status and 0 otherwise; `SUM()` adds those flags to count unresolved requests.

The second CTE divides unresolved requests by total requests and multiplies by 100. I selected a minimum of 1,000 total requests to reduce the influence of very small complaint groups. This is my analytical threshold, not a course requirement. The final query sorts the rounded percentages in descending order and returns ten rows. If equal rounded rates occur at the cutoff, the query does not specify a secondary tie-breaker.

[Executable A3 SQL](03_godwin_advanced_analysis.sql).

## 9. Actual results and interpretation

| Problem | Total requests | Unresolved | Rate (%) |
|---|---:|---:|---:|
| Construction Lead Dust | 6,845 | 6,842 | 99.96 |
| Harboring Bees/Wasps | 3,012 | 2,923 | 97.05 |
| Snow Removal | 2,745 | 2,653 | 96.65 |
| For Hire Vehicle Report | 2,857 | 2,444 | 85.54 |
| Taxi Report | 4,673 | 3,996 | 85.51 |
| Private or Charter School Reopening | 2,101 | 967 | 46.03 |
| Illegal Animal Kept as Pet | 3,671 | 1,575 | 42.90 |
| Unleashed Dog | 9,955 | 4,135 | 41.54 |
| Vacant Lot | 3,962 | 1,558 | 39.32 |
| Lot Condition | 9,267 | 3,631 | 39.18 |

Construction Lead Dust had the highest observed unresolved rate (99.96%), followed by Harboring Bees/Wasps (97.05%) and Snow Removal (96.65%). These categories may warrant further investigation. I would not conclude that agencies are performing poorly solely from these percentages: request age, status update practices and differences between complaint types can influence the rates. The results describe the loaded dataset, not necessarily current live NYC conditions.

[Actual query results](screenshots/12_a3_query_results.png).

## 10. Investigating the actual A3 execution plan

I used `EXPLAIN FORMAT=TREE` on the complete A3 query. The plan showed:

- A covering index scan of `problemcategory` using `idx_category_lookup` (1,439 estimated rows).
- A covering index lookup on `servicerequest` using `idx_servicerequest_category_status`, matching `CategoryID` (697 estimated rows per lookup).
- A nested loop inner join, with approximately one million estimated joined rows.
- Group aggregation, a minimum-count filter and CTE materialization, followed by a scan of the estimated 247 intermediate rows, sorting and a ten-row limit.

The covering index lookup confirms that MySQL selected the new index for the actual A3 query. Scanning the small intermediate CTE is not the same as scanning the full service request table. The join row estimate appears low relative to the dataset size; these are estimates, not actual row counts. I did not run `EXPLAIN ANALYZE` on this unbounded query.

[Plan screenshot](screenshots/13_a3_execution_plan.png) · [Full execution plan text](03_godwin_execution_plan.txt).

## 11. Conclusion and reproducibility

A3 successfully returned ten complaint types and demonstrated joins, CTEs, conditional aggregation, indexing and execution plan interpretation. The status verification query showed a lower observed duration after indexing. A3's actual execution duration and pre-index plan were not captured, so I do not claim a measured A3 speedup.

For the dashboard, I recommend a horizontal bar chart of `UnresolvedRate` with total and unresolved counts available as labels or tooltips.

The supporting [investigation SQL](investigation_and_indexing.sql) records the schema checks, index investigation, storage query and execution plans. The already executed index-creation statement is commented out to prevent accidental duplicate creation. Screenshots are preserved as supplied. 
