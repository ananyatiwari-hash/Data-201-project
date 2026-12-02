USE nyc_311_database;

-- A3: Do some boroughs wait longer than the city average for the same agency?
-- Techniques: CTEs (WITH), JOIN, GROUP BY, HAVING.

WITH valid_requests AS (
    SELECT s.AgencyCode,
           l.Borough,
           TIMESTAMPDIFF(MINUTE, s.CreatedDate, s.ClosedDate) / 60 AS HoursToClose
    FROM servicerequest AS s
    JOIN location AS l
        ON s.LocationID = l.LocationID
    WHERE s.ClosedDate IS NOT NULL
      AND s.ClosedDate >= s.CreatedDate
      AND l.Borough IN ('BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND')
),
borough_agency AS (
    SELECT AgencyCode,
           Borough,
           COUNT(*) AS ClosedRequests,
           AVG(HoursToClose) AS BoroughAvgHours
    FROM valid_requests
    GROUP BY AgencyCode, Borough
    HAVING COUNT(*) >= 1000
),
agency_city AS (
    SELECT AgencyCode,
           AVG(HoursToClose) AS CityAvgHours
    FROM valid_requests
    GROUP BY AgencyCode
)
SELECT b.Borough,
       b.AgencyCode,
       b.ClosedRequests,
       ROUND(b.BoroughAvgHours, 1) AS BoroughAvgHours,
       ROUND(c.CityAvgHours, 1) AS CityAvgHours,
       ROUND(b.BoroughAvgHours / c.CityAvgHours, 2) AS TimesCityAvg
FROM borough_agency AS b
JOIN agency_city AS c
    ON b.AgencyCode = c.AgencyCode
ORDER BY TimesCityAvg DESC
LIMIT 10;
