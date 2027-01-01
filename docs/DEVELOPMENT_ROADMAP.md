# Development roadmap

In order of value for effort. Finished work is in the [changelog](../CHANGELOG.md), current gaps in [project state](../PROJECT_STATE.md).

## 0.2: confirm and deepen

- Confirm the remaining connectors live, on all three operating systems.
- Segment and geographic revenue from dimensional XBRL.
- Fund holdings from SEC N-PORT, with overlap and look-through for portfolios.
- Guidance accuracy: match each quoted range with the later result.
- A calendar from 8-K items, central banks and statistical releases.

## 0.3: wider data

- EIA storage and refinery data, USDA crop reports and UN Comtrade flows, each with the user's own free key.
- ONS, Eurostat and Companies House.
- FINRA short interest, if its terms allow it.
- Intraday bars for selected assets, with a retention limit.

## 0.4: research

- FinBERT on ONNX against the word list, on labelled headlines, kept only if clearly better.
- Drift report for logged models.
- Studies: does a change in filing language precede results? How do assets behave across macro regimes? Does futures positioning lead prices?

## Later

- Optional desktop shell.
- Extensions in a separate process with declared permissions.
- An approximate index, if document stores outgrow a full scan.

## Not planned

Order execution, required accounts or hosted services, external language models, sources whose terms forbid automated use, and claims of predictive power without out-of-sample evidence.
