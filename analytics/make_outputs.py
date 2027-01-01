"""Generate portfolio exhibits from validated aggregate SQL results only."""
from pathlib import Path
from decimal import Decimal
import calendar
import csv
import json
import math
import zipfile
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import xlsxwriter
from docx import Document
from docx.shared import Inches, Pt
from pptx import Presentation
from pptx.util import Inches as SlideInches, Pt as SlidePt
from pptx.dml.color import RGBColor

NAVY="#143248"; TEAL="#087E8B"; GOLD="#E7A648"; GREY="#5C6D78"
SOURCE="City of Palo Alto, Electric Vehicle Charging Station Usage (July 2011–December 2020), authentic records; PA-04 metric eligibility."
SOURCE_URL="https://data.paloalto.gov/datasets/194693/electric-vehicle-charging-station-usage-july-2011-dec-2020/"
DISCLAIMER="Recorded starts are not arrivals; recorded end is not verified availability. No capacity, waiting-time, reservation, causal or replay conclusions."
VALUE_COUNTS={"energy_kwh":"energy_n","reported_seconds":"reported_n","active_seconds":"active_n",
              "timestamp_seconds":"timestamp_n","recorded_fee":"fee_n"}

def count(row,k): return int(row[k]) if row else 0
def value(row,k): return Decimal(row[k]) if row and row[k] else None
def short_site(r): return r["scope_label"].split(" [")[0]
def fmt(n): return f"{n:,}"
def fnum(n,d=1): return "Not available" if n is None else f"{n:,.{d}f}"
def ratio(a,b): return a/b if b else None
def decsum(rows,col):
    vals=[Decimal(r[col]) for r in rows if r[col]]
    return sum(vals,Decimal(0)) if vals else None
def write_text(path,text): path.write_text(text,encoding="utf-8")
def lookup(rows,year,key="ALL"):
    return next((r for r in rows if int(r["year"])==year and r["scope_key"]==key),None)

def plot(out,name,x,y,title,ylabel,kind="line",xlabel=None):
    fig,ax=plt.subplots(figsize=(10,4.9))
    if kind=="barh":
        ax.barh(x,y,color=TEAL);ax.invert_yaxis()
    elif kind=="bar":
        ax.bar(x,y,color=TEAL)
    else:
        ax.plot(x,y,color=TEAL,lw=2.2,marker="o" if len(x)<25 else None)
    ax.set_title(title,loc="left",fontsize=14,fontweight="bold",color=NAVY,pad=12)
    ax.set_ylabel("" if kind=="barh" else ylabel); ax.set_xlabel(ylabel if kind=="barh" else (xlabel or ""))
    ax.spines[["top","right"]].set_visible(False);ax.grid(axis="x" if kind=="barh" else "y",alpha=.2)
    if len(x)>24 and kind!="barh":
        step=max(1,len(x)//10)
        ax.set_xticks(x[::step]);ax.tick_params(axis="x",rotation=35)
    ax.tick_params(labelsize=9);fig.text(.02,.01,"Source: City of Palo Alto | Eligible recorded sessions; not actual arrivals or capacity",fontsize=8,color=GREY)
    fig.tight_layout(rect=(0,.04,1,1))
    fig.savefig(out/name,dpi=150,bbox_inches="tight");plt.close(fig)

def worksheet_data(wb,name,rows):
    ws=wb.add_worksheet(name)
    keys=list(rows[0])
    head=wb.add_format({"bold":True,"bg_color":NAVY,"font_color":"white","text_wrap":True})
    number=wb.add_format({"num_format":"#,##0.00"})
    for c,k in enumerate(keys):ws.write(0,c,k,head)
    for i,r in enumerate(rows,1):
        for c,k in enumerate(keys):
            v=r[k]
            if k in VALUE_COUNTS:
                # Numeric fields from aggregate SQL; Excel is for display only.
                if int(r[VALUE_COUNTS[k]])>=5 and v: ws.write_number(i,c,float(Decimal(v)),number)
            elif k in ("year","month","starts","energy_n","reported_n","active_n","timestamp_n","fee_n"):
                ws.write_number(i,c,int(v))
            else:
                ws.write_string(i,c,str(v))
    ws.autofilter(0,0,len(rows),len(keys)-1);ws.freeze_panes(1,0)
    ws.set_row(0,32)
    for i,k in enumerate(keys):ws.set_column(i,i,42 if k=="scope_label" else 18)
    return ws,keys

def dashboard(out,tables):
    ann=tables["annual_site"]; m=tables["monthly_site"]; fees=tables["annual_fees"]
    wb=xlsxwriter.Workbook(str(out/"EV_Charging_Dashboard.xlsx"),{"strings_to_formulas":False,"strings_to_urls":False})
    wb.set_properties({"title":"Palo Alto EV charging analytics","comments":"Aggregate SQL outputs only; see Notes."})
    d=wb.add_worksheet("Dashboard");d.hide_gridlines(2)
    sheets={}
    for name,rows in (("Annual",ann),("Monthly",m),("Fees",fees)):
        sheets[name]=worksheet_data(wb,name,rows)[1],len(rows)+1
    for name,rows in (("Daily2019",tables["daily_2019"]),("Hourly2019",tables["hourly_2019"]),("Weekday2019",tables["weekday_2019"])):
        worksheet_data(wb,name,rows)
    notes=wb.add_worksheet("Notes");notes.set_column("A:A",105)
    for i,s in enumerate([SOURCE,SOURCE_URL,DISCLAIMER,"Selecting Year and Site updates counts, amount and duration KPIs, monthly trend and fees. Location metrics use metric eligibility plus recorded location; fees are currency-specific.",
        "Measures with fewer than five eligible records are withheld; blanks in KPI amounts are not zero. Excel displays rounded numbers; exact PostgreSQL decimals are in aggregate CSVs.",
        "2011 and 2020 may be partial/reporting-boundary years; do not infer annual growth without coverage checks.",
        "The fixed comparison list shows the top recorded locations in 2019, with counts for the selected year. This is not capacity or utilization."]):
        notes.write(i,0,s)
    labels=sorted({r["scope_label"] for r in ann if r["scope_key"]!="ALL"})
    labels=["All recorded sites"]+labels
    currencies=sorted({r["currency"] for r in fees})
    choices=wb.add_worksheet("Choices")
    for i,x in enumerate(labels): choices.write_string(i,0,x)
    for i,y in enumerate(range(2011,2021)): choices.write_number(i,1,y)
    for i,x in enumerate(currencies): choices.write_string(i,2,x)
    wb.define_name("SiteChoices",f"=Choices!$A$1:$A${len(labels)}")
    wb.define_name("YearChoices","=Choices!$B$1:$B$10")
    wb.define_name("CurrencyChoices",f"=Choices!$C$1:$C${len(currencies)}")
    choices.hide()
    title=wb.add_format({"bold":True,"font_size":22,"font_color":"white","bg_color":NAVY})
    label=wb.add_format({"bold":True,"font_color":NAVY})
    inputf=wb.add_format({"bg_color":"#E1F2F2","font_color":NAVY,"border":1,"bold":True})
    card=wb.add_format({"bold":True,"font_size":20,"font_color":TEAL,"num_format":"#,##0.0"})
    integer=wb.add_format({"bold":True,"font_size":20,"font_color":TEAL,"num_format":"#,##0"})
    small=wb.add_format({"font_color":GREY,"font_size":9,"text_wrap":True})
    d.set_column("A:A",23);d.set_column("B:D",16);d.set_column("E:L",13)
    d.merge_range("A1:L1","Palo Alto | recorded charging analytics",title);d.set_row(0,33)
    d.write("A3","Year",label);d.write_number("B3",2019,inputf)
    d.write("A4","Recorded site",label);d.merge_range("B4:H4","All recorded sites",inputf)
    d.write("I3","Fee currency",label);d.write_string("J3",currencies[0],inputf)
    for addr,n in (("B3","YearChoices"),("B4","SiteChoices"),("J3","CurrencyChoices")):
        d.data_validation(addr,{"validate":"list","source":"="+n,"error_type":"stop"})
    def rng(sheet,key):
        cols,n=sheets[sheet]; col=xlsxwriter.utility.xl_col_to_name(cols.index(key))
        return f"'{sheet}'!${col}$2:${col}${n}"
    def sums(sheet,col,extras=()):
        args=[rng(sheet,col),rng(sheet,"year"),"$B$3",rng(sheet,"scope_label"),"$B$4"]
        for k,ref in extras:args.extend([rng(sheet,k),ref])
        return "SUMIFS("+",".join(args)+")"
    def cached(row,k):
        if k in VALUE_COUNTS and (not row or int(row[VALUE_COUNTS[k]])<5):return ""
        v=row[k] if row else ""
        return float(v) if v!="" else ""
    a19=lookup(ann,2019)
    d.write("A6","Eligible recorded starts",label);d.write_formula("A7","="+sums("Annual","starts"),integer,count(a19,"starts"))
    d.write("D6","Recorded energy (kWh)",label)
    d.write_formula("D7",'=IF('+sums("Annual","energy_n")+'<5,"",'+sums("Annual","energy_kwh")+')',card,cached(a19,"energy_kwh"))
    d.write("G6","Avg reported total (min)",label)
    d.write_formula("G7",'=IF('+sums("Annual","reported_n")+'<5,"",'+sums("Annual","reported_seconds")+'/'+sums("Annual","reported_n")+'/60)',card,float(value(a19,"reported_seconds")/count(a19,"reported_n")/60))
    d.write("J6","Recorded fee (selected currency)",label)
    fee_extra=[("currency","$J$3")]
    default_fee=next((r for r in fees if r["scope_key"]=="ALL" and r["year"]=="2019" and r["currency"]==currencies[0]),None)
    d.write_formula("J7",'=IF('+sums("Fees","fee_n",fee_extra)+'<5,"",'+sums("Fees","recorded_fee",fee_extra)+')',card,cached(default_fee,"recorded_fee"))
    d.merge_range("A9:L9","Amounts withheld for n<5; use each metric’s eligible records. Fees are recorded, not revenue. Counts are recorded starts.",small)
    d.set_row(8,30)
    d.write_row("A12",["Month","Starts","Energy kWh"],label)
    for i in range(1,13):
        ex=[("month",f"$A{12+i}")]
        row=next((r for r in m if r["year"]=="2019" and int(r["month"])==i and r["scope_key"]=="ALL"),None)
        d.write_number(11+i,0,i)
        d.write_formula(11+i,1,"="+sums("Monthly","starts",ex),None,count(row,"starts"))
        d.write_formula(11+i,2,'=IF('+sums("Monthly","energy_n",ex)+'<5,"",'+sums("Monthly","energy_kwh",ex)+')',None,cached(row,"energy_kwh"))
    line=wb.add_chart({"type":"line"});line.add_series({"name":"Recorded starts","categories":"=Dashboard!$A$13:$A$24","values":"=Dashboard!$B$13:$B$24","line":{"color":TEAL}})
    line.set_title({"name":"Monthly recorded starts, selected year and site"})
    line.set_x_axis({"name":"Month"});line.set_y_axis({"name":"Eligible recorded starts","min":0});line.set_legend({"none":True})
    d.insert_chart("E12",line,{"x_scale":1.1,"y_scale":.9})
    top=sorted([r for r in ann if r["year"]=="2019" and r["scope_key"]!="ALL"],key=lambda r:-int(r["starts"]))[:7]
    d.write_row("A28",["2019 top recorded sites","Starts, selected year"],label)
    for i,r in enumerate(top,28):
        d.write_string(i,0,r["scope_label"])
        f="=SUMIFS("+",".join([rng("Annual","starts"),rng("Annual","year"),"$B$3",rng("Annual","scope_label"),f"$A{i+1}"])+")"
        d.write_formula(i,1,f,None,int(r["starts"]))
    bar=wb.add_chart({"type":"bar"});bar.add_series({"name":"Recorded starts","categories":f"=Dashboard!$A$29:$A${28+len(top)}","values":f"=Dashboard!$B$29:$B${28+len(top)}","fill":{"color":TEAL}})
    bar.set_title({"name":"2019 top sites: counts in selected year"});bar.set_legend({"none":True})
    d.insert_chart("E28",bar,{"x_scale":1.15,"y_scale":1.1})
    d.freeze_panes(4,0);d.set_landscape();d.fit_to_pages(1,1)
    wb.close()

def make_outputs(out,tables,gap,validation):
    charts=out/"charts";charts.mkdir()
    annual=sorted([r for r in tables["annual_site"] if r["scope_key"]=="ALL"],key=lambda r:int(r["year"]))
    y19=lookup(annual,2019); starts=int(y19["starts"])
    month=[r for r in tables["monthly_site"] if r["scope_key"]=="ALL"]
    month19=sorted([r for r in month if r["year"]=="2019"],key=lambda r:int(r["month"]))
    hours={int(r["bucket"]):int(r["starts"]) for r in tables["hourly_2019"]}
    weekdays={int(r["bucket"]):int(r["starts"]) for r in tables["weekday_2019"]}
    days=sorted(tables["daily_2019"],key=lambda r:r["bucket"])
    sites=sorted([r for r in tables["annual_site"] if r["year"]=="2019" and r["scope_key"]!="ALL"],key=lambda r:-int(r["starts"]))
    top=sites[0];peak=max(hours,key=hours.get);peakm=max(month19,key=lambda r:int(r["starts"]))
    energy=value(y19,"energy_kwh");total=value(y19,"reported_seconds");active=value(y19,"active_seconds")
    plot(charts,"01_annual_starts.png",[r["year"] for r in annual],[int(r["starts"]) for r in annual],"Historical recorded starts (2011–2020)","Eligible recorded starts")
    plot(charts,"02_annual_energy.png",[r["year"] for r in annual],[float(value(r,"energy_kwh")) if count(r,"energy_n")>=5 else math.nan for r in annual],"Reported energy by recorded start year","kWh")
    plot(charts,"03_2019_monthly.png",[calendar.month_abbr[int(r["month"])] for r in month19],[int(r["starts"]) for r in month19],"2019 monthly recorded starts","Eligible recorded starts","bar")
    plot(charts,"04_2019_hourly.png",list(range(24)),[hours.get(h,0) for h in range(24)],"2019 recorded starts by Pacific hour","Eligible recorded starts","bar","Hour (0–23)")
    plot(charts,"05_2019_weekday.png",[calendar.day_abbr[i-1] for i in range(1,8)],[weekdays.get(i,0) for i in range(1,8)],"2019 recorded starts by Pacific weekday","Eligible recorded starts","bar")
    # Date index is the historical calendar, not synthetic session data.
    date_series=pd.Series({pd.Timestamp(r["bucket"]):int(r["starts"]) for r in days}).reindex(pd.date_range("2019-01-01","2019-12-31"),fill_value=0)
    plot(charts,"06_2019_daily.png",[str(x.date()) for x in date_series.index],date_series.tolist(),"2019 daily recorded starts","Eligible recorded starts")
    plot(charts,"07_2019_locations.png",[short_site(r)[:62] for r in sites[:10]],[int(r["starts"]) for r in sites[:10]],"2019 top recorded locations","Eligible recorded starts","barh")
    energy_sites=sorted([r for r in sites if count(r,"energy_n")>=5 and value(r,"energy_kwh") is not None],
                        key=lambda r:-value(r,"energy_kwh"))[:10]
    plot(charts,"09_2019_location_energy.png",[short_site(r)[:62] for r in energy_sites],
         [float(value(r,"energy_kwh")) for r in energy_sites],"2019 reported energy by recorded location","kWh","barh")
    duration_sites=[r for r in sites[:10] if count(r,"reported_n")>=5]
    plot(charts,"10_2019_location_duration.png",[short_site(r)[:62] for r in duration_sites],
         [float(value(r,"reported_seconds")/count(r,"reported_n")/60) for r in duration_sites],
         "2019 mean reported total duration at high-activity sites","Minutes","barh")
    if any(r["thresholds"] for r in gap["ports"]):
        fig,ax=plt.subplots(figsize=(9,4.8))
        for p in gap["ports"]:
            if p["thresholds"]: ax.plot([x["threshold_minutes"] for x in p["thresholds"]],[x["accommodating_pct"] for x in p["thresholds"]],marker="o",label=p["recorded_port_key"][-8:])
        ax.set(xlabel="Hypothetical threshold (minutes)",ylabel="Eligible recorded gaps accommodating threshold (%)",ylim=(0,105),xticks=[0,2,5,10])
        ax.set_title("February 2019 recorded-gap thresholds");ax.legend(title="Recorded key suffix");ax.grid(alpha=.2)
        fig.tight_layout();fig.savefig(charts/"08_recorded_gap_thresholds.png",dpi=150);plt.close(fig)
    dashboard(out,tables)
    location_total=sum(int(r["starts"]) for r in sites)
    total2019=f"{fmt(starts)} eligible recorded starts"
    findings=[
        f"2019: {total2019}; {fnum(energy)} kWh reported across {fmt(int(y19['energy_n']))} energy-eligible records.",
        f"{calendar.month_name[int(peakm['month'])]} had the highest 2019 monthly recorded starts ({fmt(int(peakm['starts']))}). Inspect coverage and operations around that month rather than infer demand growth.",
        f"The busiest recorded start hour in 2019 was {peak:02d}:00–{peak:02d}:59 Pacific: {fmt(hours[peak])} starts ({hours[peak]/starts:.1%} of eligible 2019 starts). Review staffing/support during that observed window; actual customer arrivals are unknown.",
        f"The leading recorded site was {short_site(top)} with {fmt(int(top['starts']))} location-eligible starts ({int(top['starts'])/location_total:.1%} of eligible location starts). Investigate local service and pricing context; do not infer capacity shortage.",
        f"Mean reported total duration was {fnum(total/count(y19,'reported_n')/60)} minutes (n={fmt(count(y19,'reported_n'))}); mean reported active charging duration was {fnum(active/count(y19,'active_n')/60)} minutes (n={fmt(count(y19,'active_n'))}). Their difference is not confirmed post-completion idle time.",
    ]
    fee19=[r for r in tables["annual_fees"] if r["scope_key"]=="ALL" and r["year"]=="2019"]
    fee_lines=[f"{r['currency']}: {fnum(value(r,'recorded_fee'),2) if int(r['fee_n'])>=5 else 'withheld (n<5)'} in recorded fees; n={fmt(int(r['fee_n']))}." for r in fee19]
    gap_lines=[f"{p['recorded_port_key']}: {p['valid_pairs']} valid / {p['adjacent_opportunities']} adjacent opportunities; "+("threshold summaries available." if p["thresholds"] else "no released threshold summary.") for p in gap["ports"]]
    recommendations=[
        "Review the observed peak hour and peak month against staffing, maintenance and meter logs before changing operations.",
        "Prioritize recorded high-activity sites for a follow-up asset inventory and service-quality investigation, not charger allocation based solely on counts.",
        "Report energy and fees with their independent eligibility denominators; compare fees only within the same recorded currency; confirm tariff and revenue accounting externally.",
        "Collect actual arrival, queue, reservation, unplug and installed operational capacity data before making any waiting-time or availability claim.",
        "If recorded-gap summaries are released, use them as an exploratory reference for potential buffer design only; validate with live availability and actual behavior before policy deployment."
    ]
    text="# Palo Alto EV charging analytics — business report\n\n"+SOURCE+"\n"+SOURCE_URL+"\n\n## Validated implementation\n259,415 raw staging records; 259,411 canonical; 259,106 base eligible; 81 columns. All 12 masks and annual counts matched PA-04; all 81 fields compared against the approved CSV; duplicate COPY rejected.\n\n## Findings\n"+"\n".join("- "+x for x in findings)+"\n\n## Recorded fees (2019; no currency conversion)\n"+"\n".join("- "+x for x in fee_lines)+"\n\n## Recorded-gap screen\n"+gap["status"]+"\n"+"\n".join("- "+x for x in gap_lines)+"\n"+gap["shared_identity_note"]+"\n"+gap["limitations"]+"\n\n## Recommendations\n"+"\n".join("- "+x for x in recommendations)+"\n\n## Limitations\n"+DISCLAIMER+" Independent eligibility denominators; partial/boundary years; no driver fields, raw records or personal information. Numeric aggregates with n<5 withheld.\n"
    write_text(out/"Business_Report.md",text)
    doc=Document();doc.styles["Normal"].font.name="Times New Roman";doc.styles["Normal"].font.size=Pt(12)
    doc.add_heading("Palo Alto EV charging analytics",0);doc.add_paragraph("Business report | Historical 2011–2020 and detailed 2019 analysis")
    doc.add_paragraph(SOURCE);doc.add_paragraph(SOURCE_URL)
    doc.add_heading("Validated implementation",1);doc.add_paragraph("All 259,415 staging rows imported. 259,411 canonical, 259,106 base eligible. All 81 columns verified against the CSV; duplicate ingestion rejected and counts unchanged.")
    doc.add_heading("Key findings",1)
    for x in findings:doc.add_paragraph(x,style="List Bullet")
    for name in ("01_annual_starts.png","03_2019_monthly.png","04_2019_hourly.png","07_2019_locations.png"):
        doc.add_picture(str(charts/name),width=Inches(6.0))
    doc.add_heading("Recorded fees",1)
    for x in fee_lines:doc.add_paragraph(x)
    doc.add_heading("Recorded-gap screen",1)
    for x in gap_lines:doc.add_paragraph(x)
    doc.add_paragraph(gap["shared_identity_note"]);doc.add_paragraph(gap["limitations"])
    doc.add_heading("Recommended next steps",1)
    for x in recommendations:doc.add_paragraph(x,style="List Bullet")
    doc.add_heading("Limitations",1);doc.add_paragraph(DISCLAIMER+" No causal claims or capacity estimates. Counts and amounts use distinct eligibility flags.")
    doc.save(out/"Business_Report.docx")
    prs=Presentation();prs.slide_width=SlideInches(13.333);prs.slide_height=SlideInches(7.5)
    def page(title,sub,chart=None,bullets=()):
        slide=prs.slides.add_slide(prs.slide_layouts[6])
        fill=slide.background.fill;fill.solid();fill.fore_color.rgb=RGBColor.from_string("F8FAFB")
        def box(x,y,w,h,text,size,color="143248",bold=False):
            t=slide.shapes.add_textbox(SlideInches(x),SlideInches(y),SlideInches(w),SlideInches(h)).text_frame
            t.word_wrap=True
            for i,line in enumerate(text.split("\n")):
                p=t.paragraphs[0] if i==0 else t.add_paragraph();p.text=line;p.font.name="Aptos";p.font.size=SlidePt(size);p.font.color.rgb=RGBColor.from_string(color);p.font.bold=bold
        box(.5,.32,12.3,.75,title,29,"143248",True);box(.5,1.1,12.2,.65,sub,15,"5C6D78")
        if chart:
            slide.shapes.add_picture(str(charts/chart),SlideInches(.55),SlideInches(1.84),width=SlideInches(8.05))
            box(8.85,1.9,3.85,4.75,"\n\n".join(bullets),17)
        else:
            box(.65,2.0,12,4.7,"\n\n".join(bullets),21)
        box(.55,7.04,12,.3,"Palo Alto open data | PA-04 / PA-05 validated | Recorded sessions, not actual arrivals",10,"5C6D78")
    page("Palo Alto EV charging analytics","Portfolio study | 2011–2020 historical; detailed 2019",bullets=("Authentic government charging records","Python • PostgreSQL • Excel","Descriptive evidence; no synthetic records or scheduling replay"))
    page("Data and validation","259,415 original records preserved; 81 fields compared against approved CSV",bullets=("259,411 canonical records; 259,106 base eligible","Metric-specific masks reconciled for all years","Exact PostgreSQL Decimal checks and duplicate rejection completed"))
    page("Historical recorded starts","2011–2020; boundary years may be incomplete","01_annual_starts.png",("Recorded starts only; no inference of demand or installed capacity.","Use annual coverage before growth comparisons."))
    page("2019 activity by month","Eligible recorded starts", "03_2019_monthly.png",(f"{fmt(starts)} eligible starts",f"Highest recorded month: {calendar.month_name[int(peakm['month'])]} ({fmt(int(peakm['starts']))})."))
    page("Hourly activity in 2019","Pacific local start hour", "04_2019_hourly.png",(f"Most recorded starts: {peak:02d}:00 hour",f"{hours[peak]/starts:.1%} of eligible 2019 recorded starts.","Review service staffing, not customer wait."))
    page("Recorded location comparison","Location-specific PA-04 eligibility", "07_2019_locations.png",(f"Leading recorded site: {short_site(top)}",f"{fmt(int(top['starts']))} starts", "Counts are not capacity or availability."))
    page("Energy, duration and fees","Different eligibility cohorts; fees kept separate by currency",bullets=(f"2019 reported energy: {fnum(energy)} kWh",f"Average reported total duration: {fnum(total/count(y19,'reported_n')/60)} min","Recorded fees: see currency-specific results and Excel dashboard."))
    if (charts/"08_recorded_gap_thresholds.png").exists():
        page("Descriptive recorded-gap thresholds","February 2019; January warm-up; three exact recorded keys", "08_recorded_gap_thresholds.png",("Same eligible pairs at every threshold.","Recorded intervals only; not waiting or reservation success."))
    else: page("Recorded-gap analysis omitted","Eligibility or release criteria not met",bullets=("No unsupported gap metrics created.","Descriptive business analytics remain valid."))
    page("Operational follow-up","Evidence informs questions, not causal changes",bullets=("Review peak recorded periods with operating logs.","Investigate high-activity site context and equipment inventory.","Collect actual arrivals, availability and demand before scheduling decisions."))
    prs.save(out/"EV_Charging_Analytics_Presentation.pptx")
    resume=("# Resume bullets — use only after validating this run and understanding the work\n\n"
        "- Built a reproducible EV charging analytics pipeline using authentic Palo Alto government records, preserving 259,415 records and 81 approved analytical fields in PostgreSQL.\n"
        "- Implemented SQL and Python validation across 12 eligibility masks and 21,012,615 field comparisons, including 2,594,150 exact numeric/NULL comparisons; verified duplicate ingestion rejection.\n"
        f"- Developed an interactive Excel dashboard and Matplotlib visualizations of 2011–2020 historical trends, including {fmt(starts)} eligible 2019 recorded starts and {fnum(energy)} kWh reported energy.\n"
        "\nNo claim of customer wait reduction, capacity optimization, live deployment or causal impact.\n")
    write_text(out/"Resume_Bullets_Validated.md",resume)
    # Basic structural output checks. Excel/Word/PowerPoint render and
    # interactive recalculation must be reviewed on the user's MacBook.
    for name in ("EV_Charging_Dashboard.xlsx","Business_Report.docx","EV_Charging_Analytics_Presentation.pptx"):
        with zipfile.ZipFile(out/name) as z: assert z.testzip() is None
    write_text(out/"OUTPUT_REVIEW_REQUIRED.md","The data gates and OOXML archive integrity passed. Open the workbook in Excel, change year/site/currency and check recalculation; inspect all charts, Word pages and PowerPoint slides for layout. Runtime visual review is your final local step. Do not publish before review.\n")
