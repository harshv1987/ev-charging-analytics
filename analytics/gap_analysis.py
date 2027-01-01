"""Descriptive recorded-interval gaps only, never scheduling replay."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
import pandas as pd

KEYS = {
    "PORT-44003f10a1fb509e": (43, 45),
    "PORT-a984f972ee361cca": (49, 54),
    "PORT-28d0f94a5cfdc3aa": (38, 32),
}
SITE = "SITE-aff802815128d888"
Z = ZoneInfo("America/Los_Angeles")
W, A, B = [datetime(2019, m, 1, tzinfo=Z).astimezone(timezone.utc) for m in (1, 2, 3)]
BUFFERS = (0, 2, 5, 10)

def ts(x):
    return datetime.fromisoformat(x) if x else None

def ambiguous(r):
    return any(r[k] == "1" for k in ("issue_start_zone_conflict", "issue_end_zone_conflict",
                                     "issue_unknown_start_zone", "issue_unknown_end_zone"))

def analyze(rows, pa03):
    result = []
    for key, expected in KEYS.items():
        raw = [dict(r, start=ts(r["start_utc"]), end=ts(r["end_utc"]))
               for r in rows if r["recorded_port_key"] == key]
        old = pa03["target_results"][key]
        jan_raw = sum(r["start"] is not None and W <= r["start"] < A and r["recorded_site_key"] == SITE for r in raw)
        feb_raw = sum(r["start"] is not None and A <= r["start"] < B and r["recorded_site_key"] == SITE for r in raw)
        if (jan_raw, feb_raw) != expected or (jan_raw, feb_raw) != (old["jan_raw_starts"], old["feb_raw_starts"]):
            raise RuntimeError("STOP: shortlisted raw count differs from accepted PA-03.")
        # Only exact canonical duplicate extras may disappear; keep all other
        # invalid records and all sites in the sequence as barriers.
        canonical = [r for r in raw if r["canonical_record"] == "1"]
        known = sorted((r for r in canonical if r["start"] is not None),
                       key=lambda r: (r["start"], int(r["source_record_number"])))
        pre = [r for r in known if r["start"] < W]
        relevant = [r for r in known if W <= r["start"] < B or
                    (r["start"] < W and r["end"] is not None and r["end"] >= W-timedelta(minutes=10))]
        window = [r for r in known if W <= r["start"] < B]
        feb = [r for r in known if A <= r["start"] < B and r["recorded_site_key"] == SITE]
        blockers = []
        if any(r["start"] is None for r in canonical): blockers.append("unresolved start anywhere in exact key history")
        if any(r["end"] is None or ambiguous(r) for r in pre): blockers.append("earlier unknown/ambiguous end or zone could affect boundary")
        if any(r["recorded_site_key"] != SITE for r in relevant): blockers.append("site ambiguity in scope or carry")
        classes = {(r["recorded_hardware_key"], r["port_number"],r["port_type"],r["plug_type"]) for r in relevant}
        if len(classes) != 1 or any(not all(c) for c in classes): blockers.append("hardware/connector class inconsistent")
        if not old["connector_class_stable"] or old["scope_rows_other_site"] or old["unresolved_scope_intervals"]:
            blockers.append("accepted PA-03 attribution or interval screen not satisfied")
        for id_name in ("EVSE ID", "System S/N"):
            reverse = old["reverse_identifiers"][id_name]
            if reverse["distinct"] != 1 or reverse["blank_scope_rows"]:
                blockers.append("unstable or blank scoped recorded equipment identifier")
        if any(r["end"] is None or ambiguous(r) or r["end"] <= r["start"] for r in relevant):
            blockers.append("unresolved/nonpositive/zone-ambiguous scope interval")
        if len({r["start"] for r in relevant}) != len(relevant): blockers.append("tied starts")
        # Running maximum end detects nested/non-adjacent overlaps.
        max_end = None
        for r in relevant:
            if max_end is not None and r["start"] < max_end:
                blockers.append("overlapping recorded intervals"); break
            if r["end"] is not None:
                max_end = max(max_end, r["end"]) if max_end is not None else r["end"]
        # Pair opportunities include a predecessor in the complete ordered key
        # history, even if outside warm-up; first-ever/no predecessor separate.
        pairs, exclusions, opportunities, no_predecessor = [], Counter(), 0, 0
        for i, cur in enumerate(known):
            if not (A <= cur["start"] < B and cur["recorded_site_key"] == SITE): continue
            if i == 0:
                no_predecessor += 1
                continue
            opportunities += 1
            prev = known[i-1]
            if blockers:
                exclusions["key_screen_blocked"] += 1; continue
            if prev["start"] < W:
                exclusions["predecessor_outside_warmup"] += 1; continue
            if prev["recorded_site_key"] != SITE:
                exclusions["predecessor_other_site"] += 1; continue
            if any(r["eligible_gap_record_prerequisite"] != "1" for r in (prev,cur)):
                exclusions["adjacent_record_ineligible"] += 1; continue
            if prev["end"] is None or cur["end"] is None or prev["end"] > cur["start"]:
                exclusions["unresolved_or_negative_gap"] += 1; continue
            pairs.append(Decimal(str((cur["start"]-prev["end"]).total_seconds()))/Decimal(60))
        if opportunities != len(pairs)+sum(exclusions.values()) or opportunities+no_predecessor != len(feb):
            raise RuntimeError("STOP: gap pair count does not reconcile.")
        d = {"recorded_port_key":key,"jan_raw_starts":jan_raw,"feb_raw_starts":feb_raw,
             "jan_canonical_starts":sum(W<=r["start"]<A and r["recorded_site_key"]==SITE for r in known),
             "feb_canonical_starts":len(feb), "observed_scope_records":len(window),
             "adjacent_opportunities":opportunities,"no_predecessor":no_predecessor,
             "valid_pairs":len(pairs),"excluded_pairs":sum(exclusions.values()),
             "excluded_reasons":dict(exclusions),"screen_blockers":sorted(set(blockers)),
             "coverage_pct":round(100*len(pairs)/opportunities,4) if opportunities else None,
             "median_minutes":None,"p90_minutes":None,"thresholds":[]}
        # Do not expose pair-level gap values; withhold summaries for tiny cohorts.
        if len(pairs)>=5:
            s=pd.Series([float(x) for x in pairs])
            d["median_minutes"]=round(float(s.median()),6)
            d["p90_minutes"]=round(float(s.quantile(.9,interpolation="linear")),6)
            for b in BUFFERS:
                accepted=sum(g>=b for g in pairs)
                shortfalls=[max(Decimal(0),Decimal(b)-g) for g in pairs]
                d["thresholds"].append({"threshold_minutes":b,"valid_pairs":len(pairs),
                    "accommodating_pairs":accepted,"accommodating_pct":round(100*accepted/len(pairs),6),
                    "mean_hypothetical_shortfall_minutes":round(float(sum(shortfalls)/len(pairs)),6)})
            assert d["thresholds"][0]["accommodating_pairs"]==len(pairs)
            assert all(x["accommodating_pairs"]>=y["accommodating_pairs"] for x,y in zip(d["thresholds"],d["thresholds"][1:]))
        elif pairs:
            d["summary_withheld"]="Fewer than five eligible pairs; no numeric gap summaries released."
        result.append(d)
    return {"status":"DESCRIPTIVE_ONLY" if any(x["thresholds"] for x in result) else "OMITTED_NO_DEFENSIBLE_RELEASED_COHORT",
            "recorded_site_key":SITE,"evaluation":"February 2019 Pacific; January warm-up",
            "shared_identity_note":"PA-03: first key shares scoped EVSE/system serial with its sibling; latter two share scoped EVSE and serial. Their EVSE maps historically to three MACs/six keys. This does not prove equipment replacement, physical identity or capacity. Recorded location/MAC/port grouping is not a physical charger.",
            "coverage_definition":"Eligible adjacent pairs / canonical February starts with a predecessor anywhere in the ordered exact-key history. Out-of-warm-up predecessors excluded; no intervening record bridged.",
            "limitations":"Recorded start/end references only; no actual arrivals, availability, waiting, reservation success, abandonment, demand or replay. Shortfall is hypothetical pair-level max(0, threshold-gap), summarized, not cumulative.",
            "ports":result}
