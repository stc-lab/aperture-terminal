# Contributing

Bug reports, corrections to formulas and new free data sources are all welcome.

1. Run `python start.py --setup`, then install the test tools: `.venv/bin/python -m pip install -e "backend[dev]"` (`.venv\Scripts\python` on Windows).
2. Follow [docs/EXTENDING.md](docs/EXTENDING.md).
3. Run the checks listed at the end of that page.
4. Add a line to [CHANGELOG.md](CHANGELOG.md).

A change is ready when it has a test, its source and licence are declared, it fails with a clear message when the network is gone, and it has no look-ahead. New formulas need a reference value from a book, paper or independent implementation.

Do not include market data, API keys, holdings, names or email addresses in code, tests, screenshots or issues. Tests must not call real services; mark one `@pytest.mark.live` if it has to, and it will not run by default.

By contributing you agree to license your work under Apache-2.0.
