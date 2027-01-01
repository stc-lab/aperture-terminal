# Browser edition

The whole terminal as a web page. There is no server and no account: the Python engine is compiled to WebAssembly and runs inside the page, and your data stays in your browser. Any static host can serve it, including GitHub Pages.

## Publish it on GitHub Pages

1. In the repository, open **Settings > Pages** and set **Source** to **GitHub Actions**.
2. Open **Actions > pages > Run workflow**, or push to `main`.

The address is `https://ACCOUNT.github.io/REPOSITORY/`. GitHub serves websites from `github.io`, not `github.com`. The workflow does nothing while Pages is off, and once on it republishes every night so that copied data stays current. GitHub pauses scheduled workflows in public repositories after 60 days without activity; *Source* under a panel always shows the age of a copy.

Before you publish:

- **The site is public**, even if the repository is private. Pages from a private repository needs a paid GitHub plan. A public repository also shows the name and email address in every commit.
- **All Pages sites of one account share browser storage.** Another site under the same `ACCOUNT.github.io` could read the keys and data saved here. Publish only sites you trust under that account.
- Optional: set a repository secret (not a variable, which would appear in public logs) `SEC_CONTACT` to an address the SEC can reach you at. It asks automated tools for one. It is sent to sec.gov only.

## Build it yourself

```bash
pip install -e backend
```

```bash
python scripts/build_browser.py --companies 5
```

This writes `frontend/dist-browser`. Leave out `--companies` to copy the whole S&P 500, about three minutes and 21 MB. The first build downloads a 340 MB runtime archive, checked against a fixed fingerprint and kept in `.browser-cache`. The folder must be served over HTTP; opening `index.html` as a file does not work.

## Your data

| | |
|---|---|
| Where | IndexedDB of this browser, for this site. The panel layout is in local storage |
| Saved | A change to portfolios, notes, alerts, workspaces, keys or settings is saved before its result appears. Downloaded prices are saved every 20 seconds and when you leave the tab |
| API keys | Stored unencrypted. Use free keys only, never one that can trade or spend |
| Backup | **Browser data** in the top bar: download, restore or erase everything. Backups leave out API keys |
| Lost when | You clear site data, use a private window, or change browser or device. Safari may delete it after seven days without a visit. Keep a backup |
| Tabs | One at a time. A second tab waits, because two engines would overwrite each other |

Requests go from your browser straight to the data sources. Nothing passes through the site's owner or a third party.

## What is different from the installed version

A web page may read a source only if the source allows it. Where one does not, and its data is in the public domain, the site carries a nightly copy. Panels say when a number comes from a copy, and when the copy was made.

| Source | In the browser |
|---|---|
| Crypto prices, options and live stream, DeFi, FX, commodities, macro, CFTC, FINRA, filing lists, weather | Direct |
| US Treasury yield curve, OFR stress index, Federal Reserve releases | Site copy |
| Company financials from the SEC | Site copy, S&P 500 members, statement lines only |
| Filing text, insider trades, 13F holdings, filing language | Not available: the SEC does not allow web pages |
| ECB and BBC headlines, Ken French factors, Blockchain.com charts | Not available: not allowed, and not ours to copy |
| Other headlines, GDELT, and Tiingo, Twelve Data, Alpha Vantage and FRED with your key | Not confirmed. The page tries, and explains a refusal |
| Search by meaning (embedding model) | Not available. Keyword search works |

It is also slower. The first visit downloads about 70 MB, and the first market overview fetches about 550 small files. In our tests on a fast connection the first screen took 10 seconds and every panel was filled after 50; a return visit took 15. Long model runs hold up other panels, because a page has one engine thread. Tested in Chromium only. It needs a current browser and about 400 MB of memory, so it is best on a computer. Phones and tablets open the light edition instead. A device with under 4 GB of memory, data saving or little free storage is asked first, before anything large is downloaded.

Every visitor has a separate terminal. Portfolios, notes, alerts, keys and layout are kept in that visitor's browser, and nobody else, including the site's owner, can see them.

## Light edition

`ADDRESS/lite/` is a separate small app for phones, tablets and anyone who prefers it. It has no engine in the page. In our tests the first screen needed about 0.4 MB and the page's own code used about 10 MB of memory. Phones and tablets are sent there; `ADDRESS/?full` opens the full terminal on them, and that choice is remembered.

| | |
|---|---|
| Live | Crypto prices and charts, read from Coinbase by the visitor's device. The stream stops while the page is hidden |
| Nightly | Currencies, commodities, indices, rates, US economy, yield curve, auctions, futures positioning, world maps, 22 countries, and the accounts and dividends of S&P 500 members |
| Worked out on the device | Comparison and correlation of up to five securities, moving averages, Bollinger bands, RSI, drawdown, volatility, and what today's portfolio would have done over the past year |
| Yours | A watchlist, and a portfolio of crypto and cash, in this browser's local storage. Backups are separate from the full edition's |
| Command line | A security (`BTC`, `AAPL`), a page of it (`AAPL DVD`), a function (`HOME`, `MKT`, `PORT`, `EQS`, `ECO`, `CRV`, `MMKT`, `AUCT`, `COT`, `WMAP`, `COMP BTC ETH`, `HELP`), or any number shown on the screen: beside a row, or in the red bar |
| Not there | The other functions, models, options, news, alerts, notes, and share prices, which no free source allows to be republished |

`aperture/browser/lite.py` runs the ordinary functions during the nightly build and saves their results. Its network layer refuses every provider whose declared `redistribution` is not `public-domain`, `open` or `attribution`. To add a page, add its function to `PAGES` there, and its title to `PAGES` in `frontend/src/lite/parts.tsx`.

## How it works

`frontend/src/engine/worker.ts` starts [Pyodide](https://pyodide.org) in a worker and loads the unchanged `backend/aperture` package. `aperture/browser/engine.py` calls the FastAPI application in memory, so both editions speak the same protocol and a new function works in both. `aperture/browser/transport.py` replaces the network layer and holds the list of closed sources. `aperture/browser/snapshot.py` makes the nightly copies with the ordinary connectors.

The browser runtime has its own library versions, so after changing calculations run every function on it:

```bash
cd frontend && node e2e/engine-check.mjs && npm run e2e:browser
```
