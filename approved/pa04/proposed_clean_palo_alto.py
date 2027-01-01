"""CR-01-PA-04 PROPOSAL ONLY. Do not execute before explicit approval.
Private analytical staging CSV, metric masks, reconciliation, dictionary, tests.
No row deletion, gap evaluation, replay, SQL, dashboard, publication or synthesis.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

SOURCE = "e65f5f5d3861cdd6bf3da2de97aabe590d7708e001db1532202eec52081ba82c"
HELPER = "a87ab9c01be2a3644539a74e07b7842d34433f0238ca3bf1fa52d527ba6c6508"
PROVENANCE = "7cd96e32be3f94af97131b41678c881bd83041d4ea860d4674b33ada199066db"
PA03 = "054376a6bb440a04ef0e97e8d516a261191ed081ac7bf516d576d807848f7b78"
ROW_COUNT, COLUMN_COUNT, BYTE_COUNT = 259415, 33, 85445823


class ReviewStop(Exception):
    def __init__(self, reason):
        self.reason = reason


def require(ok, reason):
    if not ok:
        raise ReviewStop(reason)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def count(mask):
    return int(mask.sum())


def read_inputs(raw, helper, provenance, evidence):
    """Validate provenance and reproduce exact source structure before parsing."""
    require(sha(raw) == SOURCE and raw.stat().st_size == BYTE_COUNT, "RAW_VERSION_MISMATCH")
    require(sha(helper) == HELPER, "HELPER_HASH_MISMATCH")
    require(sha(provenance) == PROVENANCE, "PROVENANCE_HASH_MISMATCH")
    require(sha(evidence) == PA03, "PA03_HASH_MISMATCH")
    manifest = json.loads(provenance.read_text())
    baseline = json.loads(evidence.read_text())
    require(baseline["sha256_before"] == baseline["sha256_after"] == SOURCE,
            "PA03_SOURCE_MISMATCH")
    with raw.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f, strict=True)
        header = next(r)
        widths = Counter(map(len, r))
    require(header == manifest["header_names"] and len(header) == COLUMN_COUNT
            and widths == {COLUMN_COUNT: ROW_COUNT}, "RAW_SCHEMA_MISMATCH")
    # Import only helpers from the accepted PA-02 script, not run() or main().
    spec = importlib.util.spec_from_file_location("reviewed_pa02", helper)
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    d = pd.read_csv(raw, encoding="utf-8-sig", dtype=str, keep_default_na=False,
                    na_filter=False, skip_blank_lines=False, low_memory=False)
    require(len(d) == ROW_COUNT and list(d.columns) == header, "RAW_PARSER_MISMATCH")
    return h, d, baseline


def canonical_lineage(raw, exact_group):
    """First logical record in each exact full-token group, before dropping PII.
    Nonduplicates reference themselves; no driver hashes or driver values exported.
    """
    refs = pd.Series(raw.index + 2, index=raw.index, dtype="int64")
    first = {}
    for i, row in raw.loc[exact_group].iterrows():
        refs.at[i] = first.setdefault(tuple(row), int(i + 2))
    return refs


def pseudonym(frame, cols, valid, prefix, h):
    """Use the accepted equipment/site token algorithm on exact strings only."""
    tuples = list(frame.loc[valid, cols].itertuples(index=False, name=None))
    lookup = {t: prefix + h.token(t) for t in set(tuples)}
    out = pd.Series("", index=frame.index, dtype=object)
    out.loc[valid] = [lookup[t] for t in tuples]
    require(len(set(lookup.values())) == len(lookup), "PSEUDONYM_COLLISION")
    return out


def recon(cohort, masks):
    n = count(cohort)
    return {k: {"raw": n, "eligible": count(cohort & v),
                "excluded": n-count(cohort & v)} for k, v in masks.items()}


def run(raw, helper, provenance, evidence, output):
    require(not output.exists(), "OUTPUT_DIRECTORY_ALREADY_EXISTS")
    h, d, baseline = read_inputs(raw, helper, provenance, evidence)
    checks = ["input_hashes_size_ordered_header_width_and_parser"]
    # Full raw-token equality is calculated privately before projection.
    logical = pd.Series(d.index + 2, index=d.index, dtype="int64")
    exact_group = d.duplicated(keep=False)
    exact_extra = d.duplicated(keep="first")
    canonical = ~exact_extra
    canonical_ref = canonical_lineage(d, exact_group)
    require(canonical_ref.eq(logical).equals(canonical), "CANONICAL_REFERENCE_MISMATCH")
    require(canonical_ref.loc[canonical].is_unique, "CANONICAL_REFERENCE_NOT_UNIQUE")
    for i in d.index[exact_group]:
        ref = int(canonical_ref.at[i]) - 2
        require(canonical.at[ref] and tuple(d.loc[i]) == tuple(d.loc[ref]),
                "CANONICAL_REFERENCE_NOT_IDENTICAL")
    checks.append("one_first_source_record_per_exact_group")
    # Drop personal fields immediately after equality; only explicit allowlisted
    # fields go to the final analytical CSV. No raw driver values or hashes.
    d = d.drop(columns=["User ID", "Driver Postal Code"])

    # Strict parsed views match PA-03; original timestamp strings remain intact.
    s, sz, _ = h.utc_parse(d["Start Date"], d["Start Time Zone"])
    e, ez, _ = h.utc_parse(d["End Date"], d["End Time Zone"])
    td = h.duration(d["Total Duration (hh:mm:ss)"])
    cd = h.duration(d["Charging Time (hh:mm:ss)"])
    elapsed = (e-s).dt.total_seconds()
    diff = (elapsed-td).abs()
    hw, cls = h.HARDWARE, h.CLASS
    site_ok = h.nonblank(d, h.SITE)
    hw_ok = h.nonblank(d, hw) & d["Port Number"].str.fullmatch(r"[1-9][0-9]*")
    class_ok = h.nonblank(d, cls)
    name_ok = h.nonblank(d, ["Station Name"])
    event_ok = h.nonblank(d, ["Plug In Event Id"])
    composite_keys = hw + ["Plug In Event Id"]
    interval_keys = pd.DataFrame({"mac":d[hw[0]],"port":d[hw[1]],"start":s,"end":e})
    resolved_interval = hw_ok & s.notna() & e.notna()

    # Original PA-03 duplicate masks, for independent count reproduction only.
    composite_old = event_ok & hw_ok & d.duplicated(composite_keys, keep=False)
    interval_old = resolved_interval & interval_keys.duplicated(keep=False)
    repeated_event = event_ok & d.duplicated(["Plug In Event Id"], keep=False)
    base_old = ~exact_group & ~composite_old & ~interval_old
    prior_issues = baseline["historical_issue_counts"]
    for k,v in {"exact_duplicate_group":exact_group,"exact_duplicate_extra":exact_extra,
                "repeated_composite_members":composite_old,"repeated_resolved_interval_members":interval_old,
                "repeated_event_id_members":repeated_event}.items():
        require(count(v) == prior_issues[k], "PA03_DUPLICATE_DIAGNOSTIC_MISMATCH")
    checks.append("PA03_duplicate_group_diagnostics_reproduced")

    # Revised rule: recompute conflicts on canonical records, preserving the
    # original index; do not deduplicate by event ID or arbitrarily resolve
    # nonidentical records in a repeated composite/resolved interval group.
    composite_new = (d.loc[canonical].duplicated(composite_keys, keep=False)
                     .reindex(d.index, fill_value=False) & event_ok & hw_ok)
    interval_new = (interval_keys.loc[canonical].duplicated(keep=False)
                    .reindex(d.index, fill_value=False) & resolved_interval)
    base_new = canonical & ~composite_new & ~interval_new
    require(not count((composite_new | interval_new) & ~canonical),
            "NONCANONICAL_CONFLICT_MEMBER")
    require(not count(composite_new & ~composite_old) and not count(interval_new & ~interval_old),
            "NEW_CONFLICT_NOT_SUBSET_OF_OLD")
    require(not count(base_old & ~base_new), "OLD_BASE_LOST")
    checks.append("conflicts_recomputed_only_on_canonical_records")

    energy = pd.to_numeric(d["Energy (kWh)"], errors="coerce")
    fee = pd.to_numeric(d["Fee"], errors="coerce")
    ghg = pd.to_numeric(d["GHG Savings (kg)"], errors="coerce")
    gas = pd.to_numeric(d["Gasoline Savings (gallons)"], errors="coerce")
    lat = pd.to_numeric(d["Latitude"], errors="coerce")
    lon = pd.to_numeric(d["Longitude"], errors="coerce")
    coord_ok = h.finite(lat) & h.finite(lon) & lat.between(-90,90) & lon.between(-180,180)
    start_ok = s.notna() & ~sz
    interval_ok = start_ok & e.notna() & ~ez & elapsed.gt(0)
    stated_ok = td.gt(0) & cd.ge(0) & cd.le(td)
    consistent = interval_ok & stated_ok & diff.le(60)
    currency_ok = h.nonblank(d, ["Currency"])
    energy_ok = h.finite(energy) & energy.ge(0)
    fee_ok = h.finite(fee) & fee.ge(0)
    ghg_ok = h.finite(ghg) & ghg.ge(0)
    gas_ok = h.finite(gas) & gas.ge(0)

    def masks(base):
        """Same metric predicates as PA-03; only duplicate/conflict base changes."""
        desc = base & start_ok
        location = desc & site_ok & name_ok
        prerequisites = base & event_ok & consistent & site_ok & hw_ok & class_ok & name_ok & coord_ok
        return {
            "descriptive_month": desc,
            "descriptive_location": location,
            "energy": desc & energy_ok,
            "reported_duration": desc & stated_ok,
            "timestamp_duration": desc & consistent,
            "fee_by_currency": desc & fee_ok & currency_ok,
            "reported_ghg": desc & ghg_ok,
            "reported_gasoline": desc & gas_ok,
            "gap_record_prerequisite": prerequisites,
            # Reproduced solely for comparison with the prior PA-03 diagnostic.
            "replay_record_prerequisite": prerequisites,
            "energy_by_location": desc & energy_ok & location,
        }

    old, revised = masks(base_old), masks(base_new)
    all_rows = pd.Series(True, index=d.index)
    year = s.dt.tz_convert(h.ZONE).dt.year.astype("Int64").astype(str)
    cohorts = {"ALL": all_rows}
    cohorts.update({str(y): year.eq(y) for y in sorted(year.unique())})
    old_counts = recon(all_rows, old)
    old_years = {y: recon(c, old) for y,c in cohorts.items() if y != "ALL"}
    require(old_counts == baseline["historical_rule_coverage"], "PA03_GLOBAL_MASK_MISMATCH")
    require(old_years == baseline["historical_rule_coverage_by_recorded_pacific_start_year"],
            "PA03_YEAR_MASK_MISMATCH")
    checks.append("PA03_all_11_masks_reproduced_globally_and_by_year")
    for k, v in old.items():
        require(not count(v & ~revised[k]), "PRIOR_ELIGIBLE_RECORD_LOST")
    checks.append("revised_duplicate_policy_never_loses_prior_eligible_rows")

    # Do not expose or use a replay eligibility column in analytical output.
    current = {k:v for k,v in revised.items() if k != "replay_record_prerequisite"}
    # Both distinct duration variables use same conservative reported-pair
    # consistency rule. Their values remain separate; no idle time inferred.
    current["reported_total_duration"] = current["reported_duration"]
    current["active_charging_duration"] = current["reported_duration"]
    previous = {k:v for k,v in old.items() if k != "replay_record_prerequisite"}
    previous["reported_total_duration"] = old["reported_duration"]
    previous["active_charging_duration"] = old["reported_duration"]
    issues = {
        "exact_duplicate_group_member": exact_group,
        "exact_duplicate_extra": exact_extra,
        "repeated_bare_event_id": repeated_event,
        "canonical_composite_conflict": composite_new,
        "canonical_repeated_interval_conflict": interval_new,
        "missing_event_id": ~event_ok,
        "unresolved_start": s.isna(), "unresolved_end": e.isna(),
        "numeric_like_unresolved_end": d["End Date"].str.fullmatch(r"[+-]?\d+(?:\.\d+)?") & e.isna(),
        "start_zone_conflict": sz, "end_zone_conflict": ez,
        "unknown_start_zone": ~d["Start Time Zone"].isin(["PST","PDT","UTC"]),
        "unknown_end_zone": ~d["End Time Zone"].isin(["PST","PDT","UTC"]),
        "nonpositive_elapsed": elapsed.le(0),
        "invalid_total_duration": td.isna() | td.le(0),
        "invalid_charging_duration": cd.isna() | cd.lt(0),
        "charging_exceeds_total": cd.gt(td),
        "duration_difference_gt60": diff.gt(60), "duration_difference_gt120": diff.gt(120),
        "missing_site": ~site_ok, "invalid_hardware": ~hw_ok,
        "missing_connector": ~class_ok, "missing_station_label": ~name_ok,
        "invalid_coordinates": ~coord_ok,
        "blank_evse_id": ~h.nonblank(d, ["EVSE ID"]), "blank_system_serial": ~h.nonblank(d, ["System S/N"]),
        "invalid_energy": ~energy_ok, "zero_energy": energy.eq(0),
        "invalid_or_negative_fee": ~fee_ok, "missing_currency": ~currency_ok,
        "invalid_reported_ghg": ~ghg_ok, "invalid_reported_gasoline": ~gas_ok,
    }

    coverage_rows = []
    for period, cohort in cohorts.items():
        n = count(cohort)
        for metric, eligible in current.items():
            prior = previous[metric]
            ex = ~eligible
            # Four disjoint, prioritised exclusion buckets. Issue flags can overlap.
            buckets = {
                "excluded_noncanonical": count(cohort & ~canonical),
                "excluded_composite_conflict": count(cohort & canonical & composite_new),
                "excluded_interval_conflict_only": count(cohort & canonical & ~composite_new & interval_new),
                "excluded_other_metric_conditions": count(cohort & base_new & ex),
            }
            elig, excluded = count(cohort & eligible), count(cohort & ex)
            require(n == elig + excluded and sum(buckets.values()) == excluded,
                    "METRIC_RECONCILIATION_FAILED")
            gained = count(cohort & eligible & ~prior)
            lost = count(cohort & prior & ~eligible)
            require(elig-count(cohort & prior) == gained-lost, "METRIC_TRANSITION_MISMATCH")
            coverage_rows.append({"period":period, "metric":metric, "raw":n,
                "eligible":elig, "excluded":excluded,
                "eligible_fraction":elig/n if n else None,
                "pa03_reference_eligible":count(cohort & prior),
                "pa03_reference_excluded":count(cohort & ~prior),
                "newly_eligible":gained, "newly_excluded":lost,
                "delta_eligible":gained-lost, **buckets})
    coverage = pd.DataFrame(coverage_rows)
    for metric in current:
        total = coverage.loc[(coverage.period=="ALL") & (coverage.metric==metric)].iloc[0]
        years = coverage.loc[(coverage.period!="ALL") & (coverage.metric==metric)]
        for col in ("raw","eligible","excluded","pa03_reference_eligible","pa03_reference_excluded",
                    "newly_eligible","newly_excluded","delta_eligible","excluded_noncanonical",
                    "excluded_composite_conflict","excluded_interval_conflict_only","excluded_other_metric_conditions"):
            require(int(years[col].sum()) == int(total[col]), "YEAR_RECONCILIATION_FAILED")
    checks.append("all_metric_counts_and_disjoint_exclusion_reasons_reconcile_by_year")

    # Construct an explicit allowlist of analytical fields with a per-column dictionary.
    fields, dictionary = {}, []
    def add(name, values, typ, origin, definition):
        require(name not in fields, "DUPLICATE_OUTPUT_FIELD")
        fields[name] = values
        dictionary.append({"field":name,"logical_type":typ,"source_or_derivation":origin,
                           "definition_and_usage":definition})
    def flag(name, mask, definition):
        add(name, mask.astype("int8"), "0/1 integer", "derived diagnostic", definition)
    def num(values):
        return values.where(h.finite(values))

    add("source_sha256", SOURCE, "string", "original raw file", "Immutable source hash; private lineage")
    add("source_record_number", logical, "integer", "CSV logical record number", "Header=1; first data record=2; private lineage")
    add("canonical_source_record_number", canonical_ref, "integer", "first full-token identical source row", "Self for nonduplicate/first; otherwise canonical row reference")
    add("recorded_site_key", pseudonym(d,h.SITE,site_ok,"SITE-",h), "string", "exact recorded site tuple hash", "Observed location; not queue or capacity")
    add("recorded_hardware_key", pseudonym(d,hw[:1],h.nonblank(d,hw[:1]),"HW-",h), "string", "recorded MAC pseudonym", "Equipment identifier, not physical asset proof")
    add("recorded_port_key", pseudonym(d,hw,hw_ok,"PORT-",h), "string", "recorded MAC and port pseudonym", "Observed key; group with recorded_site_key, not physical charger")
    for name, col in (("station_name","Station Name"),("station_address","Address 1"),
                      ("station_city","City"),("station_state","State/Province"),
                      ("station_postal_code","Postal Code"),("station_country","Country"),
                      ("port_number","Port Number"),("port_type","Port Type"),("plug_type","Plug Type")):
        add(name,d[col],"string",col,"Exact reported station/port metadata; no inferred identity")
    add("station_latitude",num(lat),"decimal degrees","Latitude","Recorded station coordinate, not driver coordinate")
    add("station_longitude",num(lon),"decimal degrees","Longitude","Recorded station coordinate, not driver coordinate")
    for name,col in (("start_date_raw","Start Date"),("start_zone_raw","Start Time Zone"),
                     ("end_date_raw","End Date"),("end_zone_raw","End Time Zone"),
                     ("reported_total_raw","Total Duration (hh:mm:ss)"),("reported_charging_raw","Charging Time (hh:mm:ss)")):
        add(name,d[col],"string",col,"Exact source token; no repair")
    add("start_utc",s.dt.strftime("%Y-%m-%dT%H:%M:%SZ").fillna(""),"UTC ISO-8601 string","strict parsed recorded start","Empty if unresolved; check zone/eligibility flags. Not actual arrival")
    add("end_utc",e.dt.strftime("%Y-%m-%dT%H:%M:%SZ").fillna(""),"UTC ISO-8601 string","strict parsed recorded end","Empty if unresolved; not confirmed unplug or availability")
    add("recorded_pacific_start_month",s.dt.tz_convert(h.ZONE).dt.strftime("%Y-%m").fillna(""),"YYYY-MM string","parsed start in America/Los_Angeles","Use only with descriptive-month eligibility")
    add("reported_total_seconds",num(td),"seconds","strict reported total duration","Use eligible_reported_total_duration; not confirmed occupancy")
    add("reported_charging_seconds",num(cd),"seconds","strict reported charging duration","Use eligible_active_charging_duration; no post-completion idle inference")
    add("timestamp_elapsed_seconds",num(elapsed),"seconds","recorded end UTC minus start UTC","Use eligible_timestamp_duration; no imputation")
    add("timestamp_total_absolute_difference_seconds",num(diff),"seconds","absolute difference of elapsed and reported total","Diagnostic only, screening difference")
    for name,val,col,meaning in (
        ("energy_kwh",energy,"Energy (kWh)","Reported energy; use eligible_energy"),
        ("fee",fee,"Fee","Recorded fee; use eligible_fee_by_currency; no conversion"),
        ("ghg_savings_kg",ghg,"GHG Savings (kg)","Source-reported savings; not independently measured"),
        ("gasoline_savings_gallons",gas,"Gasoline Savings (gallons)","Source-reported savings; not independently measured")):
        add(name,num(val),"decimal",col,meaning)
    add("currency",d["Currency"],"string","Currency","Exact source currency; group fees separately")
    flag("canonical_record",canonical,"One lowest logical row per exact full-token group; nonduplicates canonical")
    flag("analytic_base",base_new,"Canonical and free of unresolved composite/interval conflicts")
    for k,v in issues.items():
        flag("issue_"+k,v,"Diagnostic: "+k.replace("_"," ")+"; flags may overlap, not deletion")
    for k,v in current.items():
        meaning = "Metric-specific eligibility: "+k.replace("_"," ")+"; 1 eligible, 0 excluded"
        if k == "gap_record_prerequisite":
            meaning += "; row prerequisite only; no pair/gap/replay approval"
        flag("eligible_"+k,v,meaning)

    table = pd.DataFrame(fields, index=d.index)
    require(len(table) == ROW_COUNT and table.source_record_number.is_unique
            and table.source_record_number.eq(logical).all(), "OUTPUT_LINEAGE_MISMATCH")
    require(table.canonical_source_record_number.le(table.source_record_number).all(),
            "CANONICAL_ORDER_MISMATCH")
    require(table.canonical_record.eq(table.source_record_number.eq(table.canonical_source_record_number).astype("int8")).all(),
            "CANONICAL_ROW_MISMATCH")
    require(not count((~canonical) & pd.DataFrame(current).any(axis=1)),
            "NONCANONICAL_ROW_ELIGIBLE")
    require(not count((composite_new | interval_new) & pd.DataFrame(current).any(axis=1)),
            "CONFLICT_ROW_ELIGIBLE")
    require(table.start_date_raw.equals(d["Start Date"]) and table.end_date_raw.equals(d["End Date"])
            and table.loc[s.isna(),"start_utc"].eq("").all()
            and table.loc[e.isna(),"end_utc"].eq("").all(), "TIMESTAMPS_CHANGED_OR_IMPUTED")
    require(table.loc[current["reported_duration"],"reported_charging_seconds"].le(
            table.loc[current["reported_duration"],"reported_total_seconds"]).all(),
            "REPORTED_DURATION_METRIC_INVALID")
    require(table.loc[current["timestamp_duration"],"timestamp_elapsed_seconds"].gt(0).all()
            and table.loc[current["timestamp_duration"],"timestamp_total_absolute_difference_seconds"].le(60).all(),
            "TIMESTAMP_DURATION_METRIC_INVALID")
    require(table.loc[current["energy"],"energy_kwh"].ge(0).all(), "ENERGY_METRIC_INVALID")
    dictionary_frame = pd.DataFrame(dictionary)
    require(list(table.columns) == dictionary_frame.field.tolist(), "DICTIONARY_COVERAGE_MISMATCH")
    require(not ({"User ID","Driver Postal Code","County","MAC Address","EVSE ID","System S/N",
                  "Plug In Event Id"} & set(table.columns)), "FORBIDDEN_OUTPUT_FIELD")
    require(not any("replay" in col for col in table.columns), "REPLAY_FIELD_NOT_ALLOWED")
    checks.extend(["lineage_and_canonical_integrity","no_conflicted_or_noncanonical_eligible_rows",
                   "raw_timestamp_preservation_no_imputation","numeric_metric_invariants",
                   "privacy_allowlist_and_dictionary_coverage_no_replay_field"])

    # Only now create a new private output folder. No input path is overwritten.
    output.mkdir(mode=0o700, parents=False, exist_ok=False)
    csv_path = output/"analytical_records_PRIVATE.csv"
    table.to_csv(csv_path, index=False, encoding="utf-8", na_rep="")
    dictionary_frame.to_csv(output/"data_dictionary.csv", index=False, encoding="utf-8")
    coverage.to_csv(output/"metric_exclusion_counts.csv", index=False, encoding="utf-8")
    # Actual-data roundtrip: verify every lineage, raw timestamp token, flag and
    # canonical reference in chunks; no fabricated test fixtures.
    compare_cols = ["source_sha256","source_record_number","canonical_source_record_number",
                    "start_date_raw","start_zone_raw","end_date_raw","end_zone_raw",
                    "reported_total_raw","reported_charging_raw","start_utc","end_utc",
                    "recorded_site_key","recorded_hardware_key","recorded_port_key"]
    compare_cols += [c for c in table.columns if c.startswith(("eligible_","issue_"))]
    compare_cols += ["canonical_record","analytic_base"]
    offset = 0
    for chunk in pd.read_csv(csv_path, dtype=str, keep_default_na=False,
                             na_filter=False, chunksize=20000):
        require(list(chunk.columns) == list(table.columns), "CSV_ROUNDTRIP_SCHEMA_MISMATCH")
        expected = table.iloc[offset:offset+len(chunk)][compare_cols].astype(str)
        require(chunk[compare_cols].reset_index(drop=True).equals(expected.reset_index(drop=True)),
                "CSV_ROUNDTRIP_LINEAGE_TIMESTAMP_FLAG_MISMATCH")
        offset += len(chunk)
    require(offset == ROW_COUNT, "CSV_ROUNDTRIP_ROW_COUNT_MISMATCH")
    checks.append("actual_data_CSV_roundtrip_lineage_raw_timestamps_and_all_flags")
    require(sha(raw) == SOURCE and raw.stat().st_size == BYTE_COUNT, "RAW_POSTCHECK_MISMATCH")
    checks.append("original_raw_SHA256_and_size_unchanged_after_processing")

    def metric_records(frame):
        return json.loads(frame.to_json(orient="records"))
    report = {
        "action":"CR-01-PA-04","status":"CLEANING_OUTPUT_PENDING_INDEPENDENT_REVIEW",
        "source_sha256_before":SOURCE,"source_sha256_after":SOURCE,"source_bytes":BYTE_COUNT,
        "raw_rows":ROW_COUNT,"raw_columns":COLUMN_COUNT,"private_analytical_rows":len(table),
        "analytical_columns":len(table.columns),
        "lineage":"source_sha256 + source_record_number; lowest identical raw logical row canonical",
        "canonical_counts":{
            "exact_group_members":count(exact_group),"exact_extra_noncanonical":count(exact_extra),
            "canonical_rows":count(canonical),"old_composite_members":count(composite_old),
            "new_canonical_composite_conflict_members":count(composite_new),
            "old_interval_members":count(interval_old),
            "new_canonical_interval_conflict_members":count(interval_new),
            "old_group_exclusion_union":count(~base_old),
            "new_group_exclusion_union":count(~base_new),
            "old_base_eligible":count(base_old),"new_base_eligible":count(base_new),
            "canonical_conflict_union":count(composite_new | interval_new),
            "both_canonical_conflicts":count(composite_new & interval_new),
            "reinstated_base_rows":count(base_new & ~base_old)},
        "issue_counts_nonadditive":{k:count(v) for k,v in issues.items()},
        "pa03_original_global_reproduced":old_counts,"pa03_original_yearly_reproduced":old_years,
        "current_global_metric_counts":metric_records(coverage.loc[coverage.period=="ALL"]),
        "rules":"Only exact duplicate treatment and downstream conflict recomputation revise PA-03 base; all shared metric predicates unchanged. Two duration aliases use same reported-duration predicate. Prior replay prerequisite reproduced only as reference, no revised replay output.",
        "excluded_reason_priority":"Noncanonical extras, canonical composite conflict, canonical repeated interval conflict not already composite, remaining metric conditions.",
        "notice":"Private row-level staging; filter relevant flag. No final pair selection, gap values, replay, physical capacity, queue or actual waiting outcomes. No public redistribution.",
    }
    report["output_hashes"] = {f.name:{"bytes":f.stat().st_size,"sha256":sha(f)}
        for f in (csv_path,output/"data_dictionary.csv",output/"metric_exclusion_counts.csv")}
    (output/"cleaning_report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    (output/"validation_tests.json").write_text(json.dumps({"status":"PASS",
        "tests":[{"name":test,"status":"PASS"} for test in checks],
        "note":"Executed only on authentic CSV and its derived private output; no synthetic test fixtures."},indent=2)+"\n")
    print(json.dumps({"status":"CLEANING_OUTPUT_PENDING_REVIEW","raw_rows":ROW_COUNT,
          "analytical_rows":len(table),"canonical_rows":count(canonical),
          "verified_source_sha256":SOURCE,"validation_tests_passed":len(checks),
          "outputs":sorted(f.name for f in output.iterdir())},indent=2))


def main():
    p=argparse.ArgumentParser(description="CR-01-PA-04 cleaning; explicit approval required")
    p.add_argument("csv",type=Path)
    p.add_argument("--helper",type=Path,required=True)
    p.add_argument("--provenance",type=Path,required=True)
    p.add_argument("--pa03",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--approval-id",required=True)
    a=p.parse_args()
    if a.approval_id!="CR-01-PA-04-APPROVED":
        print("STOP: explicit CR-01-PA-04 approval required.",file=sys.stderr)
        return 2
    try:
        run(a.csv,a.helper,a.provenance,a.pa03,a.output)
        return 0
    except ReviewStop as err:
        print("STOP: "+err.reason+"; any partial output is private and unapproved.",file=sys.stderr)
        return 1
    except Exception as err:
        print("STOP: "+type(err).__name__+"; do not use partial output.",file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
