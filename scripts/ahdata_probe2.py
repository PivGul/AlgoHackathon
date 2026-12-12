import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from fw.sources.ahdata import AhDataClient

c = AhDataClient(allow_send_key=True)
c.authenticate()
print("session:", c.authenticated)
for ds in ("tradestats.stocks.5min", "stocks.5min.tradestats", "tradestats/stocks.5min",
           "stocks.5min", "candles.stocks.1h", "hhi.stocks.1d", "futoi.futures.1d"):
    try:
        months = c.dataset_months(ds)
        print(f"{ds}: months={len(months)} {months[:2] if months else ''}")
    except Exception as e:
        print(f"{ds}: ERR {str(e)[:80]}")
