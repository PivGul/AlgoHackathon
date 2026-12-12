"""Скачивание годовых архивов ahdata: stocks.tradestats.5min за 2024 и 2025."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from fw.sources.ahdata import AhDataClient, ahdata_dataset_name, download_files_by_ids

OUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "ahdata"

c = AhDataClient(allow_send_key=True)
c.authenticate()
ds = ahdata_dataset_name("tradestats", "stocks", "5min")
files = c.list_files(ds)
target = {f["year_month"] for f in files} & {"2024", "2025"}
ids = [f["id"] for f in files if f["year_month"] in target]
print("скачиваем file_ids:", ids)
path = download_files_by_ids(ids, OUT / "ahdata_tradestats_5min_2024_2025.zip", c)
print("готово:", path, path.stat().st_size, "байт")
