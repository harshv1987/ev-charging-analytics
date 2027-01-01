-- Recorded starts, not arrivals or utilization. Pacific local time.
SELECT CAST(start_utc AT TIME ZONE 'America/Los_Angeles' AS date) AS bucket, COUNT(*) AS starts
FROM chargeflow_pa05.analytical_staging
WHERE eligible_descriptive_month=1 AND recorded_pacific_start_month LIKE '2019-%'
GROUP BY 1 ORDER BY 1;
