USE nyc_311_database;

-- A5: Which complaints spiked in the first week of August 2020, and how long did they take to close?
-- Techniques: VIEW, INDEX, EXPLAIN.

-- Step 1: a view that joins all four tables and computes close time once.
CREATE OR REPLACE VIEW v_request_detail AS
SELECT s.RequestID,
       s.CreatedDate,
       s.ClosedDate,
       s.Status,
       s.SubmissionChannel,
       a.AgencyCode,
       a.AgencyName,
       c.Problem,
       c.ProblemDetail,
       l.Borough,
       l.IncidentZip,
       CASE WHEN s.ClosedDate >= s.CreatedDate
            THEN TIMESTAMPDIFF(MINUTE, s.CreatedDate, s.ClosedDate) / 60
       END AS HoursToClose
FROM servicerequest AS s
JOIN agency AS a
    ON s.AgencyCode = a.AgencyCode
JOIN problemcategory AS c
    ON s.CategoryID = c.CategoryID
LEFT JOIN location AS l
    ON s.LocationID = l.LocationID;

-- Step 2: indexes. The v1.1 database already has idx_servicerequest_createddate on CreatedDate
-- and composite (AgencyCode, CreatedDate) / (CategoryID, CreatedDate) indexes. Add one for Borough
-- (run this line only once).
CREATE INDEX idx_location_borough ON location (Borough);

-- Step 3: compare plans. Without the date indexes MySQL scans every row (type = ALL) ...
EXPLAIN
SELECT l.Borough, c.Problem, COUNT(*) AS Requests
FROM servicerequest AS s
    IGNORE INDEX (idx_servicerequest_createddate,
                  idx_servicerequest_agency_createddate,
                  idx_servicerequest_category_createddate)
JOIN problemcategory AS c ON s.CategoryID = c.CategoryID
LEFT JOIN location AS l ON s.LocationID = l.LocationID
WHERE s.CreatedDate >= '2020-08-01' AND s.CreatedDate < '2020-08-08'
GROUP BY l.Borough, c.Problem;

-- ... and through the view it reads only that week's rows from an index (type = ref or range).
EXPLAIN
SELECT Borough, Problem, COUNT(*) AS Requests
FROM v_request_detail
WHERE CreatedDate >= '2020-08-01' AND CreatedDate < '2020-08-08'
GROUP BY Borough, Problem;

-- Step 4: the analysis query, run against the view.
SELECT Borough,
       Problem,
       COUNT(*) AS Requests,
       ROUND(AVG(HoursToClose), 1) AS AvgHoursToClose
FROM v_request_detail
WHERE CreatedDate >= '2020-08-01'
  AND CreatedDate <  '2020-08-08'
GROUP BY Borough, Problem
ORDER BY Requests DESC
LIMIT 10;
