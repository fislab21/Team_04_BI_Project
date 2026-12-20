# DZ Digital Pulse — Team 04 | Part 3: Data Warehouse & KPIs

## Overview
DuckDB analytical warehouse for **Team 04 (Sector: TEL)** covering:
- `Djezzy` (`com.djezzy.internet`)
- `My Ooredoo Algeria` (`com.algeria.selfcare.app.android`)
- `MobilisCare` (`dz.mobilis.mcare`)
- `MY IDOOM` (`com.at.dz`)

## Files
- `schema.sql`: Star Schema (`dim_app`, `dim_date`, `dim_topic`, `fact_reviews`, `bridge_review_topic`, `fact_daily_figures`).
- `warehouse.py`: Idempotent Initial & Incremental loader (merges reviews, avoids duplicates, attaches optional AI answers, upserts daily figures).
- `kpis.sql`: Required & custom KPI queries (with `SMALL_SAMPLE (<30)` warnings and no double-counting across topics).
- `olap_examples.sql`: Roll-up, Drill-down, Slice, Dice, and Pivot queries.
- `test_warehouse.py`: Automated integrity and SQL execution checks.
- `dz_digital_pulse.duckdb`: Generated locally by `warehouse.py` (do not create manually).

## Install & Run (Windows / PowerShell)
```powershell
python -m pip install duckdb pandas
python data_warehouse_KPIs/warehouse.py
python data_warehouse_KPIs/warehouse.py
python data_warehouse_KPIs/test_warehouse.py