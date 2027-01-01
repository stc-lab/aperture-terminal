# Project state

Version 0.1.0, 31 December 2026. Read this first when you pick the project up. Rules are in `CLAUDE.md`, how to change things in `docs/EXTENDING.md`, next work in `docs/DEVELOPMENT_ROADMAP.md`.

## Test results

Last run on Linux with Python 3.12 and Node 22.

| Check | Result |
|---|---|
| Backend tests | 233 passed |
| Interface unit tests | 33 passed |
| Browser tests | 8 passed |
| Browser edition | Every function runs on its own runtime with made-up data; 7 end-to-end tests passed in Chromium; live data checked by hand; the full S&P 500 copy completed without a failure |
| Lint, type check, build, generated docs | Clean |
| Set-up from a fresh copy | Works, 15 to 21 s with fast internet; 29 s with neither Python nor Node.js present |
| Connectors against real services | 23 working, 2 partly checked, 3 not confirmed, 4 need a key and were not tried. Details in `docs/DATA_SOURCES.md` |

CI passes on Linux, Windows and macOS with Python 3.11 and 3.13, including set-up on all three. Nobody has yet used the interface by hand on Windows or macOS.

## Features

*Done* means the calculation works, tests cover it, and its limits are shown on screen.

| Area | State | Limits | Next |
|---|---|---|---|
| Commands, panels, workspaces, reports, export | Done | Browser tab, no desktop shell | Optional shell |
| Fetching, storage, quality checks, provenance | Done | Daily bars; no intraday history in store | Intraday for selected assets |
| Live prices | Done for crypto | No free stream for shares | – |
| Company statements, valuation, earnings | Done | US filers. Segment and geographic revenue missing | Parse dimensional XBRL |
| Filings text, guidance, insiders, 13F | Built | Need `SET contact`; run live once | Check live |
| Guidance accuracy over time | Partial | Quotes and ranges only | Match to later results |
| Corporate actions | Partial | Dividends, buybacks and share counts. No ex-dates, spin-offs or merger calendar | Tag 8-K items |
| ETFs and funds | Partial | Prices with a key; 13F by manager | N-PORT holdings and look-through |
| Rates, bonds, auctions, money markets | Done | US focus; no corporate ratings | – |
| Currencies, commodities, energy | Done | Daily or monthly. No storage or crop reports | EIA and USDA with free keys |
| Crypto spot, derivatives, options, on-chain, DeFi | Done | No liquidations, unlock schedules or exchange flows | – |
| Macro | Done | Annual World Bank data plus US series | ONS, Eurostat |
| Alternative data | Done | No shipping or trade flows | UN Comtrade |
| Sentiment for ten markets | Seven live | UK, Europe and Asia need an imported index | – |
| Breadth | Crypto only | Share breadth needs many licensed prices | Breadth from imports |
| News | Done | Headlines only; tone from a word list | Compare with FinBERT |
| Search, embeddings, language change, graph | Done | No supplier or customer links | – |
| Quant tools, factors, events, regimes | Done | Daily data | – |
| Model laboratory | Done | No LSTM or transformer, on purpose (decision 9). No automatic drift monitor | Drift report |
| Portfolios, risk, optimiser, watchlists, alerts | Done | Manual positions. Alerts only while running | – |
| Browser edition | Published | Chromium only so far; closed sources in `docs/BROWSER_EDITION.md` | Try Firefox and Safari |
| Light edition for phones and tablets | Done | Tested on an emulated iPhone and iPad in Chromium, not on real devices. No share prices or news | Try real devices |
| Extensions and skills | Done | Not sandboxed | – |

## Known problems

- BLS and Open-Meteo refused the test address because its daily allowance was used up, so their live formats are unconfirmed. GDELT reset the connection.
- DBnomics stopped updating US labour data in January 2025. BLS takes over when it answers; otherwise the figures are marked out of date.
- US share prices without a key are Kraken tokenised-share proxies for a few large names only.
- Sources can change format without notice. A connector then reports an error and the next source is used.
- A search over more than about 100,000 passages will feel slow, because it scans them all.

## Next concrete tasks

1. With a contact set, run `AAPL INS`, `AAPL GUID`, `AAPL LANG` and `HOLD Berkshire Hathaway`, then update `docs/verification.json`.
2. Do the same for `USUNEMP GP`, `WX` and `ATTN bitcoin` from an ordinary home connection.
3. Use the interface by hand on Windows and macOS.
4. Check on the published site the sources listed as not confirmed in `docs/BROWSER_EDITION.md`.
5. Start the roadmap.
