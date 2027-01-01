"""CR-01-PA-02 PROPOSAL ONLY. DO NOT RUN WITHOUT EXPLICIT APPROVAL.
Reads the original CSV without modifying it. Outputs aggregate JSON only.
Not a cleaner, database loader, gap calculator, or scheduling model.
"""
import argparse
import csv
import hashlib
import heapq
import json
import math
import pathlib
import re
import sys
from collections import Counter
import numpy as np
import pandas as pd

EXPECTED_BYTES = 85_445_823
EXPECTED_ROWS = 259_415
EXPECTED_COLS = 33
EXPECTED_SHA256 = "e65f5f5d3861cdd6bf3da2de97aabe590d7708e001db1532202eec52081ba82c"
ZONE = "America/Los_Angeles"
W = pd.Timestamp("2019-01-01", tz=ZONE).tz_convert("UTC")
A = pd.Timestamp("2019-02-01", tz=ZONE).tz_convert("UTC")
B = pd.Timestamp("2019-03-01", tz=ZONE).tz_convert("UTC")
SITE = ["Address 1", "City", "State/Province", "Postal Code", "Country"]
HARDWARE = ["MAC Address", "Port Number"]
CLASS = ["Port Type", "Plug Type"]
REQUIRED = SITE + HARDWARE + CLASS + [
    "Station Name", "Start Date", "Start Time Zone", "End Date", "End Time Zone",
    "Total Duration (hh:mm:ss)", "Charging Time (hh:mm:ss)", "Energy (kWh)",
    "EVSE ID", "System S/N", "Plug In Event Id", "Latitude", "Longitude",
    "Currency", "Fee", "Transaction Date (Pacific Time)", "Ended By",
    "GHG Savings (kg)", "Gasoline Savings (gallons)", "User ID",
    "Driver Postal Code", "County", "Model Number", "Org Name"
]
DATE_PATTERN = r"\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}"
DURATION_PATTERN = r"\d+:[0-5]\d:[0-5]\d"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_file(path):
    """Fail closed before inspecting any record if source identity differs."""
    digest = sha256(path)
    size = path.stat().st_size
    if (digest, size) != (EXPECTED_SHA256, EXPECTED_BYTES):
        raise ValueError("SOURCE_VERSION_MISMATCH")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        widths = Counter(len(row) for row in reader)
    if (len(header) != EXPECTED_COLS or len(set(header)) != EXPECTED_COLS
            or widths != {EXPECTED_COLS: EXPECTED_ROWS}
            or not set(REQUIRED).issubset(header)):
        raise ValueError("CSV_STRUCTURE_MISMATCH")
    return header, dict(widths), digest, size


def nonblank(frame, cols):
    return frame[cols].apply(lambda col: col.str.strip().ne("")).all(axis=1)


def utc_parse(values, labels):
    """Only explicitly formatted minute timestamps; never parse numeric dates."""
    literal = values.str.fullmatch(DATE_PATTERN)
    wall = pd.to_datetime(values.where(literal), format="%m/%d/%Y %H:%M",
                          errors="coerce")
    offsets = labels.map({"PST": 8, "PDT": 7, "UTC": 0})
    utc = (wall + pd.to_timedelta(offsets, unit="h")).dt.tz_localize("UTC")
    local_zone = utc.dt.tz_convert(ZONE).dt.strftime("%Z")
    zone_conflict = labels.isin(["PST", "PDT"]) & utc.notna() & local_zone.ne(labels)
    return utc, zone_conflict, literal


def duration(series):
    literal = series.str.fullmatch(DURATION_PATTERN)
    return pd.to_timedelta(series.where(literal), errors="coerce").dt.total_seconds()


def token(values):
    # Equipment/site pseudonyms only; NEVER use this for driver IDs.
    return hashlib.sha256(json.dumps([EXPECTED_SHA256, *values], ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()[:16]


def tuples(frame, cols):
    return set(frame[cols].itertuples(index=False, name=None))


def safe_class(pair):
    # Only known connector/port metadata category values, not arbitrary text.
    return "CLASS-" + token(pair)


def finite(series):
    return pd.Series(np.isfinite(series), index=series.index)


def overlaps(frame, starts, ends):
    """Audit raw parseable positive intervals; count all strict overlaps.
    Exact duplicate/ambiguous rows remain present and are not treated as
    physically separate observations. Touching half-open endpoints do not overlap.
    """
    participating = set()
    pairs = 0
    for _, g in frame.groupby(HARDWARE, sort=False, dropna=False):
        indices = [i for i in g.index if pd.notna(starts.at[i])
                   and pd.notna(ends.at[i]) and ends.at[i] > starts.at[i]]
        indices.sort(key=lambda i: (starts.at[i], ends.at[i], i))
        active = []
        for i in indices:
            st, en = starts.at[i], ends.at[i]
            while active and active[0][0] <= st:
                heapq.heappop(active)
            if active:
                pairs += len(active)
                participating.add(i)
                participating.update(j for _, j in active)
            heapq.heappush(active, (en, i))
    return {"strict_overlap_pairs": pairs, "involved_raw_records": len(participating)}


def span_metres(coords):
    """Maximum pairwise Haversine distance; diagnostic, not proof of geography."""
    points = list(coords)
    high = 0.0
    for i, (lat1, lon1) in enumerate(points):
        for lat2, lon2 in points[i+1:]:
            p1, p2 = math.radians(lat1), math.radians(lat2)
            dp, dl = p2-p1, math.radians(lon2-lon1)
            a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
            high = max(high, 6_371_000 * 2 * math.asin(min(1.0, math.sqrt(a))))
    return round(high, 2) if points else None


def run(path):
    header, widths, digest, size = verify_file(path)
    # Full raw tokens including driver fields are read privately solely for exact
    # row equality. No user or driver field values are logged or exported.
    d = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False,
                    na_filter=False, skip_blank_lines=False, low_memory=False)
    if list(d.columns) != header or len(d) != EXPECTED_ROWS:
        raise ValueError("PARSER_RECONCILIATION_FAILED")
    # Logical CSV record number = index + 2; header is logical record 1.
    # Raw lineage stays in memory; NO source-row keys are emitted.
    exact_extra = d.duplicated(keep="first")
    exact_group = d.duplicated(keep=False)
    missing = {c: int(d[c].str.strip().eq("").sum()) for c in header}
    # Drop access to personal columns after exact equality diagnostic. This is an
    # in-memory projection for inspection only; no cleaned rows are generated.
    d = d.drop(columns=["User ID", "Driver Postal Code"])
    good_site = nonblank(d, SITE)
    good_hw = nonblank(d, HARDWARE)
    good_class = nonblank(d, CLASS)
    good_name = nonblank(d, ["Station Name"])
    port_index_ok = d["Port Number"].str.fullmatch(r"[1-9][0-9]*")
    st, st_zone_bad, st_literal = utc_parse(d["Start Date"], d["Start Time Zone"])
    en, en_zone_bad, en_literal = utc_parse(d["End Date"], d["End Time Zone"])
    td = duration(d["Total Duration (hh:mm:ss)"])
    cd = duration(d["Charging Time (hh:mm:ss)"])
    elapsed = (en-st).dt.total_seconds()
    diff = (elapsed-td).abs()
    energy = pd.to_numeric(d["Energy (kWh)"], errors="coerce")
    fee = pd.to_numeric(d["Fee"], errors="coerce")
    ghg = pd.to_numeric(d["GHG Savings (kg)"], errors="coerce")
    gasoline = pd.to_numeric(d["Gasoline Savings (gallons)"], errors="coerce")
    lat = pd.to_numeric(d["Latitude"], errors="coerce")
    lon = pd.to_numeric(d["Longitude"], errors="coerce")
    coord_ok = finite(lat) & finite(lon) & lat.between(-90, 90) & lon.between(-180, 180)
    eid_ok = nonblank(d, ["Plug In Event Id"])
    comp = HARDWARE + ["Plug In Event Id"]
    comp_ok = nonblank(d, comp)
    eid_dup = eid_ok & d.duplicated(["Plug In Event Id"], keep=False)
    eid_extra = eid_ok & d.duplicated(["Plug In Event Id"], keep="first")
    comp_dup = comp_ok & d.duplicated(comp, keep=False)
    comp_extra = comp_ok & d.duplicated(comp, keep="first")
    same_interval = pd.DataFrame({"mac": d["MAC Address"], "port": d["Port Number"],
                                  "start": st, "end": en})
    same_interval_dups = good_hw & st.notna() & en.notna() & same_interval.duplicated(keep=False)
    jan = st.ge(W) & st.lt(A)
    feb = st.ge(A) & st.lt(B)
    observed_starts = jan | feb
    carry = st.lt(W) & en.gt(W)
    pre_buffer = st.lt(W) & en.ge(W-pd.Timedelta(minutes=10)) & en.le(W)
    # Include all known carries, all in-window starts, and all earlier/unknown
    # intervals whose possible overlap cannot be ruled out from parsed fields.
    # No arbitrary cutoff for earlier unresolved end timestamps.
    unresolved = ((st.lt(B) & en.isna()) | (st.isna() & (en.isna() | en.gt(W))))
    zone_conflict = st_zone_bad | en_zone_bad
    # Invalid or reversed intervals with known start in study stay in scope.
    scope = observed_starts | carry | pre_buffer | unresolved
    flags = {
        "duplicate_all_raw_tokens_extra": exact_extra,
        "duplicate_all_raw_tokens_group": exact_group,
        "missing_station_name": ~good_name,
        "missing_site_component": ~good_site,
        "missing_hardware_key": ~good_hw,
        "missing_connector_class": ~good_class,
        "noncanonical_port_number": ~port_index_ok,
        "invalid_or_missing_coordinates": ~coord_ok,
        "start_not_strictly_parseable": st.isna(),
        "start_zone_unrecognised": ~d["Start Time Zone"].isin(["PST","PDT","UTC"]),
        "end_zone_unrecognised": ~d["End Time Zone"].isin(["PST","PDT","UTC"]),
        "end_not_strictly_parseable": en.isna(),
        "numeric_like_end_unresolved": en.isna() & d["End Date"].str.fullmatch(r"[+-]?\d+(?:\.\d+)?"),
        "pacific_zone_offset_conflict": zone_conflict,
        "end_before_start": elapsed.lt(0),
        "end_equal_start": elapsed.eq(0),
        "total_duration_invalid_or_nonpositive": td.isna() | td.le(0),
        "charging_duration_invalid": cd.isna() | cd.lt(0),
        "charging_exceeds_total": cd.gt(td),
        "duration_diff_gt_60_sec": diff.gt(60),
        "duration_diff_gt_120_sec": diff.gt(120),
        "energy_non_numeric_or_nonfinite": ~finite(energy),
        "energy_negative": energy.lt(0),
        "energy_zero": energy.eq(0),
        "fee_non_numeric_or_nonfinite": ~finite(fee),
        "fee_negative_review_possible_refund": fee.lt(0),
        "missing_fee_currency": d["Currency"].str.strip().eq(""),
        "ghg_invalid_or_negative": ~finite(ghg) | ghg.lt(0),
        "gasoline_invalid_or_negative": ~finite(gasoline) | gasoline.lt(0),
        "event_id_missing": ~eid_ok,
        "event_id_repeated_member": eid_dup,
        "event_id_extra_occurrence": eid_extra,
        "mac_port_event_id_repeated_member": comp_dup,
        "mac_port_event_id_extra_occurrence": comp_extra,
        "same_hardware_resolved_interval_repeated_member": same_interval_dups,
    }
    for c in d.columns:
        flags["blank_field__"+c] = d[c].str.strip().eq("")
    flags = {k: v.fillna(False).astype(bool) for k, v in flags.items()}
    issue_counts = {k: {"all_raw": int(v.sum()), "jan_starts": int((v & jan).sum()),
                        "feb_starts": int((v & feb).sum()),
                        "boundary_review_scope": int((v & scope).sum())}
                    for k, v in flags.items()}
    # Global historical and in-scope relationships: keys stay private in memory.
    geo = d.loc[good_site, SITE].apply(tuple, axis=1)
    def associations(frame):
        return {
            "name_to_mac": frame.groupby("Station Name")["MAC Address"].nunique(),
            "mac_to_name": frame.groupby("MAC Address")["Station Name"].nunique(),
            "name_to_site": geo.loc[frame.index].groupby(frame["Station Name"]).nunique(),
            "mac_to_site": geo.loc[frame.index].groupby(frame["MAC Address"]).nunique()
        }
    eligible_identity = good_site & good_hw & good_name
    historical_assoc = associations(d.loc[eligible_identity])
    window_assoc = associations(d.loc[scope & eligible_identity])
    for assoc_name, source_col in [("name_to_mac","Station Name"),("mac_to_name","MAC Address"),("name_to_site","Station Name"),("mac_to_site","MAC Address")]:
        flags["associated_multiple_"+assoc_name+"_all_history"] = d[source_col].map(historical_assoc[assoc_name]).gt(1).fillna(False)
        flags["associated_multiple_"+assoc_name+"_scope"] = (scope & d[source_col].map(window_assoc[assoc_name]).gt(1).fillna(False))
    issue_counts = {k: {"all_raw": int(v.sum()), "jan_starts": int((v & jan).sum()),
                        "feb_starts": int((v & feb).sum()), "boundary_review_scope": int((v & scope).sum())}
                    for k, v in flags.items()}
    # Only candidate location descriptors / equipment pseudonyms and aggregate
    # counts are exported. No per-record dates, row IDs, driver data or raw MACs.
    candidates = []
    for site_tuple, idx in d.loc[scope & good_site].groupby(SITE, sort=True).groups.items():
        g = d.loc[idx]
        j = g.loc[jan.loc[idx] & good_hw.loc[idx]]
        f = g.loc[feb.loc[idx] & good_hw.loc[idx]]
        if len(j) == 0 and len(f) == 0:
            continue
        gk = g.loc[good_hw.loc[idx]]
        jp, fp = tuples(j, HARDWARE), tuples(f, HARDWARE)
        bad_geo = (~coord_ok.loc[idx]).sum()
        loc_coords = set(zip(lat.loc[idx][coord_ok.loc[idx]], lon.loc[idx][coord_ok.loc[idx]]))
        dist = span_metres(loc_coords)
        names = set(g.loc[good_name.loc[idx], "Station Name"])
        macs = set(gk["MAC Address"])
        cross_window_name = sum(int(window_assoc["name_to_site"].get(x, 0)>1) for x in names)
        cross_window_mac = sum(int(window_assoc["mac_to_site"].get(x, 0)>1) for x in macs)
        unlocated_associated = scope & ~good_site & (d["Station Name"].isin(names) | d["MAC Address"].isin(macs))
        port_records = []
        for hardware, rows in gk.groupby(HARDWARE, sort=True).groups.items():
            pg = d.loc[rows]
            jset = tuples(pg.loc[jan.loc[rows] & good_class.loc[rows]], CLASS)
            fset = tuples(pg.loc[feb.loc[rows] & good_class.loc[rows]], CLASS)
            class_set = tuples(pg.loc[good_class.loc[rows]], CLASS)
            nset = set(pg["Station Name"].loc[good_name.loc[rows]])
            mhist = d.loc[eligible_identity & d["MAC Address"].eq(hardware[0])]
            hf = mhist.loc[st.loc[mhist.index].notna()]
            months = st.loc[hf.index].dt.tz_convert(ZONE).dt.strftime("%Y-%m")
            port_records.append({
                "port_key": "PORT-" + token(hardware),
                "hardware_key": "HW-" + token([hardware[0]]),
                "port_index_valid": bool(port_index_ok.loc[rows].all()),
                "station_label_pseudonyms": sorted("NAME-"+token([x]) for x in nset),
                "jan_start_count": int(jan.loc[rows].sum()),
                "feb_start_count": int(feb.loc[rows].sum()),
                "prior_boundary_carry_count": int(carry.loc[rows].sum()),
                "prewarmup_end_within_max_buffer_count":int(pre_buffer.loc[rows].sum()),
                "unresolved_interval_count": int(unresolved.loc[rows].sum()),
                "class_codes_in_scope": sorted(safe_class(x) for x in class_set),
                "classes_stable_between_months": bool(len(jset)==1 and jset==fset and len(class_set)==1),
                "distinct_nonblank_evse_ids": int(pg.loc[nonblank(pg, ["EVSE ID"]), "EVSE ID"].nunique()),
                "distinct_nonblank_system_serials": int(pg.loc[nonblank(pg, ["System S/N"]), "System S/N"].nunique()),
                "hardware_observed_first_month_all_history": str(months.min()) if len(months) else None,
                "hardware_observed_last_month_all_history": str(months.max()) if len(months) else None,
                "historical_hardware_site_count": int(historical_assoc["mac_to_site"].get(hardware[0],0)),
                "scope_hardware_station_label_count": int(window_assoc["mac_to_name"].get(hardware[0],0))
            })
        # Historical name-to-hardware and scope mapping counts detect associations,
        # not prove replacements; aggregate month relationships only.
        name_records=[]
        for name in sorted(names):
            h = d.loc[eligible_identity & d["Station Name"].eq(name)]
            h = h.loc[st.loc[h.index].notna()]
            months = st.loc[h.index].dt.tz_convert(ZONE).dt.strftime("%Y-%m")
            monthly = {str(m): sorted("HW-"+token([v]) for v in h.loc[ids,"MAC Address"].unique())
                       for m,ids in months.groupby(months).groups.items()}
            name_records.append({"station_key":"NAME-"+token([name]),
                                 "mac_count_all_history":int(historical_assoc["name_to_mac"].get(name,0)),
                                 "mac_count_study_scope":int(window_assoc["name_to_mac"].get(name,0)),
                                 "hardware_by_observed_month":monthly})
        ov = overlaps(gk, st, en)
        classes = tuples(g.loc[good_class.loc[idx]], CLASS)
        # Preregistered conservative screening criteria only, NOT a selected
        # physical site and NOT a capacity estimate. Reviewer decides later.
        reasons = []
        if len(jp) < 2 or jp != fp: reasons.append("need_at_least_two_same_observed_ports_in_both_months")
        if tuples(gk, HARDWARE) != jp: reasons.append("additional_hardware_in_boundary_review_scope")
        if len(classes) != 1 or not good_class.loc[idx].all(): reasons.append("connector_class_mixed_or_missing")
        if not good_hw.loc[idx].all() or not good_name.loc[idx].all() or not port_index_ok.loc[idx].all(): reasons.append("hardware_key_or_port_index_or_station_label_uncertain")
        if bad_geo or dist is None or dist > 50: reasons.append("coordinate_review_needed")
        if cross_window_name or cross_window_mac or unlocated_associated.any(): reasons.append("cross_location_or_unlocated_identity")
        if any(p["scope_hardware_station_label_count"]!=1 or len(p["station_label_pseudonyms"])!=1 or not p["classes_stable_between_months"] or p["distinct_nonblank_evse_ids"]>1 or p["distinct_nonblank_system_serials"]>1 for p in port_records): reasons.append("within_scope_identity_or_connector_change")
        if any(int(window_assoc["name_to_mac"].get(x,0))!=1 for x in names): reasons.append("within_scope_station_name_to_mac_not_one_to_one")
        if any(int(window_assoc["mac_to_name"].get(x,0))!=1 for x in macs): reasons.append("within_scope_mac_to_name_not_one_to_one")
        if unresolved.loc[idx].any() or zone_conflict.loc[idx].any() or elapsed.loc[idx].le(0).any(): reasons.append("unresolved_or_ambiguous_timestamp_or_carry")
        if ov["involved_raw_records"]: reasons.append("raw_same_port_overlap")
        if exact_group.loc[idx].any() or same_interval_dups.loc[idx].any() or diff.loc[idx].gt(60).any() or td.loc[idx].isna().any() or td.loc[idx].le(0).any(): reasons.append("duplicate_interval_or_duration_consistency_review_required")
        candidates.append({
            "candidate_key":"SITE-"+token(site_tuple),
            "location_descriptor":{"station_street_address":site_tuple[0],
                                   "city":site_tuple[1],"state":site_tuple[2],
                                   "station_postal_code":site_tuple[3],"country":site_tuple[4]},
            "jan_recorded_start_rows":int(jan.loc[idx].sum()),
            "feb_recorded_start_rows":int(feb.loc[idx].sum()),
            "known_pre_jan_boundary_carry_rows":int(carry.loc[idx].sum()),
            "prewarmup_end_within_max_buffer_rows":int(pre_buffer.loc[idx].sum()),
            "known_pre_jan_carry_rows_also_overlap_feb":int((carry.loc[idx] & en.loc[idx].gt(A)).sum()),
            "jan_start_rows_overlap_feb":int((jan.loc[idx] & en.loc[idx].gt(A)).sum()),
            "feb_start_rows_cross_mar_cutoff":int((feb.loc[idx] & en.loc[idx].gt(B)).sum()),
            "unresolved_possible_overlap_rows":int(unresolved.loc[idx].sum()),
            "raw_station_name_count":len(names),"raw_mac_count":len(macs),
            "raw_mac_port_pairs_jan":len(jp),"raw_mac_port_pairs_feb":len(fp),
            "raw_mac_port_intersection":len(jp & fp),"raw_mac_port_union":len(jp | fp),
            "scope_mac_port_pair_count":len(tuples(gk,HARDWARE)),
            "max_observed_coordinate_span_metres":dist,
            "missing_or_invalid_coordinate_rows":int(bad_geo),
            "cross_site_station_label_count_scope":cross_window_name,
            "cross_site_mac_count_scope":cross_window_mac,
            "associated_unlocated_scope_rows":int(unlocated_associated.sum()),
            "connector_classes":[{"class_code":safe_class(x),"source_port_type":x[0],"source_plug_type":x[1],
                                  "distinct_raw_ports":len(tuples(gk.loc[(gk["Port Type"]==x[0]) & (gk["Plug Type"]==x[1])], HARDWARE))}
                                 for x in sorted(classes)],
            "overlap_diagnostics":ov,
            "quality_issue_counts_scope":{k:int(v.loc[idx].sum()) for k,v in flags.items()},
            "ports":port_records,"station_to_hardware_by_month":name_records,
            "screening_blockers":reasons,
            "passes_provisional_screen":not reasons,
            "proxy_capacity_not_approved":len(jp & fp) if not reasons else None,
            "capacity_interpretation":"Distinct raw port keys observed in both months, not installed/available inventory; no pooling or replay authorised."
        })
    after = sha256(path)
    if after != digest or path.stat().st_size != size:
        raise ValueError("RAW_FILE_CHANGED")
    return {
        "action_id":"CR-01-PA-02","status":"READ_ONLY_REVIEW_OUTPUT_NOT_IMPLEMENTATION",
        "sha256_before":digest,"sha256_after":after,"bytes":size,
        "rows":len(d),"columns_original":len(header),"record_widths":widths,
        "logical_lineage_rule":"File SHA-256 plus one-based logical CSV record number; header is record 1; source record number index+2. No row keys exported.",
        "dtype_policy":"Raw CSV strings preserved; temporary parse views only. No saved cleaned data.",
        "window_utc":{"warmup_start":str(W),"evaluation_start":str(A),"evaluation_end_exclusive":str(B)},
        "scope_counts":{"jan_recorded_start_rows":int(jan.sum()),"feb_recorded_start_rows":int(feb.sum()),
                        "known_pre_jan_boundary_carry_rows":int(carry.sum()),
                        "prewarmup_end_within_max_buffer_rows":int(pre_buffer.sum()),
                        "unresolved_possible_boundary_overlap_rows":int(unresolved.sum()),
                        "boundary_review_union_rows":int(scope.sum()),
                        "unknown_site_scope_rows":int((scope & ~good_site).sum()),
                        "unknown_hardware_scope_rows":int((scope & ~good_hw).sum())},
        "literal_blank_counts_all_raw":missing,
        "identity_association_counts_all_raw":{k:int((v>1).sum()) for k,v in historical_assoc.items()},
        "identity_association_counts_scope":{k:int((v>1).sum()) for k,v in window_assoc.items()},
        "diagnostic_issue_counts":issue_counts,
        "same_port_overlap_scope":overlaps(d.loc[scope & good_hw],st,en),
        "candidate_locations":candidates,
        "candidate_selection":"No selection made. Reviewer must verify geographic and equipment identity, connector semantics, coverage and boundary issues; if none defensible, no pooled replay.",
        "warnings":["Issue categories overlap; counts must not be summed as rejected rows.",
                    "Only raw session intervals, not actual arrivals or confirmed unplug timestamps.",
                    "A zero overlap count cannot establish correct connector identity or observed uptime.",
                    "Only exact location tuples; no geocoding or alias merging.",
                    "Station mailing addresses are equipment location metadata, not driver postal codes."]
    }


def main():
    parser = argparse.ArgumentParser(description="Proposed read-only audit; explicit approval required.")
    parser.add_argument("csv", type=pathlib.Path)
    parser.add_argument("--approval-id", required=True, help="Recorded human approval ID; not an approval mechanism.")
    args = parser.parse_args()
    # Confirmation token is a paper-trail guard, not automated authorisation.
    if args.approval_id != "CR-01-PA-02-APPROVED":
        print("STOP: explicit review approval required.", file=sys.stderr)
        return 2
    try:
        out = run(args.csv)
        print(json.dumps(out, indent=2, allow_nan=False))
        return 0
    except Exception as error:
        # Never emit a traceback containing record values or input rows.
        print("Audit stopped; no results exported. Error type: " + type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
