"""Run only after full PA-05 acceptance tests actually succeed locally."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
from collections import defaultdict
from decimal import Decimal
from datetime import datetime, timezone

from gap_analysis import analyze
from make_outputs import make_outputs

ROOT=Path(__file__).resolve().parents[1]
EXPECTED={"raw":259415,"canonical":259411,"base":259106}
METRICS={"starts":"descriptive_month","energy_n":"energy","reported_n":"reported_total_duration",
         "active_n":"active_charging_duration","timestamp_n":"timestamp_duration"}
VALUES={"energy_kwh":"energy_n","reported_seconds":"reported_n","active_seconds":"active_n",
        "timestamp_seconds":"timestamp_n","recorded_fee":"fee_n"}
QUERIES=("annual_site","monthly_site","annual_fees","daily_2019","hourly_2019","weekday_2019")

def need(ok,msg):
    if not ok: raise RuntimeError("STOP: "+msg)
def read_json(p): return json.loads(p.read_text())
def write_json(p,data): p.write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def utcnow(): return datetime.now(timezone.utc).isoformat()
def write_csv(p,rows,fields=None):
    if fields is None: fields=list(rows[0]) if rows else []
    with p.open("x",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def sanitized(rows):
    # Keep aggregate counts; withhold small-cell amounts/duration totals.
    return [{k: ("" if k in VALUES and int(r[VALUES[k]])<5 else v) for k,v in r.items()} for r in rows]
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("pa05_run",type=Path)
    args=parser.parse_args()
    run=args.pa05_run.resolve()
    need(run.parent==(ROOT/"private/runs").resolve() and run.name.startswith("pa05."),"not a dedicated PA-05 run")
    gate=run/"private_ingestion_evidence"
    need((run/"run_status.log").read_text().strip().endswith("exit=0"),"PA-05 did not exit successfully")
    final=read_json(gate/"validation_report.json")
    report=read_json(gate/"ingestion_execution.json")
    cmp=read_json(gate/"postgres_full_record_validation.json")
    need(final["status"]==report["status"]=="INGESTION_PENDING_INDEPENDENT_REVIEW" and
         final["rows"]==EXPECTED["raw"] and final["canonical"]==EXPECTED["canonical"] and
         final["base"]==EXPECTED["base"] and final["schema_81_fields_verified"] and
         final["pa04_all_12_metrics_and_years_equal"] and final["primary_key_repeat_rejected_23505"] and
         final["sql_before_after_equal"] and cmp["all_fields_equal"] and cmp["rows"]==259415 and
         cmp["fields_per_row"]==81 and cmp["exact_decimal_cells_checked"]==2594150,
         "PA-05 validation incomplete")
    db=final["database"]
    need(re.fullmatch(r"chargeflow_pa05_[a-z0-9]{8,20}",db),"unexpected database name")
    # Private Unix socket and read-only transactions. No new tables, edits or replay.
    need(os.environ.get("PGHOST","").startswith("/tmp/chargeflow-pa05.") and
         os.environ.get("PGUSER")=="chargeflow_app" and not os.environ.get("PGSERVICE") and
         not os.environ.get("PGHOSTADDR"),"not verified local app connection")
    env=dict(os.environ,PGOPTIONS="-c default_transaction_read_only=on -c timezone=UTC",PGCLIENTENCODING="UTF8",
             PGCONNECT_TIMEOUT="5",PYTHONTZPATH="")
    psql=["psql","-X","-w","-q","-v","ON_ERROR_STOP=1","-d",db]
    steps=[]
    def query(name, path=None, sql=None, csv_mode=True):
        argv=psql+(["--csv"] if csv_mode else ["-At"])+(["-f",str(path)] if path else ["-c",sql])
        step={"name":name,"command":[a.replace(str(ROOT),"<PROJECT>") for a in argv],"started_utc":utcnow()}
        steps.append(step)
        out=subprocess.run(argv,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8")
        step.update(ended_utc=utcnow(),exit_code=out.returncode)
        need(out.returncode==0,"SQL failed at "+name+"; no row-level error text exported")
        return list(csv.DictReader(io.StringIO(out.stdout))) if csv_mode else out.stdout
    out=run/"portfolio_results"
    need(not out.exists(),"results path already exists; preserve previous run")
    out.mkdir(mode=0o700)
    started=utcnow()
    try:
        # Ensure the validated DB is still the one being analyzed.
        check=json.loads(query("recheck_approved_sql",ROOT/"approved/pa05/validation.sql",csv_mode=False))
        need(check==read_json(gate/"sql_after_repeat.json"),"database changed after PA-05")
        role=query("verify_private_role",sql="SELECT current_user = 'chargeflow_app' AND NOT rolsuper AND inet_server_addr() IS NULL AND current_setting('listen_addresses') = '' FROM pg_roles WHERE rolname=current_user",csv_mode=False)
        need(role.strip()=="t","database connection not private non-superuser")
        tables={n:query(n,ROOT/"sql"/(n+".sql")) for n in QUERIES}
        accepted={}
        with (ROOT/"evidence/pa04/metric_exclusion_counts.csv").open(newline="") as f:
            for r in csv.DictReader(f): accepted[r["period"],r["metric"]]=int(r["eligible"])
        ann,month,fees=tables["annual_site"],tables["monthly_site"],tables["annual_fees"]
        global_ann=[r for r in ann if r["scope_key"]=="ALL"]
        global_month=[r for r in month if r["scope_key"]=="ALL"]
        need({r["year"] for r in global_ann}=={str(y) for y in range(2011,2021)},"historical period differs")
        for annual in global_ann:
            y=annual["year"]
            m=[r for r in global_month if r["year"]==y]
            for col,flag in METRICS.items():
                need(int(annual[col])==accepted[y,flag]==sum(int(x[col]) for x in m),f"{y} {col} count mismatch")
            for val, n in VALUES.items():
                if val=="recorded_fee": continue
                need(sum(Decimal(x[val]) for x in m if x[val])==Decimal(annual[val] or "0") and (bool(annual[val]) == (int(annual[n])>0)),f"{y} {val} monthly sum mismatch")
            need(sum(int(x["fee_n"]) for x in fees if x["scope_key"]=="ALL" and x["year"]==y)==accepted[y,"fee_by_currency"],f"{y} fee count mismatch")
            need(sum(int(x["starts"]) for x in ann if x["scope_key"]!="ALL" and x["year"]==y)==accepted[y,"descriptive_location"],f"{y} location count mismatch")
            need(sum(int(x["energy_n"]) for x in ann if x["scope_key"]!="ALL" and x["year"]==y)==accepted[y,"energy_by_location"],f"{y} location energy count mismatch")
        # Exact aggregate reconciliation for every site/year, not merely all-site totals.
        month_index=defaultdict(list)
        for x in month: month_index[x["year"],x["scope_key"],x["scope_label"]].append(x)
        for x in ann:
            matches=month_index[x["year"],x["scope_key"],x["scope_label"]]
            need(bool(matches),"missing monthly site group")
            for col in METRICS:
                need(int(x[col])==sum(int(m[col]) for m in matches),"site/year metric count mismatch")
            for col,n in VALUES.items():
                if col=="recorded_fee": continue
                need(Decimal(x[col] or "0")==sum(Decimal(m[col]) for m in matches if m[col])
                     and (bool(x[col])==(int(x[n])>0)),"site/year numeric rollup mismatch")
        for col,flag in METRICS.items():
            need(sum(int(x[col]) for x in global_ann)==accepted["ALL",flag],col+" full historical count mismatch")
        need(sum(int(x["fee_n"]) for x in fees if x["scope_key"]=="ALL")==accepted["ALL","fee_by_currency"],"historical fee count mismatch")
        for n in ("daily_2019","hourly_2019","weekday_2019"):
            need(sum(int(x["starts"]) for x in tables[n])==accepted["2019","descriptive_month"],n+" reconciliation")
        # Preserve aggregate CSV values as exact PostgreSQL decimal strings;
        # no individual session values are exported. Withhold amounts for n<5.
        for n,rows in tables.items(): write_csv(out/(n+".csv"),sanitized(rows))
        # Target-only private query; not exported, and discarded after aggregation.
        gap=analyze(query("target_gap_private_in_memory",ROOT/"sql/target_gap_private.sql"),
                    read_json(ROOT/"evidence/pa03/accepted_pa03.json"))
        write_json(out/"recorded_gap_summary.json",gap)
        # Milestone 4/5 gate precedes outputs.
        write_json(out/"analytical_validation.json",{
            "status":"PASS","database_preanalysis_recheck":"exact match to PA-05 after-repeat SQL",
            "annual_monthly_global_counts":"matched accepted PA-04 per year and total",
            "site_start_and_energy_counts":"matched accepted PA-04 per year; all site-year monthly counts and amounts reconcile",
            "fee_counts":"matched per year and total (currency kept separate)",
            "2019_daily_hourly_weekday_counts":"each matched accepted 2019 starts",
            "gap_status":gap["status"],"privacy":"No individual records; numeric aggregates with n<5 withheld in exported tables."})
        make_outputs(out,tables,gap,final)
        write_json(out/"analysis_execution_manifest.json",{
            "status":"PASS_PENDING_MILESTONE_REVIEW","started_utc":started,"finished_utc":utcnow(),
            "queries":steps,"outputs_sha256":{p.relative_to(out).as_posix():sha(p) for p in out.rglob("*") if p.is_file()},
            "scope":"Descriptive historical analysis and gated recorded-gap thresholds only. No scheduling replay, deployment or synthetic data.",
        })
        print("Portfolio results generated:",out)
    except Exception:
        # Preserve partial private result, no package exported after failure.
        write_json(out/"analysis_failure.json",{"status":"STOP_PARTIAL_NOT_FOR_RELEASE","steps":steps,"finished_utc":utcnow()})
        raise
if __name__=="__main__":
    main()
