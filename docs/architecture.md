# Architecture

## Structure

- `src/connections/`: connection model, validation, and CRUD service.
- `src/readings.py`: monthly meter readings, duplicate protection, and fractional carry-forward.
- `src/billing/`: pure tariff/charge calculations and bill persistence.
- `src/anomalies/`: anomaly register and result/confirmation workflows.
- `src/database.py`: SQLite schema and shared persistence helpers.
- `src/commands.py`: UI-independent JSON command processor.
- `src/ui.py`: Streamlit dashboard; all displayed data comes from the services.
- `main.py`: starts the dashboard or processes a command file.
- `data/`: default persistent SQLite database location.
- `tests/`: pytest checks for business rules and storage behavior.

## Data models

Connections hold the consumer, unique connection and meter IDs, category, pipe size, service options, apartment flat count, and bulk contract quantity. A reading is unique per connection and `YYYY-MM` and retains meter reading, consumption, whole-kL billable amount, fractional carry, remark, and flags. Bills retain each charge component and a JSON details snapshot. Anomaly events are append-only and form the monthly anomaly register.

## Interfaces and persistence

Services accept a shared `Database` instance, so modules can be used without the dashboard. The default database is `data/billing.sqlite3`; set `WATER_BILLING_DB` to use another file. SQLite constraints enforce unique IDs and one reading/bill per connection and month. Authorized reading correction is explicitly opt-in.

Payments, arrears, interest, restrictions, and collection reporting are intentionally outside this implementation. Other modules can integrate through the database-backed services without importing the UI.
