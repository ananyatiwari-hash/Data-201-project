USE nyc_311_database;

-- Dashboard setup: pre-aggregated summary tables for the dashboard.
-- Takes about 20 minutes once on the v1.1 database (22.7M requests); the dashboard then
-- queries about 1.9M summary rows instead of 22.7M requests.

-- The view from A5 (05_ananya_advanced_analysis.sql), repeated here so this script runs on its own.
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

-- Daily summary: one row per day, borough, agency, complaint type and channel.
DROP TABLE IF EXISTS dash_daily;
CREATE TABLE dash_daily AS
SELECT DATE(CreatedDate) AS RequestDate,
       COALESCE(NULLIF(Borough, 'Unspecified'), 'UNKNOWN') AS Borough,
       AgencyCode,
       Problem,
       COALESCE(NULLIF(TRIM(SubmissionChannel), ''), 'UNKNOWN') AS Channel,
       COUNT(*) AS Requests,
       SUM(ClosedDate IS NULL) AS OpenRequests,
       COUNT(HoursToClose) AS ClosedValid,
       SUM(HoursToClose) AS TotalHoursToClose,
       MAX(HoursToClose) AS MaxHoursToClose
FROM v_request_detail
GROUP BY DATE(CreatedDate),
         COALESCE(NULLIF(Borough, 'Unspecified'), 'UNKNOWN'),
         AgencyCode,
         Problem,
         COALESCE(NULLIF(TRIM(SubmissionChannel), ''), 'UNKNOWN');

CREATE INDEX idx_dash_daily_date ON dash_daily (RequestDate, Borough);

-- Hourly summary: one row per month, hour of day, borough and complaint type.
DROP TABLE IF EXISTS dash_hourly;
CREATE TABLE dash_hourly AS
SELECT DATE(DATE_SUB(CreatedDate, INTERVAL DAYOFMONTH(CreatedDate) - 1 DAY)) AS RequestMonth,
       HOUR(CreatedDate) AS RequestHour,
       COALESCE(NULLIF(Borough, 'Unspecified'), 'UNKNOWN') AS Borough,
       AgencyCode,
       Problem,
       COUNT(*) AS Requests
FROM v_request_detail
GROUP BY RequestMonth, RequestHour,
         COALESCE(NULLIF(Borough, 'Unspecified'), 'UNKNOWN'),
         AgencyCode, Problem;

CREATE INDEX idx_dash_hourly_month ON dash_hourly (RequestMonth, Borough);

-- Check: both totals should equal the number of rows in servicerequest (22,659,530 in v1.1).
SELECT (SELECT SUM(Requests) FROM dash_daily) AS DailyTotal,
       (SELECT SUM(Requests) FROM dash_hourly) AS HourlyTotal,
       (SELECT COUNT(*) FROM dash_daily) AS DailyRows,
       (SELECT COUNT(*) FROM dash_hourly) AS HourlyRows;
