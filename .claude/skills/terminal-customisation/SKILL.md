---
name: terminal-customisation
description: Customise or extend Aperture Terminal. Use when asked to add or change a terminal function, command, panel, chart, indicator, data source, dataset, asset class, sentiment index, quant or machine-learning model, alert or extension in this repository, or to explain how such a change should be made.
---

# Customising Aperture Terminal

1. Read `docs/EXTENDING.md`. It has the folder map, a recipe for each kind of change, and the rules. Read `docs/ARCHITECTURE.md` only if the change crosses layers.
2. Choose the smallest form:

| Request | Do this | Start from |
|---|---|---|
| A new screen, command or table | One function | any short one in `backend/aperture/functions/` |
| A personal tool | Extension file, no core change | `examples/extensions/zscore.py` |
| A chart study | `Indicator` | `analytics/technical.py` |
| A data source | `Provider`, after reading its terms | `examples/extensions/boe_rate.py` |
| A model | `ModelSpec` | `analytics/ml.py` |
| A new kind of drawing | Block type | `frontend/src/blocks/` |

3. Look for an existing function first: `docs/FUNCTIONS.md`. Extending one is better than adding a near copy.
4. Write it, then test it: `cd backend && python -m pytest && ruff check .`. For frontend changes also run `npm run build && npm test && npm run e2e` in `frontend`.
5. Run `python scripts/build_docs.py`, and add a line to `CHANGELOG.md`.

Never: invent data or fill gaps, use a source whose terms forbid it, look ahead in time, expose or commit a key, put personal information in the repository, rename existing codes, or weaken a test to make it pass.

## Example

"Add a screen that ranks my watchlist by 30-day volatility." Copy the shape of `STRETCH` in `examples/extensions/zscore.py`: take `symbols`, call `ctx.market.history`, compute with past data, return a table with `link="{symbol} RV"`, attach `h.provenance`. Run it with `EXT approve` for an extension, or add it to `functions/markets.py` and let `test_functions.py` cover it.
