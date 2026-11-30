USE nyc_311_database;

-- Dataset structure and coverage
DESCRIBE servicerequest;
DESCRIBE problemcategory;
DESCRIBE agency;
SELECT MIN(CreatedDate) AS EarliestDate,
       MAX(CreatedDate) AS LatestDate
FROM servicerequest;

-- Status discovery and baseline (recorded before index creation)
SELECT Status, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY Status
ORDER BY TotalRequests DESC;

EXPLAIN FORMAT=TREE
SELECT Status, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY Status
ORDER BY TotalRequests DESC;

SHOW INDEX FROM servicerequest;

-- Historical index creation: already executed successfully.
-- Do not rerun on the current database. On another database, verify
-- existing indexes, available filesystem space and workload first.
-- CREATE INDEX idx_servicerequest_category_status
-- ON servicerequest (CategoryID, Status);

-- Reported table and index allocation (not filesystem free space)
SELECT TABLE_NAME,
       ROUND(DATA_LENGTH / 1024 / 1024, 2) AS DataMB,
       ROUND(INDEX_LENGTH / 1024 / 1024, 2) AS IndexMB
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'nyc_311_database'
  AND TABLE_NAME = 'servicerequest';

SHOW INDEX FROM servicerequest
WHERE Key_name = 'idx_servicerequest_category_status';

-- Post-index plan and timing
EXPLAIN FORMAT=TREE
SELECT Status, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY Status
ORDER BY TotalRequests DESC;

SELECT Status, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY Status
ORDER BY TotalRequests DESC;

-- A3 estimated execution plan
EXPLAIN FORMAT=TREE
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
