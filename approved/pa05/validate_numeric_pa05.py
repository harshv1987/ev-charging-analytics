"""CR-01-PA-05 proposed validation helpers. Imported by ingestion only.
No standalone execution or data generation. Comparisons never export records.
"""
import csv
import hashlib
import itertools
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from zoneinfo import ZoneInfo

SOURCE = "e65f5f5d3861cdd6bf3da2de97aabe590d7708e001db1532202eec52081ba82c"
STAGING = "f0f8b59bf3e58004bb604967ccb1af67dacf85e0b783e9bce8cc240e675a8486"
N = 259415
TABLE = "chargeflow_pa05.analytical_staging"
ZONE = ZoneInfo("America/Los_Angeles")
DIRECT = {
    "energy_kwh": "Energy (kWh)", "fee": "Fee",
    "ghg_savings_kg": "GHG Savings (kg)",
    "gasoline_savings_gallons": "Gasoline Savings (gallons)",
    "station_latitude": "Latitude", "station_longitude": "Longitude",
}
DURATIONS = ("reported_total_seconds", "reported_charging_seconds",
             "timestamp_elapsed_seconds", "timestamp_total_absolute_difference_seconds")
NUMERIC = set(DIRECT) | set(DURATIONS)
TIMESTAMPS = {"start_utc","end_utc"}
INTS = {"source_record_number","canonical_source_record_number"}
NULLABLE_TEXT = {"recorded_site_key","recorded_hardware_key","recorded_port_key",
                 "recorded_pacific_start_month"}
RAW_TOKENS = {
    "start_date_raw":"Start Date","start_zone_raw":"Start Time Zone",
    "end_date_raw":"End Date","end_zone_raw":"End Time Zone",
    "reported_total_raw":"Total Duration (hh:mm:ss)",
    "reported_charging_raw":"Charging Time (hh:mm:ss)",
    "station_name":"Station Name","station_address":"Address 1","station_city":"City",
    "station_state":"State/Province","station_postal_code":"Postal Code",
    "station_country":"Country","port_number":"Port Number","port_type":"Port Type",
    "plug_type":"Plug Type","currency":"Currency",
}
HASHES = {
    "cleaning_report.json":"9fa4729cdf5f78301de48dd782677760fcda020cfdc1e53585ff2cd35ce06436",
    "data_dictionary.csv":"46bad115fd325b9b0c7187e113ba2c13d2d8358f7aea0598f194b8aca0754ca0",
    "metric_exclusion_counts.csv":"40efb63e7141e62e106b389db944658da10a63969c83ac2dfb6c3716024c0709",
    "validation_tests.json":"cdcb823176d057bcf9544fe4000e25df700354cd8135dcb65f239ea61ec8e4f0",
}


class ReviewStop(Exception):
    def __init__(self, code, field=None):
        self.code, self.field = code, field


def need(ok, code, field=None):
    if not ok:
        raise ReviewStop(code, field)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_evidence(folder):
    for name, expected in HASHES.items():
        need(sha(folder/name)==expected, "ACCEPTED_EVIDENCE_HASH_MISMATCH",name)
    report=json.loads((folder/"cleaning_report.json").read_text())
    tests=json.loads((folder/"validation_tests.json").read_text())
    need(report["raw_rows"]==N and report["private_analytical_rows"]==N
         and report["analytical_columns"]==81 and tests["status"]=="PASS"
         and len(tests["tests"])==14 and all(x["status"]=="PASS" for x in tests["tests"]),
         "PA04_EVIDENCE_MISMATCH")
    with (folder/"data_dictionary.csv").open(newline="",encoding="utf-8") as f:
        dictionary=list(csv.DictReader(f))
    fields=[r["field"] for r in dictionary]
    need(len(fields)==81==len(set(fields)), "DICTIONARY_FIELD_COUNT")
    forbidden={"user id","user_id","driver postal code","driver_postal_code","county",
               "mac address","mac_address","evse id","evse_id","system s/n","system_serial",
               "plug in event id","plug_in_event_id"}
    need(not forbidden.intersection(k.lower() for k in fields),"FORBIDDEN_OUTPUT_FIELD")
    flags={x for x in fields if x.startswith(("issue_","eligible_"))} | {"canonical_record","analytic_base"}
    metrics=[x.removeprefix("eligible_") for x in fields if x.startswith("eligible_")]
    need(len(metrics)==12 and NUMERIC|TIMESTAMPS|INTS|NULLABLE_TEXT|flags <= set(fields),
         "DICTIONARY_TYPES_MISMATCH")
    expected={}
    with (folder/"metric_exclusion_counts.csv").open(newline="",encoding="utf-8") as f:
        for row in csv.DictReader(f):
            bucket=expected.setdefault(row["period"],{})
            need(row["metric"] not in bucket,"DUPLICATE_ACCEPTED_METRIC")
            bucket[row["metric"]]={k:int(row[k]) for k in ("raw","eligible","excluded")}
    need(sum(len(x) for x in expected.values())==132 and
         all(set(x)==set(metrics) for x in expected.values()),"PA04_METRIC_REFERENCE_MISMATCH")
    return fields,flags,metrics,expected,report


def decimal_token(value):
    """Strict decimal input; nonnumeric, nonfinite, blank -> missing, not zero."""
    token=value.strip()
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?",token):
        return None
    try:
        x=Decimal(token)
        return x if x.is_finite() else None
    except InvalidOperation:
        return None


def csv_decimal(value, field):
    if value=="":
        return None
    x=decimal_token(value)
    need(x is not None,"INVALID_STAGING_NUMERIC",field)
    return x


def strict_duration(value):
    if not re.fullmatch(r"\d+:[0-5]\d:[0-5]\d",value):
        return None
    h,m,s=map(int,value.split(":"))
    return Decimal(h*3600+m*60+s)


def strict_utc(value, label):
    if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}",value):
        return None
    offsets={"PST":-8,"PDT":-7,"UTC":0}
    if label not in offsets:
        return None
    try:
        x=datetime.strptime(value,"%m/%d/%Y %H:%M")
        return x.replace(tzinfo=timezone(timedelta(hours=offsets[label]))).astimezone(timezone.utc)
    except ValueError:
        return None


def parse_iso(value):
    if value is None or value=="":
        return None
    x=datetime.fromisoformat(value.replace("Z","+00:00"))
    need(x.tzinfo is not None,"TIMEZONE_MISSING")
    return x.astimezone(timezone.utc)


def compare_source_decimal(a,b,field,stats,allow_prior_float):
    """Source Decimal vs accepted CSV Decimal. Only previously approved
    Pandas float64 serialization of direct measures may explain <=2 ULP.
    No added DB rounding. Count every non-exact match and reject unexplained.
    """
    st=stats[field]
    if a is None or b is None:
        need(a is None and b is None,"SOURCE_CSV_NULL_MISMATCH",field)
        st["null"]+=1
        return
    if a==b:
        st["exact"]+=1
        return
    need(allow_prior_float,"SOURCE_CSV_EXACT_DURATION_MISMATCH",field)
    fa,fb=float(a),float(b)
    need(math.isfinite(fa) and math.isfinite(fb) and fa!=0 and fb!=0 and
         a!=0 and b!=0 and a.is_signed()==b.is_signed(),"SOURCE_CSV_NONFINITE_OR_ZERO_LOSS",field)
    with localcontext() as ctx:
        ctx.prec=100
        limit=Decimal.from_float(math.ulp(fa))*2
        diff=abs(a-b)
        need(diff<=limit,"SOURCE_CSV_UNEXPLAINED_PRECISION_DIFFERENCE",field)
        st["prior_float_representation_only"]+=1
        st["max_abs_difference"]=max(st["max_abs_difference"],diff)


def source_validate(raw_path,stage_path,fields,flags,metrics,accepted,report):
    """Full lineage-aligned scan of all authentic raw and staged records."""
    need(sha(raw_path)==SOURCE and raw_path.stat().st_size==85445823,"RAW_HASH_MISMATCH")
    need(sha(stage_path)==STAGING and stage_path.stat().st_size==133307125,"STAGING_HASH_MISMATCH")
    stats={k:{"exact":0,"null":0,"prior_float_representation_only":0,
              "max_abs_difference":Decimal(0)} for k in sorted(NUMERIC)}
    tally=defaultdict(lambda:{"raw":0,"eligible":Counter()})
    counters=Counter(); nulls=Counter(); n=0
    # CSV raw/stage in logical record order. Driver fields never exported,
    # logged or used other than original input parser; compare explicit fields.
    with raw_path.open(newline="",encoding="utf-8-sig") as rfile, stage_path.open(newline="",encoding="utf-8") as sfile:
        raw=csv.DictReader(rfile,strict=True); stage=csv.DictReader(sfile,strict=True)
        need(len(raw.fieldnames)==33 and stage.fieldnames==fields,"SOURCE_OR_STAGE_HEADER_MISMATCH")
        for i,(a,b) in enumerate(itertools.zip_longest(raw,stage),start=2):
            need(a is not None and b is not None and None not in a and None not in b,
                 "SOURCE_STAGE_ROW_MISMATCH")
            need(b["source_sha256"]==SOURCE and b["source_record_number"]==str(i),
                 "SOURCE_LINEAGE_MISMATCH")
            for col,src in RAW_TOKENS.items():
                need(b[col]==a[src],"SOURCE_RAW_TOKEN_MISMATCH",col)
            s=strict_utc(a["Start Date"],a["Start Time Zone"])
            e=strict_utc(a["End Date"],a["End Time Zone"])
            need(parse_iso(b["start_utc"])==s and parse_iso(b["end_utc"])==e,
                 "SOURCE_TIMESTAMP_MISMATCH")
            local=s.astimezone(ZONE) if s is not None else None
            month=local.strftime("%Y-%m") if local else ""
            year=local.strftime("%Y") if local else "<NA>"
            need(b["recorded_pacific_start_month"]==month,"SOURCE_PACIFIC_MONTH_MISMATCH")
            need(b["issue_unresolved_start"]==str(int(s is None)) and
                 b["issue_unresolved_end"]==str(int(e is None)),"SOURCE_TIMESTAMP_FLAG_MISMATCH")
            td=strict_duration(a["Total Duration (hh:mm:ss)"])
            cd=strict_duration(a["Charging Time (hh:mm:ss)"])
            elapsed=Decimal((e-s)//timedelta(seconds=1)) if s is not None and e is not None else None
            diff=abs(elapsed-td) if elapsed is not None and td is not None else None
            expected={k:decimal_token(a[src]) for k,src in DIRECT.items()}
            expected.update(dict(zip(DURATIONS,(td,cd,elapsed,diff))))
            for k,x in expected.items():
                y=csv_decimal(b[k],k)
                compare_source_decimal(x,y,k,stats,k in DIRECT)
                if y is None:nulls[k]+=1
            need(all(b[k] in ("0","1") for k in flags),"STAGING_INVALID_FLAG")
            need(b["canonical_source_record_number"].isdigit()
                 and 2<=int(b["canonical_source_record_number"])<=i
                 and (b["canonical_record"]=="1")==(b["canonical_source_record_number"]==str(i)),
                 "STAGING_CANONICAL_LINEAGE_INVALID")
            counters["canonical"]+=int(b["canonical_record"])
            counters["base"]+=int(b["analytic_base"])
            counters["noncanonical"]+=int(b["canonical_record"]=="0")
            counters["composite_conflicts"]+=int(b["issue_canonical_composite_conflict"])
            counters["interval_conflicts"]+=int(b["issue_canonical_repeated_interval_conflict"])
            counters["unresolved_starts"]+=int(s is None)
            counters["unresolved_ends"]+=int(e is None)
            for cohort in ("ALL",year):
                tally[cohort]["raw"]+=1
                for k in metrics:
                    tally[cohort]["eligible"][k]+=int(b["eligible_"+k])
            n+=1
    need(n==N,"SOURCE_STAGE_COUNT_MISMATCH")
    counts={year:{m:{"raw":v["raw"],"eligible":v["eligible"][m],
                     "excluded":v["raw"]-v["eligible"][m]} for m in metrics}
            for year,v in tally.items()}
    need(counts==accepted,"PYTHON_PA04_METRIC_MISMATCH")
    c=report["canonical_counts"]
    need(counters["canonical"]==c["canonical_rows"]==259411 and
         counters["base"]==c["new_base_eligible"]==259106 and
         counters["noncanonical"]==4 and counters["composite_conflicts"]==305 and
         counters["interval_conflicts"]==0 and counters["unresolved_starts"]==0 and
         counters["unresolved_ends"]==40,"PYTHON_PA04_ACCEPTED_COUNTS_MISMATCH")
    for k,v in stats.items():
        need(v["exact"]+v["null"]+v["prior_float_representation_only"]==N,
             "SOURCE_NUMERIC_COUNT_MISMATCH",k)
        v["max_abs_difference"]=str(v["max_abs_difference"])
    return {"rows":n,"counts":counts,"table_counts":dict(counters),
            "numeric_nulls":{k:nulls[k] for k in sorted(NUMERIC)},
            "numeric_source_comparisons":stats,"timestamp_and_month_rows_verified":n}


def compare_sql(result,fields,flags,metrics,reference):
    expected=reference["table_counts"]
    t=result["table_checks"]
    need(t["raw"]==N,"SQL_COUNT_MISMATCH")
    for k,v in expected.items():need(t[k]==v,"SQL_PYTHON_COUNT_MISMATCH",k)
    for k in ("duplicate_primary_keys","noncanonical_or_conflict_eligible","bad_canonical_reference",
              "start_null_flag_mismatch","end_null_flag_mismatch","month_mismatch","source_hash_mismatch"):
        need(t[k]==0,"SQL_INTEGRITY_CHECK_FAILED",k)
    need(result["global_counts"]==reference["counts"]["ALL"],"SQL_GLOBAL_METRIC_MISMATCH")
    need(result["annual_counts"]=={k:v for k,v in reference["counts"].items() if k!="ALL"},
         "SQL_ANNUAL_METRIC_MISMATCH")
    need(result["numeric_nulls"]==reference["numeric_nulls"],"SQL_NUMERIC_NULL_MISMATCH")
    need(result["primary_key_fields"]==["source_sha256","source_record_number"],"SQL_PK_MISMATCH")
    need(result["private_views"]==["v_monthly_recorded_energy","v_monthly_recorded_starts","v_site_recorded_energy"],
         "SQL_VIEW_MISMATCH")
    need([x["field"] for x in result["schema"]]==fields,"SQL_SCHEMA_FIELD_SET_ORDER_MISMATCH")
    for col in result["schema"]:
        k=col["field"]
        typ=("numeric" if k in NUMERIC else "timestamp with time zone" if k in TIMESTAMPS else
             "smallint" if k in flags else "bigint" if k in INTS else "text")
        nullable="YES" if k in NUMERIC|TIMESTAMPS|NULLABLE_TEXT else "NO"
        need(col["type"]==typ and col["nullable"]==nullable,"SQL_SCHEMA_TYPE_OR_NULLABILITY",k)
        if k in NUMERIC:
            need(col["numeric_precision"] is None and col["numeric_scale"] is None,
                 "SQL_NUMERIC_ROUNDING_TYPMOD",k)
    return True


def db_compare(psql_args,stage_path,fields,flags,stderr_path):
    """Stream every DB row as JSON (Decimal from JSON NUMBER, explicit JSON null).
    No DB row-level export file; compare all 81 fields using source lineage order.
    """
    query=f"SELECT row_to_json(t) FROM {TABLE} t ORDER BY source_sha256,source_record_number"
    n=0; nulls=Counter(); numeric_checks=Counter()
    with stderr_path.open("wb") as err, stage_path.open(newline="",encoding="utf-8") as f:
        proc=subprocess.Popen(psql_args+["-qAt","-c","SET TIME ZONE 'UTC'","-c",query],
                              stdout=subprocess.PIPE,stderr=err,text=True,encoding="utf-8")
        try:
            for a,line in itertools.zip_longest(csv.DictReader(f,strict=True),proc.stdout):
                need(a is not None and line is not None,"DB_CSV_ROW_COUNT_MISMATCH")
                b=json.loads(line,parse_float=Decimal)
                need(set(b)==set(fields),"DB_JSON_FIELDS_MISMATCH")
                for k in fields:
                    val=b[k]; token=a[k]
                    if k in NUMERIC:
                        expected=csv_decimal(token,k)
                        need(val is None or type(val) in (int,Decimal),"DB_NUMERIC_JSON_TYPE_MISMATCH",k)
                        observed=None if val is None else Decimal(val)
                        need(observed==expected,"DB_CSV_DECIMAL_EXACT_MISMATCH",k)
                        numeric_checks[k]+=1
                        if val is None:nulls[k]+=1
                    elif k in TIMESTAMPS:
                        need((val is None)==(token=="") and parse_iso(val)==parse_iso(token),
                             "DB_CSV_TIMESTAMP_MISMATCH",k)
                    elif k in INTS|flags:
                        need(type(val) is int and val==int(token),"DB_CSV_INTEGER_MISMATCH",k)
                    else:
                        expected=None if k in NULLABLE_TEXT and token=="" else token
                        need(val==expected and (val is None or isinstance(val,str)),
                             "DB_CSV_TEXT_OR_NULL_MISMATCH",k)
                n+=1
            need(proc.wait()==0,"DB_STREAM_EXIT_NONZERO")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
    need(n==N and all(numeric_checks[k]==N for k in NUMERIC),"DB_FULL_COMPARISON_COUNT_MISMATCH")
    return {"rows":n,"fields_per_row":len(fields),"all_fields_equal":True,
            "exact_decimal_cells_checked":sum(numeric_checks.values()),
            "numeric_cells_by_field":dict(numeric_checks),
            "numeric_nulls":{k:nulls[k] for k in sorted(NUMERIC)}}
