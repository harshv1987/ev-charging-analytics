-- CR-01-PA-05 PROPOSED ONLY; execute only in a newly created dedicated database.
CREATE SCHEMA chargeflow_pa05;
CREATE TABLE chargeflow_pa05.analytical_staging (
    source_sha256 TEXT NOT NULL,
    source_record_number BIGINT NOT NULL,
    canonical_source_record_number BIGINT NOT NULL,
    recorded_site_key TEXT,
    recorded_hardware_key TEXT,
    recorded_port_key TEXT,
    station_name TEXT NOT NULL,
    station_address TEXT NOT NULL,
    station_city TEXT NOT NULL,
    station_state TEXT NOT NULL,
    station_postal_code TEXT NOT NULL,
    station_country TEXT NOT NULL,
    port_number TEXT NOT NULL,
    port_type TEXT NOT NULL,
    plug_type TEXT NOT NULL,
    station_latitude NUMERIC,
    station_longitude NUMERIC,
    start_date_raw TEXT NOT NULL,
    start_zone_raw TEXT NOT NULL,
    end_date_raw TEXT NOT NULL,
    end_zone_raw TEXT NOT NULL,
    reported_total_raw TEXT NOT NULL,
    reported_charging_raw TEXT NOT NULL,
    start_utc TIMESTAMPTZ,
    end_utc TIMESTAMPTZ,
    recorded_pacific_start_month TEXT,
    reported_total_seconds NUMERIC,
    reported_charging_seconds NUMERIC,
    timestamp_elapsed_seconds NUMERIC,
    timestamp_total_absolute_difference_seconds NUMERIC,
    energy_kwh NUMERIC,
    fee NUMERIC,
    ghg_savings_kg NUMERIC,
    gasoline_savings_gallons NUMERIC,
    currency TEXT NOT NULL,
    canonical_record SMALLINT NOT NULL CHECK (canonical_record IN (0,1)),
    analytic_base SMALLINT NOT NULL CHECK (analytic_base IN (0,1)),
    issue_exact_duplicate_group_member SMALLINT NOT NULL CHECK (issue_exact_duplicate_group_member IN (0,1)),
    issue_exact_duplicate_extra SMALLINT NOT NULL CHECK (issue_exact_duplicate_extra IN (0,1)),
    issue_repeated_bare_event_id SMALLINT NOT NULL CHECK (issue_repeated_bare_event_id IN (0,1)),
    issue_canonical_composite_conflict SMALLINT NOT NULL CHECK (issue_canonical_composite_conflict IN (0,1)),
    issue_canonical_repeated_interval_conflict SMALLINT NOT NULL CHECK (issue_canonical_repeated_interval_conflict IN (0,1)),
    issue_missing_event_id SMALLINT NOT NULL CHECK (issue_missing_event_id IN (0,1)),
    issue_unresolved_start SMALLINT NOT NULL CHECK (issue_unresolved_start IN (0,1)),
    issue_unresolved_end SMALLINT NOT NULL CHECK (issue_unresolved_end IN (0,1)),
    issue_numeric_like_unresolved_end SMALLINT NOT NULL CHECK (issue_numeric_like_unresolved_end IN (0,1)),
    issue_start_zone_conflict SMALLINT NOT NULL CHECK (issue_start_zone_conflict IN (0,1)),
    issue_end_zone_conflict SMALLINT NOT NULL CHECK (issue_end_zone_conflict IN (0,1)),
    issue_unknown_start_zone SMALLINT NOT NULL CHECK (issue_unknown_start_zone IN (0,1)),
    issue_unknown_end_zone SMALLINT NOT NULL CHECK (issue_unknown_end_zone IN (0,1)),
    issue_nonpositive_elapsed SMALLINT NOT NULL CHECK (issue_nonpositive_elapsed IN (0,1)),
    issue_invalid_total_duration SMALLINT NOT NULL CHECK (issue_invalid_total_duration IN (0,1)),
    issue_invalid_charging_duration SMALLINT NOT NULL CHECK (issue_invalid_charging_duration IN (0,1)),
    issue_charging_exceeds_total SMALLINT NOT NULL CHECK (issue_charging_exceeds_total IN (0,1)),
    issue_duration_difference_gt60 SMALLINT NOT NULL CHECK (issue_duration_difference_gt60 IN (0,1)),
    issue_duration_difference_gt120 SMALLINT NOT NULL CHECK (issue_duration_difference_gt120 IN (0,1)),
    issue_missing_site SMALLINT NOT NULL CHECK (issue_missing_site IN (0,1)),
    issue_invalid_hardware SMALLINT NOT NULL CHECK (issue_invalid_hardware IN (0,1)),
    issue_missing_connector SMALLINT NOT NULL CHECK (issue_missing_connector IN (0,1)),
    issue_missing_station_label SMALLINT NOT NULL CHECK (issue_missing_station_label IN (0,1)),
    issue_invalid_coordinates SMALLINT NOT NULL CHECK (issue_invalid_coordinates IN (0,1)),
    issue_blank_evse_id SMALLINT NOT NULL CHECK (issue_blank_evse_id IN (0,1)),
    issue_blank_system_serial SMALLINT NOT NULL CHECK (issue_blank_system_serial IN (0,1)),
    issue_invalid_energy SMALLINT NOT NULL CHECK (issue_invalid_energy IN (0,1)),
    issue_zero_energy SMALLINT NOT NULL CHECK (issue_zero_energy IN (0,1)),
    issue_invalid_or_negative_fee SMALLINT NOT NULL CHECK (issue_invalid_or_negative_fee IN (0,1)),
    issue_missing_currency SMALLINT NOT NULL CHECK (issue_missing_currency IN (0,1)),
    issue_invalid_reported_ghg SMALLINT NOT NULL CHECK (issue_invalid_reported_ghg IN (0,1)),
    issue_invalid_reported_gasoline SMALLINT NOT NULL CHECK (issue_invalid_reported_gasoline IN (0,1)),
    eligible_descriptive_month SMALLINT NOT NULL CHECK (eligible_descriptive_month IN (0,1)),
    eligible_descriptive_location SMALLINT NOT NULL CHECK (eligible_descriptive_location IN (0,1)),
    eligible_energy SMALLINT NOT NULL CHECK (eligible_energy IN (0,1)),
    eligible_reported_duration SMALLINT NOT NULL CHECK (eligible_reported_duration IN (0,1)),
    eligible_timestamp_duration SMALLINT NOT NULL CHECK (eligible_timestamp_duration IN (0,1)),
    eligible_fee_by_currency SMALLINT NOT NULL CHECK (eligible_fee_by_currency IN (0,1)),
    eligible_reported_ghg SMALLINT NOT NULL CHECK (eligible_reported_ghg IN (0,1)),
    eligible_reported_gasoline SMALLINT NOT NULL CHECK (eligible_reported_gasoline IN (0,1)),
    eligible_gap_record_prerequisite SMALLINT NOT NULL CHECK (eligible_gap_record_prerequisite IN (0,1)),
    eligible_energy_by_location SMALLINT NOT NULL CHECK (eligible_energy_by_location IN (0,1)),
    eligible_reported_total_duration SMALLINT NOT NULL CHECK (eligible_reported_total_duration IN (0,1)),
    eligible_active_charging_duration SMALLINT NOT NULL CHECK (eligible_active_charging_duration IN (0,1)),
    CONSTRAINT analytical_staging_pk PRIMARY KEY (source_sha256, source_record_number),
    CONSTRAINT source_hash_format CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT positive_lineage CHECK (source_record_number >= 2 AND canonical_source_record_number >= 2 AND canonical_source_record_number <= source_record_number),
    CONSTRAINT canonical_self_reference CHECK ((canonical_record = 1) = (canonical_source_record_number = source_record_number)),
    CONSTRAINT canonical_lineage_fk FOREIGN KEY (source_sha256, canonical_source_record_number)
        REFERENCES chargeflow_pa05.analytical_staging (source_sha256, source_record_number) DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT base_flag_consistency CHECK ((analytic_base = 1) = (canonical_record = 1 AND issue_canonical_composite_conflict = 0 AND issue_canonical_repeated_interval_conflict = 0)),
    CONSTRAINT eligible_only_on_base CHECK (analytic_base = 1 OR (eligible_descriptive_month = 0 AND eligible_descriptive_location = 0 AND eligible_energy = 0 AND eligible_reported_duration = 0 AND eligible_timestamp_duration = 0 AND eligible_fee_by_currency = 0 AND eligible_reported_ghg = 0 AND eligible_reported_gasoline = 0 AND eligible_gap_record_prerequisite = 0 AND eligible_energy_by_location = 0 AND eligible_reported_total_duration = 0 AND eligible_active_charging_duration = 0))
);
-- No positivity, coordinate range or interval-validity checks that reject preserved invalid rows.
-- Views are definitions only; no business exploration is executed at this gate.
CREATE VIEW chargeflow_pa05.v_monthly_recorded_starts AS
SELECT recorded_pacific_start_month, COUNT(*) AS recorded_start_count
FROM chargeflow_pa05.analytical_staging WHERE eligible_descriptive_month = 1
GROUP BY recorded_pacific_start_month;
CREATE VIEW chargeflow_pa05.v_monthly_recorded_energy AS
SELECT recorded_pacific_start_month, COUNT(*) AS energy_eligible_records, SUM(energy_kwh) AS recorded_energy_kwh
FROM chargeflow_pa05.analytical_staging WHERE eligible_energy = 1 GROUP BY recorded_pacific_start_month;
CREATE VIEW chargeflow_pa05.v_site_recorded_energy AS
SELECT recorded_site_key, station_address, station_city, station_state, station_postal_code, station_country,
       COUNT(*) AS energy_eligible_records, SUM(energy_kwh) AS recorded_energy_kwh
FROM chargeflow_pa05.analytical_staging WHERE eligible_energy_by_location = 1
GROUP BY recorded_site_key, station_address, station_city, station_state, station_postal_code, station_country;
REVOKE ALL ON SCHEMA chargeflow_pa05 FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA chargeflow_pa05 FROM PUBLIC;
