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
