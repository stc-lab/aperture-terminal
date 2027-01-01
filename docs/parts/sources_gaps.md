## Order of use

For each security the first enabled source with current data wins, and the panel names it. If it fails or has stopped updating, the next is tried; if all fail, stored data is shown and marked stale. `SET prefer crypto kraken` changes the order, `SRC` compares sources, and `HLTH` shows which are up.

## What is not here, and why

| Missing | Reason | What you can do |
|---|---|---|
| Official US equity prices without a key | Exchanges license them; no free source allows keyless automated use | Add a free Twelve Data or Tiingo key in `SET`, or `IMPORT` a CSV. Without either, some large US names show Kraken tokenised-share prices, always labelled as a proxy |
| FTSE 100, Euro Stoxx 50, Nikkei 225 levels | Index owners restrict them | `IMPORT` them as `UKX`, `SX5E`, `NKY`; their sentiment indices then work |
| Analyst consensus | Sold by vendors | Type your own figure into `EARN` |
| Equity option chains | OPRA licensing | Option analytics cover crypto; `OVME` prices any contract you type |
| Supplier and customer links | No structured free source | `GRAPH` shows sourced relationships only |
| Earnings-call transcripts | Copyright | Upload your own copy with `SRCH`; `GUID` reads filed press releases |
| Yahoo Finance, CNN Fear & Greed | Terms do not allow automated collection | Not planned |

FRED is supported with your own key, but its terms forbid caching and model training. Its data stays in memory, cannot be exported, and is refused by the model laboratory.
