"""CR-01-PA-05 PROPOSAL ONLY. No execution without explicit approval.
Local PostgreSQL via psql/createdb (no extra database driver).
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import validate_numeric_pa05 as v


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def write_json(path, data):
    path.write_text(json.dumps(data,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def safe_local_connection(db):
    v.need(re.fullmatch(r"chargeflow_pa05_[a-z0-9]{8,20}",db) is not None,
           "UNSAFE_DATABASE_NAME")
    host=os.environ.get("PGHOST","")
    v.need(host in ("localhost","127.0.0.1","::1") or (host.startswith("/") and "," not in host),
           "NOT_EXPLICIT_LOCAL_PGHOST")
    v.need(not os.environ.get("PGHOSTADDR") or os.environ["PGHOSTADDR"] in ("127.0.0.1","::1"),
           "NONLOCAL_PGHOSTADDR")
    v.need(not os.environ.get("PGSERVICE"),"PGSERVICE_NOT_ALLOWED")
    v.need(os.environ.get("PGUSER") and os.environ.get("PGPORT","").isdigit(),
           "MISSING_LOCAL_POSTGRES_CONFIG")
    os.environ["PGCLIENTENCODING"]="UTF8"
    os.environ["PGCONNECT_TIMEOUT"]="5"


def run(args):
    safe_local_connection(args.database)
    output=args.output.resolve()
    v.need(not output.exists(),"OUTPUT_DIRECTORY_ALREADY_EXISTS")
    output.mkdir(mode=0o700,parents=False,exist_ok=False)
    steps=[]
    report={"action":"CR-01-PA-05","status":"STARTED","database":args.database,
            "started_utc":now(),"steps":steps}
    def save():
        write_json(output/"ingestion_execution.json",report)
    def cmd(argv,label,stdout_file,stderr_file,expect_duplicate=False):
        entry={"command":argv,"label":label,"started_utc":now(),
               "stdout":stdout_file.name,"stderr_private":stderr_file.name}
        steps.append(entry)
        save()
        with stdout_file.open("wb") as out,stderr_file.open("wb") as err:
            completed=subprocess.run(argv,stdout=out,stderr=err,check=False)
        entry.update({"ended_utc":now(),"exit_code":completed.returncode})
        if expect_duplicate:
            # Exact expected failure: PK SQLSTATE 23505 and named primary key.
            # Do not distribute this raw stderr: it can include private lineage.
            stderr=stderr_file.read_text(encoding="utf-8",errors="replace")
            entry["expected_repeat_rejection"]=(completed.returncode!=0 and
                                  "23505" in stderr and "analytical_staging_pk" in stderr)
            save()
            v.need(entry["expected_repeat_rejection"],"REPEAT_NOT_REJECTED_BY_EXPECTED_PK")
        else:
            save()
            v.need(completed.returncode==0,"UNEXPECTED_COMMAND_EXIT",label)
        return entry
    try:
        fields,flags,metrics,accepted,cleaning=v.read_evidence(args.evidence)
        # Independent numerical/source validation BEFORE any database creation.
        src=v.source_validate(args.raw,args.staging,fields,flags,metrics,accepted,cleaning)
        write_json(output/"source_numeric_validation.json",src)
        report["source_staging_prechecked"]=True
        save()

        # New database only: createdb fails if it already exists. No DROP,
        # TRUNCATE, overwrite, or existing-database reuse.
        cmd(["createdb","-w","--maintenance-db=postgres","--template=template0",args.database],
            "create_new_private_database",output/"createdb.stdout",output/"createdb.stderr")
        psql=["psql","-X","-w","-v","ON_ERROR_STOP=1","-v","VERBOSITY=verbose",
              "-d",args.database]
        cmd(psql+["-qAt","-c","SELECT version()"],"server_version",
            output/"postgresql_version.txt",output/"version.stderr")
        # Only exact reviewed private path; generate COPY meta-command from
        # verified dictionary order. No temporary table or hidden upsert.
        stage=str(args.staging.resolve())
        v.need(not any(x in stage for x in ("'","\n","\r","\\","\x00")),
               "UNSAFE_COPY_PATH")
        raw_text=[k for k in fields if k not in v.NUMERIC|v.TIMESTAMPS|v.INTS|flags|v.NULLABLE_TEXT]
        copy=("\\copy "+v.TABLE+" ("+", ".join(fields)+") FROM '"+stage+
              "' WITH (FORMAT csv, HEADER true, NULL '', FORCE_NOT_NULL ("+
              ", ".join(raw_text)+"))\n")
        load=output/"approved_copy.sql";load.write_text(copy,encoding="utf-8")
        write_json(output/"copy_columns.json",{"columns_in_order":fields,
                    "preserve_empty_text_tokens":raw_text,"blank_to_null":sorted(v.NUMERIC|v.TIMESTAMPS|v.NULLABLE_TEXT)})
        # DDL, privileges, COPY and deferred self-FK all in one transaction.
        # REVOKE applies only to the newly created dedicated database.
        cmd(psql+["--single-transaction","-c","REVOKE CONNECT ON DATABASE "+args.database+" FROM PUBLIC",
                  "-f",str(args.schema.resolve()),"-f",str(load)],
            "transactional_schema_and_copy",output/"load.stdout",output/"load.stderr")
        def sql_check(label):
            outfile=output/f"{label}.json"
            cmd(psql+["-qAt","-f",str(args.validation_sql.resolve())],label,
                outfile,output/f"{label}.stderr")
            result=json.loads(outfile.read_text())
            v.compare_sql(result,fields,flags,metrics,src)
            return result
        before=sql_check("sql_before_repeat")
        # Repeat COPY transaction is deliberately expected to fail on PK.
        # psql ON_ERROR_STOP + --single-transaction rolls back; no data repair.
        cmd(psql+["--single-transaction","-f",str(load)],"expected_duplicate_key_repeat",
            output/"repeat.stdout",output/"repeat.stderr",expect_duplicate=True)
        after=sql_check("sql_after_repeat")
        v.need(after==before,"SQL_VALIDATION_CHANGED_AFTER_REPEAT")
        # Read every imported row and compare all 81 fields, including exact
        # Decimal comparison and null distinctions. No row export file.
        stream= {"label":"full_database_stream_comparison",
                 "command":psql+["-qAt","-c","SET TIME ZONE 'UTC'","-c",
                   f"SELECT row_to_json(t) FROM {v.TABLE} t ORDER BY source_sha256,source_record_number"],
                 "started_utc":now()}
        steps.append(stream);save()
        compared=v.db_compare(psql,args.staging,fields,flags,output/"full_compare.stderr")
        stream.update({"ended_utc":now(),"exit_code":0});save()
        v.need(compared["numeric_nulls"]==src["numeric_nulls"],"FULL_COMPARE_NULL_TOTAL_MISMATCH")
        write_json(output/"postgres_full_record_validation.json",compared)
        v.need(v.sha(args.raw)==v.SOURCE and v.sha(args.staging)==v.STAGING,
               "SOURCE_OR_STAGE_POSTCHECK_MISMATCH")
        for name,expected in v.HASHES.items():
            v.need(v.sha(args.evidence/name)==expected,"ACCEPTED_EVIDENCE_POSTCHECK_MISMATCH",name)
        final={"status":"INGESTION_PENDING_INDEPENDENT_REVIEW","database":args.database,
               "rows":v.N,"canonical":259411,"base":259106,"source_sha256_before_after":v.SOURCE,
               "staging_sha256_before_after":v.STAGING,"pa04_all_12_metrics_and_years_equal":True,
               "primary_key_repeat_rejected_23505":True,"sql_before_after_equal":True,
               "full_source_numeric":src["numeric_source_comparisons"],
               "numeric_and_nulls_exact_in_db":compared,"schema_81_fields_verified":True,
               "warning":"No business analysis, gap pairs, replay, or dashboard executed. Database and all raw logs private."}
        write_json(output/"validation_report.json",final)
        report.update({"status":final["status"],"ended_utc":now()});save()
        print(json.dumps({"status":final["status"],"rows":v.N,"database":args.database}))
    except Exception:
        report.update({"status":"STOP_UNAPPROVED_PARTIAL_OUTPUT","ended_utc":now()});save()
        # Leave isolated database and partial files private; do not drop/retry.
        raise


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--raw",type=Path,required=True)
    p.add_argument("--staging",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--schema",type=Path,required=True)
    p.add_argument("--validation-sql",type=Path,required=True)
    p.add_argument("--database",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--approval-id",required=True)
    a=p.parse_args()
    if a.approval_id!="CR-01-PA-05-APPROVED":
        print("STOP: explicit CR-01-PA-05 approval required.",file=sys.stderr)
        return 2
    try:
        run(a);return 0
    except v.ReviewStop as exc:
        print("STOP: "+exc.code+(" ["+exc.field+"]" if exc.field else ""),file=sys.stderr)
        return 1
    except Exception as exc:
        print("STOP: "+type(exc).__name__+"; do not use partial output.",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
