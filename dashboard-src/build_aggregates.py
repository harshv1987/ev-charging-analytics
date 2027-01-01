"""Presentation-only independent reproduction of approved SQL aggregates from exact PA-04 staging.
No row-level data is written. Run on the approved private input; no PostgreSQL edits."""
import argparse,csv,hashlib,json,sys
from collections import Counter, defaultdict
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
SHA="f0f8b59bf3e58004bb604967ccb1af67dacf85e0b783e9bce8cc240e675a8486"
KEYS={"PORT-44003f10a1fb509e","PORT-a984f972ee361cca","PORT-28d0f94a5cfdc3aa"}
Z=ZoneInfo("America/Los_Angeles")
MEASURES=[("energy_n","energy_kwh","eligible_energy","energy_kwh"),("reported_n","reported_seconds","eligible_reported_total_duration","reported_total_seconds"),("active_n","active_seconds","eligible_active_charging_duration","reported_charging_seconds"),("timestamp_n","timestamp_seconds","eligible_timestamp_duration","timestamp_elapsed_seconds")]
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def write_csv(p,rows):
    if not rows:return
    with p.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def serial(r):
    return {k:str(v) if isinstance(v,Decimal) else v for k,v in r.items()}
def main():
    p=argparse.ArgumentParser();p.add_argument("staging",type=Path);p.add_argument("project",type=Path);p.add_argument("output",type=Path);a=p.parse_args()
    assert sha(a.staging)==SHA,"Approved staging hash mismatch"
    sys.path.insert(0,str(a.project/"analytics"));from gap_analysis import analyze
    evidence=a.project/"evidence/pa04/metric_exclusion_counts.csv"
    accepted=list(csv.DictReader(evidence.open()))
    flags={x["metric"] for x in accepted}
    counts=Counter();raw=0;canonical=0;base=0
    ann=defaultdict(Counter);mon=defaultdict(Counter);fees=defaultdict(Counter);daily=Counter();hours=Counter();week=Counter();private_gap=[]
    for r in csv.DictReader(a.staging.open(newline="",encoding="utf-8")):
        raw+=1;canonical+=int(r["canonical_record"]);base+=int(r["analytic_base"])
        d=r["recorded_pacific_start_month"];y=d[:4]
        for f in flags:
            if r["eligible_"+f]=="1":
                counts["ALL",f]+=1;counts[y,f]+=1
        if r["recorded_port_key"] in KEYS:private_gap.append(r)
        if not d:continue
        if y=="2019" and r["eligible_descriptive_month"]=="1":
            t=datetime.fromisoformat(r["start_utc"]).astimezone(Z);daily[t.date().isoformat()]+=1;hours[t.hour]+=1;week[t.isoweekday()]+=1
        scopes=[("ALL","All recorded sites")]
        if r["eligible_descriptive_location"]=="1":
            k=r["recorded_site_key"]
            label=", ".join(r[x] for x in ("station_address","station_city","station_state","station_postal_code") if r[x]!="")+" ["+k+"]"
            scopes.append((k,label))
        for k,label in scopes:
            groups=(ann[(int(y),k,label)],mon[(int(y),int(d[5:]),k,label)])
            for target in groups:
                target["starts"]+=int(r["eligible_descriptive_month"])
                for n,v,f,src in MEASURES:
                    if r[f]=="1" and (n!="energy_n" or k=="ALL" or r["eligible_energy_by_location"]=="1"):
                        target[n]+=1;target[v]+=Decimal(r[src])
            if r["eligible_fee_by_currency"]=="1":
                fee=fees[(int(y),k,label,r["currency"])];fee["fee_n"]+=1;fee["recorded_fee"]+=Decimal(r["fee"])
    assert (raw,canonical,base)==(259415,259411,259106)
    assert all(counts[x["period"],x["metric"]]==int(x["eligible"]) for x in accepted)
    assert sum(daily.values())==sum(hours.values())==sum(week.values())==counts["2019","descriptive_month"]
    # All annual values reconcile exactly to monthly BEFORE applying existing release rule.
    for (y,k,label),v in ann.items():
        rolled=Counter()
        for m in range(1,13):rolled.update(mon.get((y,m,k,label),{}))
        assert v==rolled,(y,k)
    for (y,k,label),v in ann.items():
        if k=="ALL":
            for n,f in (("starts","descriptive_month"),("energy_n","energy"),("reported_n","reported_total_duration"),("active_n","active_charging_duration"),("timestamp_n","timestamp_duration")):
                assert v[n]==counts[str(y),f]
            assert sum(x["fee_n"] for key,x in fees.items() if key[:3]==(y,k,label))==counts[str(y),"fee_by_currency"]
    y19=ann[(2019,"ALL","All recorded sites")]
    assert y19["starts"]==47731 and round(y19["energy_kwh"],1)==Decimal("437690.3") and round(y19["reported_seconds"]/Decimal(y19["reported_n"])/60,1)==Decimal("134.8")
    assert max(hours,key=hours.get)==12
    assert max((key for key in mon if key[0]==2019 and key[2]=="ALL"),key=lambda k:mon[k]["starts"])[1]==10
    assert sha(a.staging)==SHA
    def rows(groups,monthly=False):
        result=[]
        for key,v in sorted(groups.items()):
            y,*rest=key
            m=rest.pop(0) if monthly else None
            k,label=rest
            r={"year":y,**({"month":m} if monthly else {}),"scope_key":k,"scope_label":label,"starts":v["starts"]}
            for n,val,_,_ in MEASURES:r[n]=v[n];r[val]=str(v[val]) if v[n]>=5 else None
            result.append(r)
        return result
    gap=analyze(private_gap,json.loads((a.project/"evidence/pa03/accepted_pa03.json").read_text()))
    data={"annual":rows(ann),"monthly":rows(mon,True),"fees":[{"year":y,"scope_key":k,"scope_label":label,"currency":c,"fee_n":v["fee_n"],"recorded_fee":str(v["recorded_fee"]) if v["fee_n"]>=5 else None} for (y,k,label,c),v in sorted(fees.items())],
        "daily":[{"bucket":k,"starts":v} for k,v in sorted(daily.items())],"hourly":[{"bucket":k,"starts":v} for k,v in sorted(hours.items())],"weekday":[{"bucket":k,"starts":v} for k,v in sorted(week.items())],
        "gap":gap,"quality":[{"period":x["period"],"metric":x["metric"],"eligible":int(x["eligible"]),"excluded":int(x["excluded"]),"raw":int(x["raw"])} for x in accepted]}
    a.output.mkdir(parents=True,exist_ok=True)
    for n in ("annual","monthly","fees","daily","hourly","weekday","quality"):write_csv(a.output/(n+".csv"),data[n])
    threshold=[{"recorded_port_key":x["recorded_port_key"],**t,"coverage_pct":x["coverage_pct"]} for x in gap["ports"] for t in x["thresholds"]]
    write_csv(a.output/"gap_thresholds.csv",threshold)
    (a.output/"recorded_gap_summary.json").write_text(json.dumps(gap,indent=2))
    report={"status":"PASS","staging_sha256":SHA,"raw":raw,"canonical":canonical,"base":base,"PA04_global_and_annual_counts_matched":len(accepted),"annual_monthly_exact_before_suppression":True,"2019_reported_Codex_KPIs_matched":True,"gap_status":gap["status"],"scope":"Independent Python reproduction of reviewed SQL logic from approved staging. No local Mac database accessed; not a new PA05 ingestion.","files":{x.name:sha(x) for x in a.output.glob("*.csv")}}
    (a.output/"dashboard_validation.json").write_text(json.dumps(report,indent=2))
    (a.output/"dashboard_data.json").write_text(json.dumps(data,separators=(",",":"),allow_nan=False))
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
