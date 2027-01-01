# Architecture

One Python process serves the interface, an HTTP and WebSocket API, and all analysis. Two files hold the data. There is no separate database server, queue or container.

```
browser (React)
   │  /api/command   text -> {code, params}
   │  /api/run/CODE  params -> view (blocks + sources + warnings)
   │  /ws            live prices, alerts
FastAPI  aperture/api/server.py
   │
Terminal aperture/terminal.py ── builds every service once
   ├─ functions/   one coroutine per function; returns typed blocks
   ├─ services/    market, live, news, sentiment, company, portfolio, alerts
   ├─ analytics/   pure calculations on pandas; no network, no storage
   ├─ nlp/         tone, tagging, guidance, embeddings, document index
   ├─ providers/   one class per data source
   ├─ core/        schemas, errors, HTTP client, quality checks
   └─ storage/     DuckDB (prices, facts), SQLite (everything you create)
```

Dependencies point downwards. `analytics` and `core` import nothing above them, so calculations can be tested alone.

## How a command runs

1. `functions/command.py` turns `BTC GP 5` into `{code: "GP", params: {...}}`, using the instrument master and the panel's loaded security.
2. The function's `Param` list validates the values. The same list produces the form and the help page.
3. The handler asks a service for data and passes it to `analytics`.
4. It returns a `View`: blocks such as `table`, `chart`, `heatmap` or `surface`, plus `Provenance` records and warnings.
5. The interface draws blocks by type. It has no code specific to any function, so a new function needs no frontend work.

## How data is fetched

`MarketService.history` does this for one instrument at a time, under a lock so simultaneous panels download once:

1. Return stored bars if they are fresh enough for that provider.
2. Otherwise ask the first enabled provider that serves the instrument. Later fetches only request the recent end.
3. Sort and de-duplicate, store, and record any changed figure in `revisions`. Sources are stored separately and never merged.
4. Run quality checks: gaps, outliers, invalid bars, future dates, staleness. Problems are reported and never repaired silently.
5. If the provider fails, try the next. If all fail, return stored data with a warning, or an error if there is none.

Every request goes through `core/http.py`: HTTPS only, an allow-list of hosts per provider that also applies to redirects, a rate limit, retries with back-off that respect `Retry-After`, a circuit breaker, a size cap, and errors that never include the query string.

## Browser edition

Phones get a light edition (`frontend/src/lite`): it draws views that `browser/lite.py` saved during the nightly build, with the same chart and table components, and reads live crypto prices itself.

The same package also runs inside a web page, through Pyodide in a worker. Only the edges change: requests reach the FastAPI application in memory instead of over HTTP, the network layer uses the browser's `fetch`, and the data folder is mirrored to IndexedDB. Functions, services and storage are shared, so code outside `aperture/browser` should not need to know which edition it is in; the few texts that do use `config.IN_BROWSER`. Imports of `statsmodels`, `sklearn` and `arch` must stay inside functions, as they arrive after the first screen. Details: [BROWSER_EDITION.md](BROWSER_EDITION.md).

## Set-up

`start.bat`, `start.command` and `start.sh` find a suitable Python or fetch a private one with uv, then run `start.py`. That builds `.venv` and the interface, fetching a private Node.js if needed, and repairs both when they are out of date. Versions and SHA-256 fingerprints are fixed in `start.sh`, `scripts/start.ps1` and `start.py`; change them together. `APERTURE_PRIVATE_TOOLS=1` ignores the computer's own Python and Node.js, which is how CI tests a computer with nothing installed.

## Memory and CPU

- pandas, statsmodels and scikit-learn parts load when first used. The embedding model loads on demand and unloads after ten idle minutes.
- `machine.py` looks at the cores, total memory and free memory at start (a container's own limits count) and sets the budget, the database's share and the number of jobs and threads. The reference laptop (4 cores, 16 GB, mostly free) gets 4 GB, 512 MB, and two jobs of two threads.
- It looks again every 15 seconds. While other programs use over 75% of the processor, or less than 900 MB is free, heavy calculations run one at a time. Below 600 MB caches are dropped. Below 300 MB a new heavy calculation is refused with an explanation.
- In the browser edition `engine/device.ts` sets the budget from what the browser tells, and asks before loading on a phone, under 4 GB of memory, with data saving on, or with little storage.
- Slow work runs in threads, so prices keep updating. Slow browser clients lose old ticks instead of growing a queue.

`APERTURE_*` variables in [.env.example](../.env.example) change these limits.

## Failure behaviour

| If | Then |
|---|---|
| A provider is down or blocked | The next source is used and named; other panels are unaffected |
| All sources fail | Stored data is shown as stale, or a clear error |
| The price stream drops | Reconnects with growing delays, then tries the other exchange |
| One block cannot be drawn | Only that panel shows a message |
| The disk is nearly full | Under 200 MB free, downloads are refused and stored data still opens. That room is left for your own changes. Set-up checks for 1.5 GB before it starts |
| A data file is damaged | It is renamed, never deleted. Your portfolios, notes and settings return from the newest sound copy in `backups` (one a day, last three kept); prices are downloaded again. `HLTH` says so |
| The program is killed while saving | Both databases roll back to the last complete change |
| A second copy is started on the same data | It is refused |
| An extension fails | It is reported in `EXT`; the terminal starts without it |
