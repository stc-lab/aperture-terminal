"""Built-in instruments, connector construction and per-asset-class fallback order."""

from __future__ import annotations

from ..config import Credentials, Settings
from ..core.schemas import AssetClass, Instrument
from . import alternative, binance_archive, crypto_live, keyed, news, official, open_data, sec
from .base import Provider, ProviderSet
from .open_data import FX_COUNTRIES

PROVIDERS: list[type[Provider]] = [
    open_data.OpenDataProvider, binance_archive.BinanceArchiveProvider, crypto_live.CoinbaseProvider, crypto_live.KrakenProvider,
    crypto_live.OkxProvider, crypto_live.DeribitProvider, official.TreasuryProvider, official.NyFedProvider, official.OfrProvider,
    official.WorldBankProvider, official.DbnomicsProvider, official.BlsProvider, official.EcbProvider, official.CftcProvider,
    official.FinraProvider, sec.SecProvider, news.RssProvider, news.GdeltProvider, alternative.AlternativeMeProvider,
    alternative.BlockchainInfoProvider, alternative.MempoolProvider, alternative.DefiLlamaProvider, alternative.KenFrenchProvider,
    alternative.GleifProvider, alternative.OpenAlexProvider, alternative.HazardProvider, alternative.OpenMeteoProvider,
    alternative.CarbonIntensityProvider, keyed.TiingoProvider, keyed.TwelveDataProvider, keyed.AlphaVantageProvider, alternative.FredProvider,
]
# History sources are tried in this order; the first that answers wins. Sources are never spliced together.
HISTORY_ORDER = ["user_import", "treasury", "nyfed", "ofr", "ecb", "tiingo", "twelvedata", "alphavantage", "binance_archive", "opendata", "dbnomics", "bls",
                 "coinbase", "kraken", "deribit", "worldbank", "alternativeme", "blockchaincom", "defillama", "fred"]
QUOTE_ORDER = ["coinbase", "kraken"]

CRYPTO = [  # symbol, name, sector, kraken pair (coinbase and binance pairs follow a rule)
    ("BTC", "Bitcoin", "Store of value", "XBTUSD"), ("ETH", "Ethereum", "Smart contract L1", "ETHUSD"),
    ("SOL", "Solana", "Smart contract L1", "SOLUSD"), ("XRP", "XRP", "Payments", "XRPUSD"), ("BNB", "BNB", "Exchange", "BNBUSD"),
    ("DOGE", "Dogecoin", "Meme", "XDGUSD"), ("ADA", "Cardano", "Smart contract L1", "ADAUSD"), ("TRX", "TRON", "Smart contract L1", "TRXUSD"),
    ("AVAX", "Avalanche", "Smart contract L1", "AVAXUSD"), ("LINK", "Chainlink", "Oracle", "LINKUSD"), ("DOT", "Polkadot", "Interoperability", "DOTUSD"),
    ("LTC", "Litecoin", "Payments", "LTCUSD"), ("BCH", "Bitcoin Cash", "Payments", "BCHUSD"), ("XLM", "Stellar", "Payments", "XLMUSD"),
    ("UNI", "Uniswap", "DeFi", "UNIUSD"), ("AAVE", "Aave", "DeFi", "AAVEUSD"), ("ATOM", "Cosmos", "Interoperability", "ATOMUSD"),
    ("ETC", "Ethereum Classic", "Smart contract L1", "ETCUSD"), ("FIL", "Filecoin", "Storage", "FILUSD"), ("NEAR", "NEAR Protocol", "Smart contract L1", "NEARUSD"),
    ("ALGO", "Algorand", "Smart contract L1", "ALGOUSD"), ("ICP", "Internet Computer", "Smart contract L1", "ICPUSD"), ("SUI", "Sui", "Smart contract L1", "SUIUSD"),
    ("APT", "Aptos", "Smart contract L1", "APTUSD"), ("ARB", "Arbitrum", "Layer 2", "ARBUSD"), ("OP", "Optimism", "Layer 2", "OPUSD"),
    ("INJ", "Injective", "DeFi", "INJUSD"), ("CRV", "Curve DAO", "DeFi", "CRVUSD"), ("LDO", "Lido DAO", "DeFi", "LDOUSD"), ("GRT", "The Graph", "Infrastructure", "GRTUSD"),
    ("HBAR", "Hedera", "Smart contract L1", "HBARUSD"), ("SHIB", "Shiba Inu", "Meme", "SHIBUSD"), ("PEPE", "Pepe", "Meme", "PEPEUSD"),
    ("TAO", "Bittensor", "AI", "TAOUSD"), ("FET", "Artificial Superintelligence Alliance", "AI", "FETUSD"),
]
DERIVATIVES = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE"]
FX_MAJORS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD", "USDCNY", "USDINR", "USDKRW", "USDMXN", "USDBRL", "USDSEK",
             "USDNOK", "USDSGD", "USDZAR", "EURGBP", "EURJPY", "GBPJPY", "EURCHF"]
CURRENCIES = {*FX_COUNTRIES.values(), "USD"}


def fx(pair: str) -> Instrument:
    base, quote = pair[:3], pair[3:]
    refs = {"opendata": f"fx:{base}/{quote}"}
    if base == "EUR":
        refs["ecb"] = f"EXR/D.{quote}.EUR.SP00.A"
    return Instrument(id=f"fx:{pair}", symbol=pair, name=f"{base}/{quote}", asset_class=AssetClass.FX, currency=quote, refs=refs, aliases=[f"{base}/{quote}"])


def seeds() -> list[Instrument]:
    out: list[Instrument] = []
    A = AssetClass

    def add(id, symbol, name, cls, unit="", refs=None, aliases=(), currency="", sector="", country="", **meta):
        out.append(Instrument(id=id, symbol=symbol, name=name, asset_class=cls, unit=unit, refs=refs or {}, aliases=list(aliases), currency=currency, sector=sector, country=country, meta=meta))

    for sym, name, sector, kraken in CRYPTO:
        add(f"crypto:{sym}", sym, name, A.CRYPTO, "USD", {"binance_archive": f"{sym}USDT", "coinbase": f"{sym}-USD", "kraken": kraken},
            [f"{sym}USD", f"{sym}-USD", name.split()[0]], "USD", sector)
    for sym in DERIVATIVES:
        for key, ref, label, unit in (("FUND", f"um:funding:{sym}USDT", "perpetual funding", "%/day"), ("OI", f"um:metrics:{sym}USDT:oi", "open interest", "USD"),
                                      ("LS", f"um:metrics:{sym}USDT:ls", "long/short account ratio", "ratio"), ("TAKER", f"um:metrics:{sym}USDT:taker", "taker buy/sell ratio", "ratio")):
            add(f"crypto-metric:{sym}:{key}", f"{sym}.{key}", f"{sym} {label}", A.INDEX, unit, {"binance_archive": ref}, sector="Derivatives")
    for ccy in ("BTC", "ETH"):
        add(f"index:DVOL:{ccy}", f"{ccy}.DVOL", f"Deribit {ccy} volatility index", A.INDEX, "vol points", {"deribit": ccy}, sector="Volatility")
    out.extend(fx(p) for p in FX_MAJORS)
    add("commodity:BRENT", "BRENT", "Brent crude spot", A.COMMODITY, "USD/bbl", {"opendata": "brent"}, ["CO1", "UKOIL"], "USD", "Energy")
    add("commodity:WTI", "WTI", "WTI crude spot, Cushing", A.COMMODITY, "USD/bbl", {"opendata": "wti"}, ["CL1", "OIL", "USOIL"], "USD", "Energy")
    add("commodity:NATGAS", "NATGAS", "Henry Hub natural gas spot", A.COMMODITY, "USD/MMBtu", {"opendata": "natgas"}, ["NG1", "GAS"], "USD", "Energy")
    add("commodity:GOLD", "GOLD", "Gold, monthly average", A.COMMODITY, "USD/oz", {"opendata": "gold"}, ["XAU", "XAUUSD"], "USD", "Metals")
    add("index:VIX", "VIX", "Cboe Volatility Index", A.INDEX, "vol points", {"opendata": "vix"}, sector="Volatility", country="US")
    add("index:SPX", "SPX", "S&P 500, monthly average", A.INDEX, "index", {"opendata": "spx"}, ["SP500"], "USD", "Equity index", "US")
    add("index:CAPE", "CAPE", "S&P 500 cyclically adjusted P/E", A.INDEX, "ratio", {"opendata": "spx_pe10"}, ["PE10"], sector="Valuation", country="US")
    add("index:SPXEPS", "SPXEPS", "S&P 500 trailing earnings", A.INDEX, "USD", {"opendata": "spx_eps"}, sector="Valuation", country="US")
    add("index:SPXDIV", "SPXDIV", "S&P 500 trailing dividends", A.INDEX, "USD", {"opendata": "spx_div"}, sector="Valuation", country="US")
    add("index:OFRFSI", "OFRFSI", "OFR Financial Stress Index", A.INDEX, "index", {"ofr": "OFR FSI"}, ["FSI"], sector="Stress")
    add("index:FSICREDIT", "FSICREDIT", "OFR FSI: credit contribution", A.INDEX, "index", {"ofr": "Credit"}, sector="Stress")
    add("index:FSIFUNDING", "FSIFUNDING", "OFR FSI: funding contribution", A.INDEX, "index", {"ofr": "Funding"}, sector="Stress")
    add("index:CFNG", "CFNG", "Alternative.me Crypto Fear & Greed", A.INDEX, "0-100", {"alternativeme": "fng"}, sector="Sentiment")
    for tenor, sym in (("1 Mo", "US1M"), ("3 Mo", "US3M"), ("6 Mo", "US6M"), ("1 Yr", "US1Y"), ("2 Yr", "US2Y"), ("5 Yr", "US5Y"), ("10 Yr", "US10Y"), ("30 Yr", "US30Y")):
        add(f"rate:{sym}", sym, f"US Treasury {tenor} par yield", A.RATE, "%", {"treasury": f"nominal:{tenor}"} | ({"opendata": "us10y"} if sym == "US10Y" else {}), country="US", sector="Government")
    for tenor, sym in (("5 Yr", "US5YR"), ("10 Yr", "US10YR"), ("30 Yr", "US30YR")):
        add(f"rate:{sym}", sym, f"US TIPS {tenor} real yield", A.RATE, "%", {"treasury": f"real:{tenor}"}, country="US", sector="Government")
    add("rate:SOFR", "SOFR", "Secured Overnight Financing Rate", A.RATE, "%", {"nyfed": "secured/sofr"}, country="US", sector="Money market")
    add("rate:EFFR", "EFFR", "Effective federal funds rate", A.RATE, "%", {"nyfed": "unsecured/effr"}, ["FEDFUNDS"], country="US", sector="Money market")
    add("rate:ECBDFR", "ECBDFR", "ECB deposit facility rate", A.RATE, "%", {"ecb": "FM/D.U2.EUR.4F.KR.DFR.LEV"}, country="EU", sector="Policy rate")
    for sym, name, bls, dbn, unit in (("USCPI", "US CPI, all items, NSA", "CUUR0000SA0", "BLS/cu/CUUR0000SA0", "index"), ("USCORECPI", "US core CPI, SA", "CUSR0000SA0L1E", "BLS/cu/CUSR0000SA0L1E", "index"),
                                      ("USUNEMP", "US unemployment rate, SA", "LNS14000000", "BLS/ln/LNS14000000", "%"), ("USNFP", "US nonfarm payrolls, SA", "CES0000000001", "BLS/ce/CES0000000001", "thousands"),
                                      ("USAHE", "US average hourly earnings, SA", "CES0500000003", "BLS/ce/CES0500000003", "USD")):
        add(f"macro:{sym}", sym, name, A.MACRO, unit, ({"opendata": "uscpi"} if sym == "USCPI" else {}) | {"dbnomics": dbn, "bls": bls}, country="US", sector="Prices" if "CPI" in sym else "Labour")
    for sym, name, ref, unit in (("BTC.ADDR", "Bitcoin active addresses", "n-unique-addresses", "addresses"), ("BTC.TX", "Bitcoin transactions per day", "n-transactions", "count"),
                                 ("BTC.HASH", "Bitcoin hash rate", "hash-rate", "TH/s"), ("BTC.DIFF", "Bitcoin difficulty", "difficulty", ""),
                                 ("BTC.FEES", "Bitcoin fees per day", "transaction-fees-usd", "USD"), ("BTC.MINER", "Bitcoin miner revenue", "miners-revenue", "USD")):
        add(f"onchain:{sym}", sym, name, A.INDEX, unit, {"blockchaincom": ref}, sector="On-chain")
    add("onchain:TVL", "DEFITVL", "Total DeFi value locked", A.INDEX, "USD", {"defillama": "tvl"}, sector="On-chain")
    add("onchain:STABLES", "STABLES", "USD stablecoin supply", A.INDEX, "USD", {"defillama": "stablecoins"}, sector="On-chain")
    return out


def build_providers(settings: Settings, credentials: Credentials, transport=None) -> ProviderSet:
    providers = ProviderSet()
    for cls in PROVIDERS:
        providers.add(cls(settings, credentials, transport))
    return providers
