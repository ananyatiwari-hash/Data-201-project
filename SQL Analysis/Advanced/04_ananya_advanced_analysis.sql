USE nyc_311_database;

-- A4: What hour of the day does each major complaint type peak?
-- Techniques: window functions (SUM() OVER, ROW_NUMBER() OVER), derived table.

SELECT Problem,
       PeakHour,
       PeakHourRequests,
       PctOfProblem,
       ProblemTotal
FROM (
    SELECT c.Problem,
           HOUR(s.CreatedDate) AS PeakHour,
           COUNT(*) AS PeakHourRequests,
           SUM(COUNT(*)) OVER (PARTITION BY c.Problem) AS ProblemTotal,
           ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY c.Problem), 1) AS PctOfProblem,
           ROW_NUMBER() OVER (PARTITION BY c.Problem ORDER BY COUNT(*) DESC) AS HourRank
    FROM servicerequest AS s
    JOIN problemcategory AS c
        ON s.CategoryID = c.CategoryID
    GROUP BY c.Problem, HOUR(s.CreatedDate)
) AS hourly
WHERE HourRank = 1
ORDER BY ProblemTotal DESC
LIMIT 10;
