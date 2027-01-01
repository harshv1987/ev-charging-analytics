-- CR-01-PA-05 PROPOSED ONLY. Aggregate integrity checks; no business analysis.
WITH flags AS (
    SELECT COALESCE(to_char(t.start_utc AT TIME ZONE 'America/Los_Angeles', 'YYYY'), '<NA>') AS year,
           v.metric, v.eligible
    FROM chargeflow_pa05.analytical_staging t
    CROSS JOIN LATERAL (VALUES
      ('descriptive_month', t.eligible_descriptive_month),
      ('descriptive_location', t.eligible_descriptive_location),
      ('energy', t.eligible_energy),
      ('reported_duration', t.eligible_reported_duration),
      ('timestamp_duration', t.eligible_timestamp_duration),
      ('fee_by_currency', t.eligible_fee_by_currency),
      ('reported_ghg', t.eligible_reported_ghg),
      ('reported_gasoline', t.eligible_reported_gasoline),
      ('gap_record_prerequisite', t.eligible_gap_record_prerequisite),
      ('energy_by_location', t.eligible_energy_by_location),
      ('reported_total_duration', t.eligible_reported_total_duration),
      ('active_charging_duration', t.eligible_active_charging_duration)
    ) AS v(metric, eligible)
), global_counts AS (
    SELECT metric, COUNT(*) AS raw, SUM(eligible) AS eligible, COUNT(*)-SUM(eligible) AS excluded
    FROM flags GROUP BY metric
), annual_counts AS (
    SELECT year, metric, COUNT(*) AS raw, SUM(eligible) AS eligible, COUNT(*)-SUM(eligible) AS excluded
    FROM flags GROUP BY year, metric
), year_objects AS (
    SELECT year, jsonb_object_agg(metric,jsonb_build_object('raw',raw,'eligible',eligible,'excluded',excluded)) AS metrics
    FROM annual_counts GROUP BY year
), table_checks AS (
    SELECT jsonb_build_object(
      'raw', COUNT(*),
      'canonical', COUNT(*) FILTER (WHERE t.canonical_record=1),
      'base', COUNT(*) FILTER (WHERE t.analytic_base=1),
      'noncanonical', COUNT(*) FILTER (WHERE t.canonical_record=0),
      'composite_conflicts', COUNT(*) FILTER (WHERE t.issue_canonical_composite_conflict=1),
      'interval_conflicts', COUNT(*) FILTER (WHERE t.issue_canonical_repeated_interval_conflict=1),
      'duplicate_primary_keys', COUNT(*)-COUNT(DISTINCT (t.source_sha256,t.source_record_number)),
      'noncanonical_or_conflict_eligible', COUNT(*) FILTER (WHERE
        (t.canonical_record=0 OR t.issue_canonical_composite_conflict=1 OR t.issue_canonical_repeated_interval_conflict=1)
         AND (t.eligible_descriptive_month=1 OR t.eligible_descriptive_location=1 OR t.eligible_energy=1 OR t.eligible_reported_duration=1 OR t.eligible_timestamp_duration=1 OR t.eligible_fee_by_currency=1 OR t.eligible_reported_ghg=1 OR t.eligible_reported_gasoline=1 OR t.eligible_gap_record_prerequisite=1 OR t.eligible_energy_by_location=1 OR t.eligible_reported_total_duration=1 OR t.eligible_active_charging_duration=1)),
      'bad_canonical_reference', COUNT(*) FILTER (WHERE c.source_record_number IS NULL OR c.canonical_record<>1),
      'start_null_flag_mismatch', COUNT(*) FILTER (WHERE (t.start_utc IS NULL) <> (t.issue_unresolved_start=1)),
      'end_null_flag_mismatch', COUNT(*) FILTER (WHERE (t.end_utc IS NULL) <> (t.issue_unresolved_end=1)),
      'month_mismatch', COUNT(*) FILTER (WHERE t.recorded_pacific_start_month IS DISTINCT FROM
                 to_char(t.start_utc AT TIME ZONE 'America/Los_Angeles','YYYY-MM')),
      'source_hash_mismatch', COUNT(*) FILTER (WHERE t.source_sha256 <> 'e65f5f5d3861cdd6bf3da2de97aabe590d7708e001db1532202eec52081ba82c'),
      'unresolved_starts', COUNT(*) FILTER (WHERE t.start_utc IS NULL),
      'unresolved_ends', COUNT(*) FILTER (WHERE t.end_utc IS NULL)
    ) AS obj
    FROM chargeflow_pa05.analytical_staging t
    LEFT JOIN chargeflow_pa05.analytical_staging c
      ON (t.source_sha256,t.canonical_source_record_number)=(c.source_sha256,c.source_record_number)
), numeric_nulls AS (
    SELECT jsonb_build_object(
      'station_latitude', COUNT(*) FILTER (WHERE t.station_latitude IS NULL),
      'station_longitude', COUNT(*) FILTER (WHERE t.station_longitude IS NULL),
      'reported_total_seconds', COUNT(*) FILTER (WHERE t.reported_total_seconds IS NULL),
      'reported_charging_seconds', COUNT(*) FILTER (WHERE t.reported_charging_seconds IS NULL),
      'timestamp_elapsed_seconds', COUNT(*) FILTER (WHERE t.timestamp_elapsed_seconds IS NULL),
      'timestamp_total_absolute_difference_seconds', COUNT(*) FILTER (WHERE t.timestamp_total_absolute_difference_seconds IS NULL),
      'energy_kwh', COUNT(*) FILTER (WHERE t.energy_kwh IS NULL),
      'fee', COUNT(*) FILTER (WHERE t.fee IS NULL),
      'ghg_savings_kg', COUNT(*) FILTER (WHERE t.ghg_savings_kg IS NULL),
      'gasoline_savings_gallons', COUNT(*) FILTER (WHERE t.gasoline_savings_gallons IS NULL)
    ) AS obj FROM chargeflow_pa05.analytical_staging t
), schema_fields AS (
    SELECT jsonb_agg(jsonb_build_object('field',column_name,'type',data_type,'nullable',is_nullable,
               'numeric_precision',numeric_precision,'numeric_scale',numeric_scale) ORDER BY ordinal_position) AS obj
    FROM information_schema.columns WHERE table_schema='chargeflow_pa05' AND table_name='analytical_staging'
), pk_fields AS (
    SELECT jsonb_agg(k.column_name ORDER BY k.ordinal_position) AS obj
    FROM information_schema.table_constraints c
    JOIN information_schema.key_column_usage k USING (constraint_catalog,constraint_schema,constraint_name,table_catalog,table_schema,table_name)
    WHERE c.table_schema='chargeflow_pa05' AND c.table_name='analytical_staging' AND c.constraint_type='PRIMARY KEY'
)
SELECT jsonb_build_object(
    'table_checks',(SELECT obj FROM table_checks),
    'global_counts',(SELECT jsonb_object_agg(metric,jsonb_build_object('raw',raw,'eligible',eligible,'excluded',excluded)) FROM global_counts),
    'annual_counts',(SELECT jsonb_object_agg(year,metrics) FROM year_objects),
    'numeric_nulls',(SELECT obj FROM numeric_nulls),
    'schema',(SELECT obj FROM schema_fields),
    'primary_key_fields',(SELECT obj FROM pk_fields),
    'private_views',(SELECT jsonb_agg(table_name ORDER BY table_name) FROM information_schema.views WHERE table_schema='chargeflow_pa05')
);
