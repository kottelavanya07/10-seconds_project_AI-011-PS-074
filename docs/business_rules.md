# Business rules

The rule identifiers below are intended for project discussion and viva explanation. All monetary values are rupees.

| ID | Rule |
|---|---|
| CON-01 | Connection ID and meter ID are unique; names, address, IDs, valid category, and supported pipe size are required. |
| READ-01 | Only one reading may be recorded for a connection/month unless the caller explicitly authorizes correction. |
| READ-02 | Fractional kL from a reading is carried into the next month; whole kL is truncated only after adding the prior carry. |
| READ-03 | Negative consumption is rejected except a reversed/tamper reading (billed using anomaly rules) or explicit meter replacement. |
| TAR-01 | Progressive domestic tiers: first 8 kL at Rs 7, next 17 at Rs 11, next 25 at Rs 26, and the balance at Rs 45. |
| TAR-02 | Non-domestic: first 10 kL at Rs 50, balance at Rs 70. Industrial: Rs 90/kL. Bulk: contract quantity at Rs 60/kL, excess at Rs 120/kL. |
| APT-01 | For a domestic apartment connection, divide consumption across a positive flat count, calculate the per-flat tariff, and multiply by the flat count. A domestic connection with zero/missing flats uses NON_DOMESTIC tariff and minimum-charge rules. Sanitary cess has at least one flat. |
| MIN-01 | Domestic minimums by pipe size 15/20/25/40 mm: Rs 100/200/450/900. Non-domestic and industrial minimums are twice these values. No minimum applies for DOOR_LOCKED months. |
| ADD-01 | Sewerage is 25% of minimum-adjusted water charge if connected (DEC-02). |
| ADD-02 | Borewell charge applies only when borewell and sewerage are both present: Rs 300 domestic, Rs 1,000 otherwise. |
| ADD-03 | Sanitary cess is Rs 12/month/flat, with a one-flat minimum. |
| ADD-04 | RWH rebate is 5% of minimum-adjusted water charge (DEC-03). |
| ANO-01 | DOOR_LOCKED uses the mean of the last three NORMAL reading consumptions; otherwise use 15 kL per flat. From the third consecutive locked month, multiply that estimate by 1.5 and add a NOTICE register entry. On a NORMAL reading, allocate the cumulative actual whole-kL usage over the contiguous locked months and current month in proportion to their estimates, then revise already-generated locked-month bills. |
| ANO-02 | STUCK remark or two consecutive zero readings with prior NORMAL average above 5 kL bills the NORMAL average and creates a meter-test-required event. A confirmed stuck meter rebills supplied affected months using their prior NORMAL average; OK leaves them unchanged. |
| ANO-03 | REVERSED and TAMPER_SEAL_BROKEN bill twice the highest previous 12-month NORMAL consumption. The tamper penalty is Rs 5,000 domestic or Rs 25,000 otherwise; NO_TAMPER waives it. |
| ANO-04 | BURST consumption above three times the available 12-month NORMAL average gets the excess priced at the category's lowest rate only when repair confirmation is within 15 days and no rebate was already applied in the previous 12 months. |
| ANO-05 | Meter replacement consumption is `max(old final - previous, 0) + max(current - new initial, 0)`; negative components are stored as explicit flags. |

## Explicit scope limits

An authorized correction updates the corrected reading, but dependent later monthly carry values should be reviewed and corrected in sequence. A confirmed STUCK test rebills supplied affected months. Anomaly workflow events are recorded independently from bill rows. Payment, arrears, late interest, restriction, and collection workflows are not implemented.
