# A5 — Digital Service Request Adoption Across Agencies

**DATA 201 — Database Technologies | NYC 311 Service Requests Database**  
**Environment:** MySQL Workbench, `nyc_311_database`  
**Work date:** November 30, 2026

## 1. Business question and objective

I wanted to identify agencies whose share of digitally submitted service requests exceeds the overall citywide share. This extends the earlier submission-channel distribution analysis by comparing agency-level rates with a common benchmark. I used CTEs, conditional aggregation, joins, scalar subqueries and window functions, and investigated the impact of indexing and query rewriting.

## 2. Understanding the dataset

I inspected the `servicerequest` and `agency` schemas. `RequestID` identifies each request, `AgencyCode` links requests to agencies, `AgencyName` supplies the descriptive name, and `SubmissionChannel` identifies the recorded submission method. The date audit from earlier preparation showed records from 2020-01-01 00:00:00 through 2026-10-01 02:05:23. A5 uses the entire loaded snapshot, with no date filter.


I grouped the requests by submission channel and obtained the following counts:

| Channel | Requests | Classification |
|---|---:|---|
| ONLINE | 9,430,087 | Digital |
| PHONE | 6,744,260 | Non-digital |
| MOBILE | 4,534,548 | Digital |
| UNKNOWN | 1,946,971 | Unknown |
| OTHER | 3,664 | Other |
| **Total** | **22,659,530** | |

I classified ONLINE and MOBILE as digital channels. UNKNOWN and OTHER remain in the denominator but are not counted as confirmed digital requests. The 13,964,635 digital requests represent 61.63% of the snapshot. This is a request-weighted benchmark, not an average of individual agency rates. Channel labels do not independently establish the quality or accessibility of an agency's services.

Evidence: [initial channel results](screenshots/05_submission_channels_before.png).

## 3. Index investigation and creation

The original channel-count query took 53.969 seconds and returned five rows. I reviewed the previously documented indexes and identified that the required combination of `AgencyCode` and `SubmissionChannel` was not covered by the existing agency/date index. I created the following nonunique BTREE index:

```sql
CREATE INDEX idx_servicerequest_agency_channel
ON servicerequest (AgencyCode, SubmissionChannel);
```

Creation took 122.140 seconds with zero warnings. I verified the key sequence using `SHOW INDEX`: AgencyCode is first and SubmissionChannel second. This supports agency lookups and provides covering access to both columns. The investigation query groups by the second column alone, so a full covering index scan may still be needed.

Evidence: [prior indexes](../Advance_query_3/screenshots/07_existing_indexes.png), [index creation](screenshots/06_index_creation.png), [index verification](screenshots/07_index_verification.png).

## 4. Storage verification

After index creation, I inspected `information_schema.TABLES` for the service request table. The reported DATA_LENGTH was 5,262.00 MiB and INDEX_LENGTH was 1,432.98 MiB. The SQL labels these values DataMB and IndexMB, but division by 1024 squared gives MiB. These are reported storage estimates, not free disk space or the size of the new index alone. The values match the earlier reported figures; no individual index storage increase can be established from them. Free disk space was not captured.


## 5. Channel-query performance comparison

I ran EXPLAIN FORMAT=TREE after creating the index. The plan showed a covering index scan using `idx_servicerequest_agency_channel`, an estimated 23.4 million rows and scan cost of 2.68e+6, followed by temporary-table aggregation and sorting. I reran the original investigation query and obtained identical channel counts.

| Metric | Before index | After index |
|---|---:|---:|
| Execution duration | 53.969 s | 30.922 s |
| Returned rows | 5 | 5 |
| Access method | Not captured | Covering index scan |

The observed reduction was 23.047 seconds (42.70%). The pre-index plan was not captured, so I do not claim a verified change from a particular earlier access method. These measurements concern the channel-count query, not the original A5 analytical query.

Evidence: [post-index plan](screenshots/09_channel_explain_after.png), [post-index results and duration](screenshots/11_channel_results_after.png).

## 6. Original A5 query

I first joined the agency table to the service request table, aggregated counts per agency, calculated the citywide benchmark from those totals, and calculated each agency's digital submission rate. Scalar subqueries retrieved the benchmark for comparison and display. I filtered using unrounded rates and rounded only the displayed percentages.

```sql
USE nyc_311_database;

-- A5: Agencies with above-benchmark digital service request adoption.
WITH AgencyTotals AS (
    SELECT a.AgencyCode, a.AgencyName,
           COUNT(*) AS TotalRequests,
           SUM(CASE WHEN sr.SubmissionChannel IN ('ONLINE', 'MOBILE')
                    THEN 1 ELSE 0 END) AS DigitalRequests
    FROM servicerequest sr
    INNER JOIN agency a ON sr.AgencyCode = a.AgencyCode
    GROUP BY a.AgencyCode, a.AgencyName
),
CitywideBenchmark AS (
    SELECT SUM(DigitalRequests) * 100.0 / SUM(TotalRequests) AS CitywideRate
    FROM AgencyTotals
),
AgencyPercentages AS (
    SELECT AgencyCode, AgencyName, TotalRequests, DigitalRequests,
           DigitalRequests * 100.0 / TotalRequests AS DigitalRate
    FROM AgencyTotals
)
SELECT AgencyCode, AgencyName, TotalRequests, DigitalRequests,
       ROUND(DigitalRate, 2) AS DigitalRate,
       ROUND((SELECT CitywideRate FROM CitywideBenchmark), 2) AS CitywideRate
FROM AgencyPercentages
WHERE DigitalRate > (SELECT CitywideRate FROM CitywideBenchmark)
ORDER BY DigitalRate DESC;
```

The query returned seven rows in 147.656 seconds. Its EXPLAIN FORMAT=TREE took 158.734 seconds. The plan showed a small agency table scan (18 estimated rows), nested-loop join with covering index lookups on service requests, temporary-table aggregation, CTE materialization and scalar subqueries marked as running once. The `Rows fetched before execution` entries suggest some work may have been done during optimization, but the exact cause of the EXPLAIN duration is not established.

Evidence: [original execution duration](screenshots/10_original_a5_duration.png), [original results](screenshots/12_original_a5_results.png), [original EXPLAIN](screenshots/13_original_a5_explain.png), [complete original plan](05_original_execution_plan.txt).

## 7. Query rewriting and optimization

I rewrote A5 to aggregate service requests by AgencyCode before joining to the agency table. I also replaced scalar benchmark subqueries with `SUM() OVER ()` window functions over the agency-level totals. The final join supplies the agency name after aggregation. This reduces the logical number of rows requiring descriptive agency data. Both A5 versions had the same composite index available; no further index was created for the rewrite.

```sql
USE nyc_311_database;

-- A5: Optimized digital submission analysis.
WITH AgencyTotals AS (
    SELECT AgencyCode,
           COUNT(*) AS TotalRequests,
           SUM(CASE WHEN SubmissionChannel IN ('ONLINE', 'MOBILE')
                    THEN 1 ELSE 0 END) AS DigitalRequests
    FROM servicerequest
    GROUP BY AgencyCode
),
AgencyPercentages AS (
    SELECT AgencyCode, TotalRequests, DigitalRequests,
           DigitalRequests * 100.0 / TotalRequests AS DigitalRate,
           SUM(DigitalRequests) OVER () * 100.0
               / SUM(TotalRequests) OVER () AS CitywideRate
    FROM AgencyTotals
)
SELECT a.AgencyCode, a.AgencyName, ap.TotalRequests, ap.DigitalRequests,
       ROUND(ap.DigitalRate, 2) AS DigitalRate,
       ROUND(ap.CitywideRate, 2) AS CitywideRate
FROM AgencyPercentages ap
INNER JOIN agency a ON ap.AgencyCode = a.AgencyCode
WHERE ap.DigitalRate > ap.CitywideRate
ORDER BY DigitalRate DESC;
```

The two versions are logically equivalent when all service requests have valid agency references, as intended by the foreign key relationship. The original query calculates the benchmark over joined requests; the optimized one calculates it over all service requests before joining. I observed identical output on the loaded snapshot.

## 8. Optimized execution plan

| Operation | Interpretation |
|---|---|
| Covering index scan on servicerequest | Reads AgencyCode and SubmissionChannel from the composite index; still scans all entries |
| Group aggregate | Counts all and digital requests per agency before the final join |
| Materialize AgencyTotals | Stores intermediate aggregate rows |
| Buffered window aggregates | Compute the request-weighted citywide rate |
| Materialize AgencyPercentages | Stores agency rates and benchmark |
| Index lookup using auto_key0 | Optimizer-created internal index on the materialized result; not permanent schema DDL |
| Agency scan, nested loop, filter and sort | Joins names and returns above-benchmark agencies in descending order |

The optimized EXPLAIN completed in 0.015 seconds. Both plans contain substantial estimation discrepancies: the original estimates 65,151 joined rows and zero later rows, while the optimized plan estimates 5,970 aggregate rows and 1.4 million final joined rows. These are optimizer estimates, not actual row counts. I do not compare the final displayed cost figures as if they were measured execution times.

Evidence: [optimized EXPLAIN and durations](screenshots/14_optimized_a5_explain.png), [complete optimized plan](05_optimized_execution_plan.txt).

## 9. Performance and result validation

| Metric | Original A5 | Optimized A5 |
|---|---:|---:|
| Execution duration | 147.656 s | 27.687 s |
| Fetch duration | 0.000 s | 0.000 s |
| Rows returned | 7 | 7 |
| Citywide benchmark | 61.63% | 61.63% |
| EXPLAIN duration | 158.734 s | 0.015 s |

The optimized query saved 119.969 seconds, an observed 81.25% reduction (approximately 5.33 times as fast). I compared the two result grids and confirmed that all displayed agency names, counts, rates and benchmark values matched. The timings are single observed runs, not controlled benchmarks; caching and workload may contribute to differences, and the separate effects of pre-aggregation and window functions were not isolated.

| Agency | Total requests | Digital requests | Digital rate | Citywide rate |
|---|---:|---:|---:|---:|
| EDC — Economic Development Corporation | 178,337 | 176,302 | 98.86% | 61.63% |
| NYPD — New York City Police Department | 9,911,156 | 8,324,001 | 83.99% | 61.63% |
| DHS — Department of Homeless Services | 299,491 | 238,294 | 79.57% | 61.63% |
| OSE — Mayor's Office of Special Enforcement | 70,955 | 50,872 | 71.70% | 61.63% |
| OOS — Office of the Sheriff | 4,560 | 3,263 | 71.56% | 61.63% |
| TLC — Taxi and Limousine Commission | 204,173 | 132,858 | 65.07% | 61.63% |
| DOE — Department of Education | 8,783 | 5,586 | 63.60% | 61.63% |

Evidence: [optimized query results and duration](screenshots/15_optimized_a5_results.png). Each displayed agency rate was cross-checked against its counts.

## 10. Business findings and conclusion

I found seven agencies above the citywide benchmark of 61.63%. EDC had the highest digital share at 98.86%, while NYPD had the largest digital volume among the returned agencies, with 8,324,001 requests. The difference between volume and share is important: a high rate does not necessarily indicate high demand. These findings can support investigation of channel preferences, accessibility and digital service planning. They describe recorded submission channels, not the number of unique residents, changes over time, or causal agency performance.

My final A5 query demonstrates conditional aggregation, CTEs, window functions, joins, covering index reuse and pre-aggregation. I retained the original SQL and both execution plans to document the observed performance difference. The optimized query is the final A5 portfolio query; the original version is comparison evidence, not a separate advanced query for the required count.

## 11. Reproduction and files

Run `05_godwin_advanced_analysis.sql` against the populated database for the final result. `05_godwin_original_analysis.sql` preserves the original query. `investigation_and_indexing.sql` contains the investigation statements and both EXPLAIN statements; execute individually as needed, because the original EXPLAIN took considerable time. The historical CREATE INDEX is commented out to prevent accidental duplicate creation. No unbounded EXPLAIN ANALYZE is included.

- [Final SQL](05_godwin_advanced_analysis.sql)
- [Original SQL](05_godwin_original_analysis.sql)
- [Investigation SQL](investigation_and_indexing.sql)
- [Original plan](05_original_execution_plan.txt)
- [Optimized plan](05_optimized_execution_plan.txt)

### Screenshot inventory

- [04_prior_indexes.png](../Advance_query_3/screenshots/07_existing_indexes.png)
- [05_submission_channels_before.png](screenshots/05_submission_channels_before.png)
- [06_index_creation.png](screenshots/06_index_creation.png)
- [07_index_verification.png](screenshots/07_index_verification.png)
- [09_channel_explain_after.png](screenshots/09_channel_explain_after.png)
- [10_original_a5_duration.png](screenshots/10_original_a5_duration.png)
- [11_channel_results_after.png](screenshots/11_channel_results_after.png)
- [12_original_a5_results.png](screenshots/12_original_a5_results.png)
- [13_original_a5_explain.png](screenshots/13_original_a5_explain.png)
- [14_optimized_a5_explain.png](screenshots/14_optimized_a5_explain.png)
- [15_optimized_a5_results.png](screenshots/15_optimized_a5_results.png)
