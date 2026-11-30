USE nyc_311_database;

-- Inspect the schema and existing indexes.
DESCRIBE servicerequest;
DESCRIBE agency;
SHOW INDEX FROM servicerequest;

-- Investigation query: captured before and after index creation.
SELECT SubmissionChannel, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY SubmissionChannel
ORDER BY TotalRequests DESC;

-- Historical DDL: already executed. Uncomment only if the index is absent,
-- sufficient disk space is confirmed, and index creation is authorized.
-- CREATE INDEX idx_servicerequest_agency_channel
-- ON servicerequest (AgencyCode, SubmissionChannel);

SHOW INDEX FROM servicerequest
WHERE Key_name = 'idx_servicerequest_agency_channel';

SELECT TABLE_NAME,
       ROUND(DATA_LENGTH / 1024 / 1024, 2) AS DataMB,
       ROUND(INDEX_LENGTH / 1024 / 1024, 2) AS IndexMB
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'nyc_311_database'
  AND TABLE_NAME = 'servicerequest';

EXPLAIN FORMAT=TREE
SELECT SubmissionChannel, COUNT(*) AS TotalRequests
FROM servicerequest
GROUP BY SubmissionChannel
ORDER BY TotalRequests DESC;

-- Actual A5 plans: run individually when needed; original EXPLAIN was slow.
-- No EXPLAIN ANALYZE is required.
EXPLAIN FORMAT=TREE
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

EXPLAIN FORMAT=TREE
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
