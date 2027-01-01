"""Example extension: a new data provider. The Bank of England publishes Bank Rate under the Open Government Licence.

It shows the full contract: who owns the data, the licence, allowed hosts, pacing and provenance.
"""

import io

import pandas as pd
from aperture.core.schemas import AssetClass, DatasetInfo, Instrument
from aperture.providers.base import Provider, ProviderInfo

API_VERSION = 1
PAGE = "https://www.bankofengland.co.uk/boeapps/database/"


class BankOfEngland(Provider):
    info = ProviderInfo(id="boe", name="Bank of England", url=PAGE, licence="Open Government Licence v3.0", terms_url="https://www.bankofengland.co.uk/legal",
                        redistribution="attribution", attribution="Contains Bank of England data, licensed under OGL v3.0")
    hosts = ("www.bankofengland.co.uk",)  # no other host can be contacted by this provider
    per_second = 0.5
    datasets = [DatasetInfo(id="boe.rate", name="Bank Rate", provider="boe", description="Official UK policy rate, daily.", asset_classes=["rate"], coverage="1975-",
                            frequency="daily", latency="1 business day", units="%", licence="OGL v3.0", source_url=PAGE, used_by=["GP"])]

    async def bars(self, inst, start=None):
        since = pd.Timestamp(start or "2000-01-01")
        text = await self.http.text(PAGE + "_iadb-fromshowcolumns.asp", {
            "csv.x": "yes", "Datefrom": since.strftime("%d/%b/%Y"), "Dateto": "now", "SeriesCodes": inst.refs["boe"], "CSVF": "TN", "UsingCodes": "Y", "VPD": "Y", "VFD": "N"})
        df = pd.read_csv(io.StringIO(text))
        series = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").values, pd.to_datetime(df.iloc[:, 0], format="%d %b %Y"))
        return self.result(series, "Bank Rate", PAGE)


def register(api):
    api.provider(BankOfEngland)
    api.instruments([Instrument(id="rate:BOERATE", symbol="BOERATE", name="Bank of England Bank Rate", asset_class=AssetClass.RATE, unit="%", refs={"boe": "IUDBEDR"})])
