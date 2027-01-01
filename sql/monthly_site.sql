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
SELECT substring(recorded_pacific_start_month,1,4)::int AS year, substring(recorded_pacific_start_month,6,2)::int AS month, scope_key, scope_label,
 COUNT(*) FILTER (WHERE eligible_descriptive_month=1) AS starts,
 COUNT(*) FILTER (WHERE eligible_energy=1 AND (scope_key='ALL' OR eligible_energy_by_location=1)) AS energy_n,
 SUM(energy_kwh) FILTER (WHERE eligible_energy=1 AND (scope_key='ALL' OR eligible_energy_by_location=1)) AS energy_kwh,
 COUNT(*) FILTER (WHERE eligible_reported_total_duration=1) AS reported_n,
 SUM(reported_total_seconds) FILTER (WHERE eligible_reported_total_duration=1) AS reported_seconds,
 COUNT(*) FILTER (WHERE eligible_active_charging_duration=1) AS active_n,
 SUM(reported_charging_seconds) FILTER (WHERE eligible_active_charging_duration=1) AS active_seconds,
 COUNT(*) FILTER (WHERE eligible_timestamp_duration=1) AS timestamp_n,
 SUM(timestamp_elapsed_seconds) FILTER (WHERE eligible_timestamp_duration=1) AS timestamp_seconds
FROM scoped WHERE recorded_pacific_start_month IS NOT NULL
GROUP BY 1,2,3,4
ORDER BY 1,2,3,4;
