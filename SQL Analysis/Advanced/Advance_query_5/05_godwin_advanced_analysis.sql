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
