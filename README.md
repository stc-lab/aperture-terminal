# Aperture Terminal

A free, local-first financial terminal. It covers crypto, equities, rates, currencies, commodities, options, macro and news from public sources, and adds sentiment indices, risk, quant tools and a model laboratory. Everything runs on your computer. There is no account, no subscription and no external AI service.

![Overview workspace: main menu, watchlist, crypto heat map and a Bitcoin chart](docs/images/overview.png)

> For research and learning. It is not investment advice, and it does not place trades. Please read the [risks](#risks-to-know-about) before you use it.

## Install

You need an internet connection and about 1.2 GB of disk space. Nothing has to be installed first. Download this folder, then:

| | |
|---|---|
| Windows | Double-click `start.bat` |
| macOS | Double-click `start.command` |
| Linux | Run `./start.sh` |

The first run takes a few minutes, then your browser opens `http://127.0.0.1:8750`. Stop it with Ctrl+C. Windows and macOS may ask you to confirm the first time, because the file came from the internet.

The program sets itself up:
- It uses Python and Node.js if you have suitable versions. Otherwise it downloads private copies from their official sources and checks each against a fixed fingerprint.
- Everything goes inside this folder (`.tools`, `.venv`, `frontend/node_modules`), apart from the usual download caches. No administrator rights are used.
- It chooses memory and processor limits to suit the computer, slows down while other programs need it, stops downloading when the disk is nearly full, and uses another port if 8750 is taken.
- It repairs its environment after an update, a moved folder or a Python upgrade.

If you already have Python 3.11 or newer, `python start.py` does the same.

| | |
|---|---|
| ![Apple's earnings, valuation and statements built from filings](docs/images/company.png) | ![Model tests, correlations and the crypto sentiment index](docs/images/quant.png) |

### Or run it in a browser, with nothing to install

The same terminal can be published as a static web page, for example on GitHub Pages. The engine runs inside the page and your settings and data stay in that browser. Some sources refuse web pages, so it has less data than the installed version. [How to publish it, and what differs](docs/BROWSER_EDITION.md).

Phones and tablets open a light version, which starts in seconds and needs little memory. Anyone can use it by adding `lite/` to the address.

## First five minutes

Type into the line at the top of a panel and press Enter.

| Type | To see |
|---|---|
| `BTC GP` | A price chart. Add studies: `BTC GP RSI,BB:20` |
| `FNG` | The sentiment centre |
| `CRV` | The US yield curve |
| `AAPL FA` | Financial statements from SEC filings |
| `CORR BTC ETH WTI EURUSD` | A correlation matrix |
| `BTC ML volatility` | Models tested against a simple baseline |
| `HELP` | All functions, or `HELP GP` for one |

`Ctrl+K` jumps to the command line, `Alt+1` to `Alt+8` picks a panel, `F2` to `F9` open markets, and `Alt+Left` goes back. Panels can be split, dragged, resized and linked, and workspaces can be saved. [All functions](docs/FUNCTIONS.md).

## What to expect

- **Every number shows its source.** Click *Source* under a panel for the provider, dates, freshness and licence. Missing values stay blank, and old data is marked stale.
- **It is light.** On a 4-core, 16 GB machine it used 200 MB at start and under 500 MB with charts, models and document search in use. [Measurements](docs/MODEL_VALIDATION.md#performance).
- **US share prices need a free key.** Official prices are licensed, so without a key some large names show Kraken's tokenised-share prices, labelled as a proxy. Add a free Twelve Data or Tiingo key in `SET`, or `IMPORT` a CSV. Company financials need no key. Filing documents, insider trades and 13F holdings need `SET contact` with an email address, because the SEC asks automated tools for one. It goes to sec.gov only.
- **Some data is for non-commercial use only,** including the default crypto history. Read [data licensing](docs/DATA_LICENSING.md) before you share or sell anything.
- **23 of the 28 connectors that need no account are confirmed working live.** [Data sources](docs/DATA_SOURCES.md) shows the status of each.
- **The models rarely win.** In our tests none beat a simple baseline significantly. [The results](docs/MODEL_VALIDATION.md) are published as they came out.

## Risks to know about

**Your money**
- **Nothing here is advice.** Sentiment scores, model forecasts, risk figures and portfolio tools can be wrong. Do not rely on them alone for a financial decision.
- **Data can be late, incomplete or wrong.** It comes from free public sources. Check anything important with the original source or your broker.

**Your keys and data**
- **API keys are stored unencrypted.** Anyone who can use your computer account or browser profile can read them. Use free data keys only, never one that can trade, withdraw or spend.
- **Portfolios and notes are not encrypted** either, and there is no password. Be careful on a shared computer.
- **Data sources see your requests.** They receive your internet address and the symbol or search text they need to answer. Your portfolios and notes are not sent.

**The installed version**
- **Extensions have full access to your computer.** They are ordinary programs and are not sandboxed. Approve only files you have read and trust.
- **Libraries are not locked to exact versions.** Set-up installs recent releases of the Python packages, so a faulty or malicious future release could reach a new installation.
- **Safety copies are on the same disk.** They help with a damaged file, not with a lost or broken computer. Keep your own copy of the data folder.

**The browser version**
- **Clearing the browser's data erases everything,** and a browser may also clear it when space runs out. Download a backup from the *Browser data* menu, or from *More* in the light version.
- **You trust whoever publishes the page,** because they can change it. Sites under the same `github.io` account can also read each other's stored data, including keys.
- **It has been tested in Chromium only.** Safari, Firefox and phones may not work properly.

**Not yet tested or checked**
- Automated tests start the program on Windows, macOS and Linux, but nobody has yet used it by hand on Windows or macOS.
- The code has had automated scans and a basic review, not an independent security audit. It comes without a warranty, as the [licence](LICENSE) says.

[Security](SECURITY.md) explains the protections and how to report a problem.

## Documentation

| | |
|---|---|
| [Functions](docs/FUNCTIONS.md) | Every command |
| [Data sources](docs/DATA_SOURCES.md), [licensing](docs/DATA_LICENSING.md), [dictionary](docs/DATA_DICTIONARY.md) | What the data is and what you may do with it |
| [Methodology](docs/QUANTITATIVE_METHODOLOGY.md), [model validation](docs/MODEL_VALIDATION.md) | How numbers are calculated and how well models did |
| [Browser edition](docs/BROWSER_EDITION.md) | Publishing it as a web page, and its limits |
| [Architecture](docs/ARCHITECTURE.md), [decisions](docs/adr/README.md) | How it is built and why |
| [Extending](docs/EXTENDING.md), [contributing](CONTRIBUTING.md) | Adding functions, sources, studies and models |
| [Security](SECURITY.md), [roadmap](docs/DEVELOPMENT_ROADMAP.md), [project state](PROJECT_STATE.md), [changelog](CHANGELOG.md) | |

## Licence

Code: [Apache-2.0](LICENSE), with third-party notices in [NOTICE](NOTICE). Data belongs to its providers. Charts use [TradingView Lightweight Charts](https://www.tradingview.com/lightweight-charts/). Independent of Bloomberg L.P. and every data provider.
