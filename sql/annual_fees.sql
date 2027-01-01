-- All sites use each metric's own PA-04 flag. Location rows require
-- descriptive-location eligibility; energy also requires energy-by-location.
WITH scoped AS (
 SELECT 'ALL'::text AS scope_key, 'All recorded sites'::text AS scope_label, t.*
 FROM chargeflow_pa05.analytical_staging t
 UNION ALL
 SELECT recorded_site_key, concat_ws(', ', station_address, station_city, station_state, station_postal_code)
        || ' [' || recorded_site_key || ']', t.*
 FROM chargeflow_pa05.analytical_staging t
 WHERE eligible_descriptive_location = 1
)
SELECT substring(recorded_pacific_start_month,1,4)::int AS year,
 scope_key, scope_label, currency, COUNT(*) AS fee_n, SUM(fee) AS recorded_fee
FROM scoped WHERE eligible_fee_by_currency=1 AND recorded_pacific_start_month IS NOT NULL
GROUP BY 1,2,3,4 ORDER BY 1,2,3,4;
