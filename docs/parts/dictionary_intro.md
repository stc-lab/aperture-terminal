# Data dictionary

## Conventions

- Times are UTC. Daily bars are stamped with the day they cover.
- Prices are in the instrument's own currency. Yields and rates are in percent, so 4.25 means 4.25%. Returns are fractions internally and shown as percentages.
- `EURUSD` is dollars per euro.
- A missing value is empty (shown as –), never zero.
- Identifiers look like `crypto:BTC`, `equity:US:AAPL`, `fx:EURUSD`.

## Storage

| Store | Table | Holds |
|---|---|---|
| `market.duckdb` | `bars` | One row per instrument, source and time: open, high, low, close, volume. Sources are never mixed |
| | `revisions` | Old and new value whenever a source changes a figure already stored |
| | `facts` | Filed XBRL figures with period, form and filing date, for point-in-time views |
| | `sync` | When each series was last fetched |
| `app.sqlite` | instruments, news, documents and passages, relationships, portfolios, watchlists, alerts, saved items, experiments | Your workspace |

Both are in the data folder. `python start.py --data-folder` prints where that is. Copy the folder while the terminal is stopped to back it up. The terminal also keeps the last three daily copies of `app.sqlite` in `backups`.

## Records
