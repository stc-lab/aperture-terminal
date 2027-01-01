# Architecture decisions

Each entry gives the choice, the alternatives, and what would change it.

**1. One local process, not services.** Chosen for memory, one-command start and no Docker. Rejected: microservices with Postgres, Redis and Kafka, which cost gigabytes and solve problems a single user does not have. Revisit for a multi-user server.

**2. DuckDB for series, SQLite for state.** DuckDB scans columns fast and lives in one file; SQLite is better at small writes and has full-text search. Rejected: Postgres with TimescaleDB (a server to run), Parquet files only (awkward updates and revisions), one SQLite file for all (slow scans).

**3. Vite and React, not Next.js.** The interface is a local single page, so server rendering adds a second runtime for nothing. Rejected: Electron or Tauri for now; a browser tab is already installed. A desktop shell can wrap the same page later.

**4. Functions return data, the interface draws it.** One Python file adds a command, form, help and panel. Rejected: a React component per function, which would double the work of every extension. The cost is that unusual layouts need a new block type.

**5. Own connectors, not OpenBB.** OpenBB was reviewed. It is a capable project, but its core is AGPL, it brings a large dependency tree, and several free paths go through Yahoo, whose terms do not allow it. Small connectors with declared licences are easier to audit.

**6. No Yahoo Finance or CNN index.** Their terms do not permit automated collection. The gap in share prices is stated openly instead.

**7. Sources are never merged.** Different closes are a fact about the market. The first source is used and named, and `SRC` shows the differences.

**8. FRED in memory only.** Its API terms prohibit caching and use in training models, so it bypasses storage and the laboratory refuses it. Treasury, New York Fed and DBnomics cover most of the same ground.

**9. scikit-learn, not PyTorch.** There are only a few thousand daily rows per market, simple models already fail to beat the baselines there, and torch adds gigabytes. Extensions can register any model.

**10. MiniLM on ONNX Runtime, and a plain scan.** 79 MB, CPU only, and fast enough for tens of thousands of passages. Rejected: FAISS or Qdrant, whose indexes pay off only at much larger sizes, and any hosted embedding service.

**11. Percentile ranks for sentiment.** They assume no distribution, are bounded, and use only the past. Rejected: z-scores, which volatility's fat tails distort, and fitted weights, which would overfit. Weights are judgement and are shown.

**12. No login, therefore no network access.** The server refuses to listen beyond this computer and rejects requests from other sites. Rejected: optional remote access without authentication.

**13. Extensions are approved by content hash.** They are ordinary Python with your permissions; a sandbox would promise safety that Python cannot give. Approval of the exact file, repeated after any change, is an honest control.

**14. The browser edition runs the real engine, through Pyodide.** One code base, every function, and no server that would hold people's data. The cost is a 70 MB first visit and a slower engine. Rejected: a hosted backend (cost, accounts and other people's keys), rewriting the engine in TypeScript (two sets of calculations that would drift apart), and public CORS proxies (a stranger would see every request, and it sidesteps the source's choice). Sources that refuse web pages are copied nightly only when their data is in the public domain. Revisit if Pyodide stops shipping DuckDB or the scientific packages.
