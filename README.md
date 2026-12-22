# PS-074 Water and Sewerage Billing Engine

An academic demonstration application for connection management, meter readings, water bills, and meter-anomaly workflows. The backend is Python 3.10+ with SQLite; the dashboard uses Streamlit.

## Install and run

From the repository root:

```powershell
python -m pip install -r requirements.txt
streamlit run main.py
```

The database is created at `data/billing.sqlite3` on first run. Set `WATER_BILLING_DB` to override the location.

## JSON commands

The command processor is independent of the dashboard:

```powershell
python main.py --commands data/sample_commands.json --output data/command_results.json
```

See [docs/command_schema.md](docs/command_schema.md) for all commands and fields. Each command reports success or an actionable error; later commands continue after an individual command fails.

## Tests

```powershell
python -m pytest
```

The tests use temporary SQLite databases and do not modify demonstration data.

## Modules and scope

- `src/connections/`: connection model, validation, search, add, and update.
- `src/readings.py`: monthly meter readings, supported remarks, duplicate control, and fractional carry.
- `src/billing/`: progressive tariffs, minimums, additional charges, and bill records.
- `src/anomalies/`: meter-test/inspection/repair results and anomaly register.
- `src/commands.py`: UI-independent JSON interface.
- `src/ui.py`: dashboard pages backed by those services.

Payment processing, early-payment rebates, arrears, interest, restrictions/disconnection, and collection reporting are outside this developer's assigned scope.

Read [docs/architecture.md](docs/architecture.md), [docs/business_rules.md](docs/business_rules.md), and [docs/decision_log.md](docs/decision_log.md) for data flow and confirmed tariff interpretations.