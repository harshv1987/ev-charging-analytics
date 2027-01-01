-- Private in-memory query only; NEVER write these rows to a CSV or portfolio.
-- All histories of the three exact recorded port keys, including invalid neighbors.
SELECT recorded_port_key, recorded_site_key, recorded_hardware_key, port_number,
 port_type, plug_type, station_name, canonical_record, source_record_number,
 start_utc, end_utc, eligible_gap_record_prerequisite, issue_start_zone_conflict,
 issue_end_zone_conflict, issue_unknown_start_zone, issue_unknown_end_zone
FROM chargeflow_pa05.analytical_staging
WHERE recorded_port_key IN ('PORT-44003f10a1fb509e','PORT-a984f972ee361cca','PORT-28d0f94a5cfdc3aa')
ORDER BY recorded_port_key, start_utc NULLS FIRST, source_record_number;
