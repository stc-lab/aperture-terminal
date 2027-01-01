# Changelog

Format: [Keep a Changelog](https://keepachangelog.com). Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

### Added
- Four diagram types: heat map tiles, world map, money flow and ranked bars. Every one has a table, printed values or both, and appears in reports as a table.
- `OVER`, a market overview that now opens in the first workspace; `WMAP`, a world map of growth, inflation, unemployment, income, current account and ageing; a money-flow diagram and profit chart in `FA`; tiles in `EQS` and `PORT`.
- Light edition: a Home page with a live crypto heat map, risk gauges, world map, movers, company map and yield curve; overview maps for companies and economies; comparison of up to five securities with correlation; moving averages, Bollinger bands, RSI and drawdown; and portfolio risk over the past year. All of it is worked out on the device.
- Light edition for phones and tablets, at `lite/` on the published site: live crypto prices, currencies, commodities, rates, company accounts, economies, a watchlist and a portfolio, with no engine to load. Phones and tablets open it by themselves, and anyone can choose it.
- Browser edition: the full terminal as a static web page, with data kept in the browser, backup, restore and erase. A workflow publishes it on GitHub Pages once Pages is switched on.
- The program sets up its own environment: `start.bat`, `start.command` and `start.sh` need nothing installed, and fetch private copies of Python and Node.js when they are missing.
- Memory and processor limits follow the computer. `APERTURE_MEMORY_MB`, `APERTURE_WORKERS` and `APERTURE_DUCKDB_MB` still override them.
- It adapts while running: fewer heavy calculations at once when the processor or memory is busy, none when memory is nearly used up, and no downloads when the disk is nearly full.
- Daily safety copies of your portfolios, notes and settings. A damaged data file is set aside and replaced instead of stopping the start.
- Browser edition: asks before loading on a phone or small device, and uses less memory there.
- A busy port is avoided, a second start opens the running terminal, and a broken or moved environment is rebuilt.

### Changed
- New look in every edition, built on the conventions of professional market terminals: black, flat and square, one narrow typeface, amber labels with white values, filled amber entry fields, a red bar of numbered actions, yellow market keys, a green GO key, and line charts with a last, high, average and low box. Several bar series in one chart now stand side by side. The light edition shows three panels on a large tablet.

### Fixed
- The US yield curve failed from 1 January until the first trading day of the year.
- A company typed on the first start, before the US listings have loaded, is no longer called unknown. The command waits for the listings.
- Browser edition: a statistics command given while its packages were still installing could fail with an internal error. It now waits.
- A maximised panel, and any panel on a small screen, now fills the whole width.

## [0.1.0] - 2026-12-31

First release.

### Added
- Command-driven terminal with linked, resizable panels, saved workspaces, forms, help and keyboard control.
- 90 functions across markets, companies, crypto, rates, currencies, macro, news, sentiment, quant, machine learning, portfolios and research.
- 32 data connectors, 28 without an account, each with declared licence, limits and provenance.
- Local storage with revisions, quality checks and fallback between sources.
- Transparent sentiment indices for ten markets; three need an index you import.
- Walk-forward model laboratory with baselines, significance tests and an experiment log.
- Local document search by keyword and meaning, filing language comparison and a sourced knowledge graph.
- Reports as single HTML files with sources, and CSV and Parquet export.
- Extensions approved by content hash, two examples and an agent skill.
- Three reproducible studies, with results published as they came out.

### Known limits
See [PROJECT_STATE.md](PROJECT_STATE.md#known-problems).
