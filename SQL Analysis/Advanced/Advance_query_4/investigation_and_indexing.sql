USE nyc_311_database;
-- Read-only investigation. No new index is needed for A4.
DESCRIBE servicerequest;
DESCRIBE problemcategory;
SELECT MIN(CreatedDate) AS EarliestDate, MAX(CreatedDate) AS LatestDate FROM servicerequest;
SHOW INDEX FROM servicerequest;
SHOW INDEX FROM problemcategory;
SELECT TABLE_NAME, ROUND(DATA_LENGTH / 1024 / 1024, 2) AS DataMB,
       ROUND(INDEX_LENGTH / 1024 / 1024, 2) AS IndexMB
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'nyc_311_database' AND TABLE_NAME = 'servicerequest';
-- Inspect A4 without executing it.
EXPLAIN FORMAT=TREE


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
