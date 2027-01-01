# Power BI report build kit
**Status: prepared import data and report specification; Power BI not executed.**

## First working page in the browser

1. In [Power BI](https://app.powerbi.com), use a private workspace. Choose **New item → Semantic model → Get data** where available. Select Text/CSV and upload [annual.csv](annual.csv). Confirm comma delimiters and UTF-8. Name the table **Annual**. Keep both scope fields as text, year and counts as whole numbers, and totals as decimal numbers.
2. Create a report from the model. In model editing, add the first five [measures](Measures.dax) one at a time. Use single-select slicers for Annual[year] and Annual[scope_label]. Select 2019 and All recorded sites. Add cards for recorded starts, reported energy and mean reported total duration.
3. Add a line chart with Annual[year] and Recorded Starts. Disable the year slicer's interaction with this chart only. Keep the scope slicer active. Create a location bar chart with Annual[scope_label] and Recorded Starts. Exclude scope_key ALL and disable the scope slicer's interaction with this chart only.
4. Save privately as **Palo Alto EV Charging Analytics**. Test 2019 and 2020 first. All-site starts should change from 47,731 to 20,093. Return to 2019. Never enable Publish to web.
5. For the other pages, name tables **Monthly**, **Fees**, **Hourly**, **Weekday**, **Daily**, **Gap** and **Quality**. Use gap_thresholds.csv for Gap. Remove auto-detected fact relationships. Use separate slicers on separate pages unless you build shared dimensions. Set Quality[period] to text to preserve ALL, Daily[bucket] to Date and the other bucket fields to whole numbers. Format Quality Coverage and Gaps Accommodating Threshold Pct as percentages. Source columns ending in _pct already use a 0–100 scale.
6. Import [the theme](EV_Analytics_Theme.json) where supported. Verify the 5-minute gap bars show 43/45, 54/54 and 32/32 for their respective recorded keys. Compare each page against [the Chrome screenshots](../docs/screenshots/).

[Microsoft service model editing guide](https://learn.microsoft.com/en-us/power-bi/transform-model/service-edit-data-models)

## On Apple Silicon
Open https://app.powerbi.com and sign in with an eligible Microsoft account. Try creating an aggregate semantic model from annual.csv in My workspace. If the service supports importing/editing your remaining tables, add them, otherwise create separate reports for the corresponding tables or use Power BI Desktop on a Windows machine. Do not purchase a license or install a virtual machine automatically. See Microsoft official documentation: https://learn.microsoft.com/en-us/power-bi/fundamentals/service-get-started and https://learn.microsoft.com/en-us/power-bi/fundamentals/desktop-get-the-desktop. Do not use Publish to web automatically: it is public, may reveal all underlying data, and depends on policy and licensing.

## Data model
All files are aggregate outputs only. The simplest configuration is independent report pages with page-local slicers, then optional shared dimensions if appropriate; never join daily/hourly/weekday facts to monthly records or create many-to-many relationships. Never mix ALL with site rows in a SUM. Set scope_key as text and use a single-select scope slicer with default ALL, or a visual filter excluding ALL for rankings. Keep year and month as whole numbers. For energy/fee/duration totals decimal numbers are for display (source CSV strings retain exact decimals); leave blank cells blank. Never turn blanks into zero. Fees are currency-specific; require a single currency.
- annual.csv: year/scope KPIs, long trend and location comparisons.
- monthly.csv: year/month/scope patterns and energy. Set month to chronological order. Where a contributing amount is suppressed, do not use subtotal.
- fees.csv: year/scope/currency.
- hourly.csv, weekday.csv, daily.csv: distinct all-site 2019 fixed-window patterns. Do not connect to site slicers.
- gap_thresholds.csv: one key/threshold; valid-pair count is repeated across thresholds, so don't sum across thresholds. Do not pool keys as capacity.
- quality.csv: global/year per-metric counts (avoid summing across metrics or ALL+individual years).
- recorded_gap_summary.json: separate coverage and limitations; review before use.
- dashboard_validation.json: independent reproduction report, not database ingestion.

## DAX (example measures, after importing annual.csv as Annual)
Choose a single recorded scope. Use one selected year for headline cards. Limit totals to unsuppressed cells.

```dax
Recorded Starts =
IF(HASONEVALUE(Annual[scope_key]), SUM(Annual[starts]))

Reported Energy kWh =
IF(
    HASONEVALUE(Annual[scope_key]) &&
    COUNTROWS(Annual) = COUNT(Annual[energy_kwh]),
    SUM(Annual[energy_kwh])
)

Mean Reported Total Duration Min =
IF(
    HASONEVALUE(Annual[scope_key]) &&
    COUNTROWS(Annual) = COUNT(Annual[reported_seconds]),
    DIVIDE(SUM(Annual[reported_seconds]), SUM(Annual[reported_n]) * 60)
)

Mean Active Charging Min =
IF(
    HASONEVALUE(Annual[scope_key]) &&
    COUNTROWS(Annual) = COUNT(Annual[active_seconds]),
    DIVIDE(SUM(Annual[active_seconds]), SUM(Annual[active_n]) * 60)
)

Mean Timestamp Duration Min =
IF(
    HASONEVALUE(Annual[scope_key]) &&
    COUNTROWS(Annual) = COUNT(Annual[timestamp_seconds]),
    DIVIDE(SUM(Annual[timestamp_seconds]), SUM(Annual[timestamp_n]) * 60)
)
```

For Fees (import fees.csv as Fees):
```dax
Recorded Fees =
IF(
    HASONEVALUE(Fees[scope_key]) &&
    HASONEVALUE(Fees[currency]) &&
    COUNTROWS(Fees) = COUNT(Fees[recorded_fee]),
    SUM(Fees[recorded_fee])
)
```

For Monthly (import monthly.csv as Monthly):
```dax
Monthly Recorded Starts =
IF(HASONEVALUE(Monthly[scope_key]), SUM(Monthly[starts]))

Monthly Reported Energy =
IF(
    HASONEVALUE(Monthly[scope_key]) &&
    COUNTROWS(Monthly) = COUNT(Monthly[energy_kwh]),
    SUM(Monthly[energy_kwh])
)
```

For Gap (import gap_thresholds.csv as Gap):
```dax
Gaps Accommodating Threshold Pct =
IF(
    HASONEVALUE(Gap[recorded_port_key]) &&
    HASONEVALUE(Gap[threshold_minutes]),
    DIVIDE(SELECTEDVALUE(Gap[accommodating_pairs]), SELECTEDVALUE(Gap[valid_pairs]))
)
```
Format that last measure as Percentage. Show no overall pooled total. Use one threshold and recorded key in each bar context.

## Report pages
1. Overview: year and site single-select slicers, recorded starts, reported energy, average reported total duration, monthly trend (separate page/related dimensions if not cross-filterable), historical trend by year, location ranking (exclude ALL, separate slicer context), and fees by one currency.
2. Charging patterns: 2019 fixed all-site hour, weekday and daily charts.
3. Recorded gap thresholds: separate key bars, one threshold slicer, valid pairs, percentage accommodating threshold and hypothetical shortfall. Clearly labeled descriptive-only, no actual waiting/availability.
4. Data quality: metric and period filters, eligible/excluded counts, coverage; source and methodology.

Use `EV_Analytics_Theme.json` if custom theme import available; otherwise set palette manually (#102B3C, #027D72, #229B8E, #D8A24E, #667B86, #F2F6F7).

## Acceptance tests
Set year 2019 and ALL: 47,731 recorded starts, 437,690.3 kWh (rounded), mean reported total 134.8 minutes. Peak hour 12:00–12:59 Pacific and month October. Compare filtered site/year and fee/currency totals against the validated CSVs from the Mac. Verify blanks, currency filter, no ALL double counts, gap cohort and threshold monotonicity. Test report in your Power BI environment. Export screenshots and a genuine .pbix only if created by actual Power BI; never generate a fake .pbix from a ZIP or rename HTML as PBIX. Add report URL only after user authorizes public sharing and privacy/usage review.
