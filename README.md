# Warehouse to HubSpot sync

Sales teams need product and billing data in HubSpot, and it usually gets there by CSV. This sends it from a data warehouse on a schedule, and only sends what changed.

## See it run

No accounts needed. It uses 2,000 made-up records, one of them with a bad value.

    pip install -e ".[dev]"
    whsync demo

| Run | Sent | Left out | HubSpot calls |
| --- | --- | --- | --- |
| First load | 1,999 | 1 | 34 |
| Nothing changed | 0 | 1 retried | 1 |
| Bad value fixed, one record changed | 2 | 0 | 2 |

## The choices that matter

| Problem | What this does |
| --- | --- |
| One bad record fails a batch of 100 | Halves the batch until only the bad one is left out, and says why |
| Rows arrive late in the warehouse | Re-reads the last 30 minutes, and skips rows it already sent |
| The run dies halfway | Saves its place last, so the next run picks everything up |
| The same record is sent twice | Matches on a unique ID, so it updates instead of duplicating |
| A login problem looks like bad data | Stops the run instead of rejecting every record |

## Use it for real

1. In HubSpot, create the unique-value properties named in `sync.toml`.
2. Edit the tables and fields in `sync.toml`.
3. Run it:

       whsync run --bigquery my-project.my_dataset            # dry run
       whsync run --bigquery my-project.my_dataset --commit

BigQuery needs `pip install ".[bigquery]"`. The command exits with an error if any record was rejected, so a scheduler can raise an alert. Keep `sync_state.db` between runs.

## Limits

- It is one-way. Edits made in HubSpot to synced fields are overwritten when the warehouse row next changes.
- Rows deleted in the warehouse stay in HubSpot.
- It doesn't link records to each other.

Contains no employer or client code or data.
