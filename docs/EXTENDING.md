# Extending the terminal

This is the shared reference for people and coding agents. Start with the smallest change that works: most ideas are one Python function.

## Where things are

```
backend/aperture/
  functions/   commands, by area (markets.py, company.py, ...)   base.py = View, Param and block helpers
  analytics/   calculations: take pandas, return pandas or dicts
  providers/   data sources                                     catalog.py = built-in instruments and source order
  services/    fetching, caching, live prices, news, portfolio
  nlp/         text
backend/tests/ fakeworld.py answers every provider with made-up data
frontend/src/  blocks/ draws each block type; App, Panel, layout
examples/extensions/  copy these
docs/parts/    hand-written text inside generated pages
```

**Extension or core?** An extension is one file in your data folder's `extensions` directory (`python start.py --data-folder`). It survives updates and needs no build. Change the core only for something everyone should have. Both use the same calls: `@api.function` in an extension is `@function` in core.

## Add a function (command, form, help and panel)

```python
from aperture.functions.base import Param, View, chart, col, line, table

API_VERSION = 1

def register(api):
    @api.function("GAPS", "Overnight Gaps", "Quant", "Largest opening gaps", [
        Param("symbol", "symbol", "BTC", "Security"),
        Param("count", "int", 10, "How many", lo=1, hi=100)])
    async def gaps(ctx, symbol, count) -> View:
        h = await ctx.market.history(symbol)                # fetched, stored, checked, sourced
        gap = (h.df["open"] / h.df["close"].shift() - 1).dropna()
        top = gap.reindex(gap.abs().sort_values(ascending=False).index)[:count]
        return View(f"{h.inst.symbol} Gaps", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings).add(
            chart([line("Gap", gap)]), table([col("d", "Date", "date"), col("g", "Gap", "chgpct")],
                                             [{"d": d, "g": g} for d, g in top.items()]))
```

Parameter kinds: `symbol symbols int float str text choice date`. `rest=True` takes all remaining words. `advanced=True` hides a field behind *Advanced*. Set `mutates=True` if the function changes stored data, so going back does not repeat it.

Blocks: `kv table chart plot heatmap gauge text menu treemap rank world_map` have helpers in `base.py`; `news surface graph flow quote keys upload` are plain dicts, so copy an existing use. Column formats: `num num0-4 pct chg chgpct big int bp date datetime year country badge bar`. `link="{symbol} GP"` makes a cell open a command.

Raise `ApertureError`, `NotFound` or `InsufficientData` with a sentence the user can act on. For heavy work use `async with ctx.heavy: await asyncio.to_thread(fn, ...)`.

## Add a chart study

`api.indicator(Indicator("CODE", "Name", fn, default_period, overlay=True))`, where `fn(df, n)` returns a Series or DataFrame. It must use past bars only. In core, a test checks this for every registered study. Example: `examples/extensions/zscore.py`.

## Add a model

`api.model(ModelSpec("id", "Name", "family", build, {"param": 1}))`, where `build(task, params)` returns a scikit-learn style estimator for `return`, `direction` or `volatility`. It then competes in `ML` under the same walk-forward test. Fix the random seed.

## Add a data source

1. **Read the terms first.** Automated personal use must be allowed. If you cannot link a page that allows it, stop.
2. Subclass `Provider` with `ProviderInfo` (licence, terms link, redistribution, limits), `hosts`, pacing and `datasets`. Set `persist=False` if storing is forbidden.
3. Implement `bars(inst, start)` and return `self.result(series_or_frame, dataset, url, frequency)`. Raise `ProviderError` when the format is not what you expect. Never invent a value.
4. Declare instruments with `refs={"provider_id": "its symbol"}`, or implement `resolve(symbol)` for open-ended catalogues.
5. In core: register it in `providers/catalog.py`, add a reply in `tests/fakeworld.py`, note a live check in `docs/verification.json`, and run `python scripts/build_docs.py`.

Example: `examples/extensions/boe_rate.py`. Use `self.http` only; it enforces the host list, limits and retries.

## Add an asset class

Add it to `AssetClass` in `core/schemas.py`, add instruments in `catalog.py`, and check `asset_classes=` on functions that should or should not accept it. Series with other calendars are aligned by `ctx.market.frame`.

## Add a block type

Return `{"type": "mine", ...}` from Python, draw it in `frontend/src/blocks/`, and add a case in `blocks/index.tsx` and in `report.py`. Use colours from `palette.ts` in order and keep a table or text alternative.

## Add a sentiment index or component

Edit `RECIPES` in `analytics/sentiment_index.py`. Give a sign and a weight; weights must sum to 1. Do not fit weights to returns.

## Before you finish

```bash
cd backend && python -m pytest && ruff check .
```

```bash
cd frontend && npm run build && npm test && npm run e2e
```

```bash
python scripts/build_docs.py --check
```

`test_functions.py` runs every function on the fake world and again with the network gone. Add a line to `COMMANDS` there if yours needs arguments, and add a reference test for any new formula.

In the browser edition a new source works only if it allows web pages (CORS). Test it with an `Origin` header, and if it refuses, add it to `CLOSED` in `aperture/browser/transport.py` so the reason is shown.

## Rules that keep it trustworthy

- No number without a source. No default in place of missing data. No proxy without the word proxy.
- Nothing at time *t* may use data after *t*, including scalers and thresholds.
- Never log, return or store a key outside `Credentials`. Never add personal data to code, tests or fixtures.
- Do not merge sources, hide a failed test, or call a result significant without a test.
- Keep existing codes, parameter names and stored formats working; saved workspaces and commands depend on them.
