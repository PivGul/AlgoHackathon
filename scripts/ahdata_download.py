import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from fw.sources.ahdata import AhDataClient, ahdata_dataset_name

c = AhDataClient(allow_send_key=True)
c.authenticate()
ds = ahdata_dataset_name("tradestats", "stocks", "5min")
months = c.dataset_months(ds)
print("месяцы/годы:", months)
files = c.list_files(ds)
print("все файлы:", [(f["filename"], f.get("year_month"), f.get("id")) for f in files])
