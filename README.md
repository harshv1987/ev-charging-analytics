# EV charging analytics | Palo Alto, California

**When do charging sessions start, and where should operations teams investigate first?** This historical analysis covers July 2011 through December 2020, with a closer look at 2019. It connects a reproducible PostgreSQL pipeline to an Excel dashboard and a business briefing.

[Read the findings](results/Business_Report.md) · [Excel dashboard](results/EV_Charging_Dashboard.xlsx) · [PowerPoint briefing](results/EV_Charging_Analytics_Presentation.pptx) · [Word report](results/Business_Report.docx)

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

## Architecture and methods

```text
City CSV → SHA-256 verification → Python audit and cleaning → private staging
    → PostgreSQL load and field checks → read-only SQL aggregates
    → Python reconciliation → Matplotlib charts, Excel, Word and PowerPoint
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

## Data source and privacy

[City of Palo Alto Open Data, dataset 194693](https://data.paloalto.gov/datasets/194693/electric-vehicle-charging-station-usage-july-2011-dec-2020/) · [City terms](https://www.paloalto.gov/Departments/Information-Technology/Open-Data-Portal/Terms-of-Use) · [Source manifest](provenance/Palo_Alto_Dataset_Provenance_Manifest.json)

The portal footer links to [Open Data Commons PDDL](https://opendatacommons.org/licenses/pddl/1-0/). This analysis makes no separate licensing claim over the underlying data. The City and ChargePoint have not endorsed this independent work.

Only aggregate findings and documentation accompany the code. Amounts and duration totals for groups with fewer than five eligible observations are withheld. Keep raw files, session records, database state, logs and audit archives out of version control.
