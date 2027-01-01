# EV charging analytics | Palo Alto, California

## [Open the interactive EV charging dashboard ↗](https://harshv1987.github.io/ev-charging-analytics/)

Explore 259,415 historical records through aggregate charts. No installation, account or download required.

**When do charging sessions start, and where should operations teams investigate first?** This historical analysis covers July 2011 through December 2020, with a closer look at 2019. It connects a reproducible PostgreSQL pipeline to an interactive browser dashboard, an Excel workbook and a business briefing.

[Read the findings](results/Business_Report.md) · [Excel dashboard](results/EV_Charging_Dashboard.xlsx) · [PowerPoint briefing](results/EV_Charging_Analytics_Presentation.pptx) · [Word report](results/Business_Report.docx)

## Interactive dashboard

Start with 2019 and **All recorded sites**. Select a location in the ranking to compare its monthly profile with the citywide pattern. Hover or tap a chart for individual values, or focus it and use the arrow keys. Press Escape to dismiss the tooltip.

[![Overview with the monthly profile and ranked charging locations](docs/screenshots/overview.png)](https://harshv1987.github.io/ev-charging-analytics/)

| [2019 patterns](docs/screenshots/patterns.png) | [Recorded gaps](docs/screenshots/gap.png) | [Data quality](docs/screenshots/quality.png) |
| --- | --- | --- |
| ![Hourly, weekday and daily starts](docs/screenshots/patterns.png) | ![Recorded gap thresholds](docs/screenshots/gap.png) | ![Eligibility by measure](docs/screenshots/quality.png) |

- **Overview** — Choose a year, location and currency. Click a ranked location to drill down. Switch between starts and kWh, then reset to 2019, all locations and USD.
- **2019 patterns** — Hover over the all-site charts to compare hours, weekdays and calendar dates. These charts stay fixed when overview filters change.
- **Recorded gaps** — Compare 0, 2, 5 and 10 minutes across three recorded keys. A gap between records cannot confirm that a port was available.
- **Data quality** — Select a period to inspect eligible and excluded counts for each metric. The four top cards always describe the full dataset.

**Optional Power BI build kit** · [Import instructions](powerbi/POWER_BI_BUILD_GUIDE.md) · [DAX measures](powerbi/Measures.dax) · [Report theme](powerbi/EV_Analytics_Theme.json). The browser dashboard runs independently of Power BI. The kit contains eight verified aggregate tables, 15 DAX measures, a theme and a build guide for future use. No native Power BI report has been created.

![Eligible charging starts by Pacific hour in 2019](results/charts/04_2019_hourly.png)

## What the records show

| 2019 measure | Verified result | Operational use |
| --- | ---: | --- |
| Eligible starts | 47,731 | Baseline for comparing recorded activity |
| Reported energy | 437,690.3 kWh | Compare with meter totals over the same period |
| Busiest month | October · 4,440 starts | Check maintenance schedules and reporting coverage |
| Busiest hour | Noon to 1 pm Pacific · 4,566 starts (9.6%) | Review midday support coverage |
| Leading location | 475 Cambridge Ave · 9,411 starts | Check equipment inventory before recommending expansion |
| Average total / active charging duration | 134.8 / 117.0 minutes | Investigate timing differences with unplug records |

Recorded starts cannot establish customer arrivals, queue lengths or unmet demand. The duration difference alone cannot establish idle time. The first and last years may have incomplete coverage.

**Explore the dashboard** by downloading the workbook and selecting year, location and fee currency. Choose 2019, All recorded sites and USD to see $110,392.56 in recorded fees. A blank can indicate insufficient observations. Fees stay in their recorded currency and do not establish revenue.

## Architecture and technology stack

| Layer | Technology | Role |
| --- | --- | --- |
| Preparation | Python 3.12, pandas, NumPy | Audit records and apply eligibility rules |
| Storage and analysis | PostgreSQL 17, SQL | Validate the load and compute grouped metrics locally |
| Web dashboard | HTML, CSS, JavaScript, Canvas, GitHub Pages | Filter embedded aggregates entirely in the browser |
| Reporting | Matplotlib, XlsxWriter, python-docx, python-pptx | Generate charts, Excel, Word and PowerPoint files |
| Testing | Python Decimal, Node.js, Playwright with Chrome | Compare released values and exercise browser controls |

Only the standalone dashboard is served from the Pages branch. PostgreSQL stays local. The public page makes no database queries and requires no analytics service.


```text
City CSV → SHA-256 verification → Python audit and cleaning → private staging
    → PostgreSQL load and field checks → read-only SQL aggregates
    → Python reconciliation
        ├─ Embedded aggregate JSON → interactive dashboard → GitHub Pages
        └─ Matplotlib charts, Excel, Word and PowerPoint
```

1. **Prepare** — Python, pandas and NumPy preserve source lineage, identify exact duplicates and apply separate eligibility rules for each metric. [Cleaning code](approved/pa04/) · [81-field dictionary](evidence/pa04/data_dictionary.csv)
2. **Validate** — PostgreSQL imported 259,415 rows, including 259,411 canonical and 259,106 base-eligible records. All 81 fields matched staging. The pipeline checked 2,594,150 decimal or null values and rejected a duplicate load without changing totals. [Schema and validation](approved/pa05/) · [Ingestion checks](results/ingestion_checks.json)
3. **Analyze** — [SQL](sql/) groups starts in Pacific local time. Monthly totals reconcile to annual results. Location and citywide queries use their own eligible populations. The February 2019 gap analysis examines adjacent records for three recorded port keys with January as context. It makes no availability forecast. [Methodology](docs/METHODOLOGY.md) · [Reconciliation](results/analytical_validation.json)
4. **Communicate** — [Python reporting](analytics/) uses Matplotlib, XlsxWriter, python-docx and python-pptx. The [chart gallery](results/charts/) covers annual trends, monthly and daily patterns, locations and recorded gaps. Automated checks passed. Independent review remains pending.

## Reproduce locally

Tested on Apple Silicon macOS with Python 3.12.16, Homebrew and PostgreSQL 17.12. Use a fresh clone in a private, unsynced folder with several GB free. Review the source terms below before downloading. The runner creates three isolated environments from pinned requirements and uses a dedicated socket-only cluster with a non-superuser application role.

```bash
git clone https://github.com/harshv1987/ev-charging-analytics.git
cd ev-charging-analytics
export PG_BIN_DIR="$(brew --prefix postgresql@17)/bin"
export PYTHON312="$(command -v python3.12)"
shasum -a 256 -c SHA256SUMS.txt
bash scripts/run_all_local.sh
```

Use the full path to an installed ARM64 Python 3.12 if it is outside PATH. The runner downloads the official CSV and checks its size and SHA-256. A changed source or mismatched cleaning evidence stops the run. Keep the original checksums intact. Inspect failures locally before retrying. Use a fresh directory for a new run.

Generated files stay under `private/runs/pa05.*/portfolio_results/`. The checked-in [results](results/) are the curated outputs from the completed run. Stop the project server after use.

```bash
"$PG_BIN_DIR/pg_ctl" -D "$PWD/private/postgres/data" -m fast -w stop
```

### Verify the dashboard

For offline viewing, open [dashboard/index.html](dashboard/index.html) after cloning. To test the published version with Chrome and Playwright installed, run `node dashboard-src/chrome-test.cjs --live`.

The [release comparison](powerbi/dashboard_validation.json) covers 1,431 rows from six PostgreSQL exports, 132 eligibility rows and 12 threshold summaries. Checks compare decimal values and preserve blanks. After the local pipeline completes, run the following from the repository root.

```bash
python3 dashboard-src/reconcile.py private/runs/pa05.*/portfolio_results
node dashboard-src/check_dashboard_logic.js dashboard/index.html
```

To rebuild the page from the checked-in aggregate JSON and HTML template, run `python3 dashboard-src/render.py`. The optional [Chrome test](dashboard-src/chrome-test.cjs) requires Playwright and Chrome and refreshes the four screenshots. The [aggregate builder](dashboard-src/build_aggregates.py) requires private staging and the pinned analysis environment. Use a separate private output folder and reconcile before replacing any published outputs.

## Data source and privacy

[City of Palo Alto Open Data, dataset 194693](https://data.paloalto.gov/datasets/194693/electric-vehicle-charging-station-usage-july-2011-dec-2020/) · [City terms](https://www.paloalto.gov/Departments/Information-Technology/Open-Data-Portal/Terms-of-Use) · [Source manifest](provenance/Palo_Alto_Dataset_Provenance_Manifest.json)

The portal footer links to [Open Data Commons PDDL](https://opendatacommons.org/licenses/pddl/1-0/). This analysis makes no separate licensing claim over the underlying data. The City and ChargePoint have not endorsed this independent work.

Only aggregate findings and documentation accompany the code. Amounts and duration totals for groups with fewer than five eligible observations are withheld. Keep raw files, session records, database state, logs and audit archives out of version control.
