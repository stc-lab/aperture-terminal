# Aperture Terminal

Local financial terminal: Python engine (`backend/aperture`), React interface (`frontend`), docs (`docs`).

- Start: `python start.py`. Backend tests: `cd backend && python -m pytest && ruff check .`. Frontend: `cd frontend && npm run build && npm test && npm run e2e`.
- Before changing anything, read `docs/EXTENDING.md`; for the overall shape, `docs/ARCHITECTURE.md`. Current status and gaps: `PROJECT_STATE.md`.
- Browser edition (same engine in a web page): `python scripts/build_browser.py --companies 5`, then `cd frontend && node e2e/engine-check.mjs && npm run e2e:browser`. See `docs/BROWSER_EDITION.md`.
- One decorated coroutine in `functions/` = command + form + help + panel. The interface has no function-specific code.
- `docs/DATA_SOURCES.md`, `DATA_LICENSING.md`, `DATA_DICTIONARY.md` and `FUNCTIONS.md` are generated: run `python scripts/build_docs.py`.

Rules:
- Zero required cost. No paid data, external language model, or hosted service may become a requirement.
- Never invent, fill or mislabel data. Every number carries provenance; missing stays missing; proxies say so.
- Read a source's terms before adding it. No scraping against terms, no paywall or limit avoidance.
- No look-ahead in any feature, score or backtest.
- No keys, personal data or downloaded market data in the repository. Test data is made up (`tests/fakeworld.py`).
- Keep function codes, parameter names and stored formats backward compatible.
- Report test failures as they are. Never skip or loosen a test to pass.
