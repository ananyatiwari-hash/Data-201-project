# NYC 311 dashboard (Plotly Dash)

Every chart runs a SQL query against the MySQL database `nyc_311_database` when the page loads
or a filter changes. Each chart has a **Show SQL and data** link that displays the exact query and the rows it returned.

## One-time setup (in MySQL Workbench)

1. (Optional) Run `SQL Analysis/Advanced/05_ananya_advanced_analysis.sql` to add the Borough index,
   which speeds up the borough filter. Run its `CREATE INDEX` line only once; running it again gives
   Error 1061 "Duplicate key name", which is harmless.
2. Run `dashboard/dashboard_setup.sql`. On the v1.1 database (22.7M requests) this takes about 20 minutes,
   so raise the Workbench read timeout first
   (Edit > Preferences > SQL Editor > DBMS connection read timeout = 3600).
   It creates the view `v_request_detail` (the same one as in A5) and two summary tables, `dash_daily` and `dash_hourly`. The last result should show
   `DailyTotal = HourlyTotal = 22659530`.

## Run the dashboard

In a terminal, from the `dashboard` folder:

```
pip install -r requirements.txt
python app.py
```

Type your MySQL root password when asked. Then open http://127.0.0.1:8050 in a browser.

- On a Mac, use `python3` and `pip3` if `python` isn't found.
- Different user or host: set `DB_USER`, `DB_HOST`, `DB_PORT` or `DB_PASSWORD` as environment variables before running.

## Why summary tables?

`servicerequest` has 22,659,530 rows, so querying it directly made each chart take minutes.
`dashboard_setup.sql` aggregates it once into `dash_daily` (about 1.9M rows: one row per day, borough,
agency, complaint type and channel) and `dash_hourly` (about 840k rows: one row per month, hour,
borough, agency and complaint type). The averages stay exact because the table stores the sum and the count of
close times rather than an average. The trade-off is that the summary tables have to be rebuilt if new requests are loaded.

## Adding Godwin's charts

See the instructions at the top of `godwin_charts.py`.
