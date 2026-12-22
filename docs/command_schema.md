# JSON command-file schema

The file is UTF-8 JSON with a top-level `commands` array. Commands run in order; an invalid command produces an error result but does not stop later commands. Each command object has `command` and `data` fields. IDs and months are strings; months use `YYYY-MM`. Results are printed as JSON and can optionally be saved with `--output`.

Supported `command` values:

- `ADD_CONNECTION`: `data` is a connection object with `connection_id`, `consumer_name`, `address`, `category`, and `meter_id`. Optional fields: `pipe_size_mm`, `sewerage_connected`, `borewell`, `rwh_installed`, `flat_count`, `bulk_contract_quantity`.
- `UPDATE_CONNECTION`: `connection_id` plus one or more connection fields to change.
- `RECORD_READING`: `connection_id`, `billing_month`, `meter_reading`; optional `remark` and `correction`.
- `GENERATE_BILL`: `connection_id`, `billing_month`; a reading must exist.
- `METER_TEST_RESULT`: `connection_id`, `billing_month`, `result` (`STUCK` or `OK`), optional `affected_months` list.
- `TAMPER_INSPECTION_RESULT`: `connection_id`, `billing_month`, `result` (`TAMPER_CONFIRMED` or `NO_TAMPER`).
- `METER_REPLACEMENT`: `connection_id`, `billing_month`, `old_final_reading`, `previous_reading`, `new_initial_reading`, `current_reading`.
- `BURST_REPAIR_CONFIRMATION`: `connection_id`, `billing_month`, ISO `repair_date`.

Run with `python main.py --commands data/sample_commands.json --output data/command_results.json`. The processor is importable as `src.commands.CommandProcessor` and does not depend on Streamlit. `data/sample_expected_output.json` shows the expected successful response for a fresh database (record IDs start at 1).
