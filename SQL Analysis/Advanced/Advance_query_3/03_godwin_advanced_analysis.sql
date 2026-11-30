USE nyc_311_database;

-- A3: Complaint categories with highest unresolved request rates.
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
