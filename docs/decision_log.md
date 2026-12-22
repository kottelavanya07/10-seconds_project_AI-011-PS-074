# Business-rule decision log

| ID | Question | Confirmed decision | Effect |
|---|---|---|---|
| DEC-01 | Are water tariffs progressive or a single rate applied to all consumption in a band? | Progressive slabs, confirmed by the project owner on 2026-12-03. | Each tier applies only to the consumption in that tier. |
| DEC-02 | Is sewerage (25%) based on the slab charge or minimum-adjusted water charge? | Minimum-adjusted water charge, confirmed by the project owner on 2026-12-03. | Sewerage is 25% of the final water charge after any minimum charge. |
| DEC-03 | Is the RWH (5%) rebate based on the slab charge or minimum-adjusted water charge? | Minimum-adjusted water charge, confirmed by the project owner on 2026-12-03. | Rebate is 5% of the final water charge after any minimum charge. |
| DEC-04 | How should actual consumption be allocated when a normal reading resumes after multiple DOOR_LOCKED months? | Working implementation assumption: allocate whole-kL cumulative usage among the locked months and resumed month in proportion to the recorded estimates; distribute rounding remainder chronologically. Confirm with the project owner before production use. | Prevents charging both estimated consumption and the full cumulative actual reading. |
| DEC-05 | What is the baseline if a connection has no earlier meter reading? | Working implementation assumption: the first monthly reading is measured from a zero baseline. Use an opening reading before production billing if the meter is already in service. | First reading consumption equals its meter register value. |

Amounts are rounded to two decimal places using ROUND_HALF_UP. Fractional consumption is retained in the reading record and carried forward before whole-kL slab billing.
