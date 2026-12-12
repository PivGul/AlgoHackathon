"""Разведка ahdata.ru: сессия + список месяцев и файлов tradestats.5min.

Ключ никогда не печатается и не логируется.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from fw.sources.ahdata import AhDataClient

c = AhDataClient(allow_send_key=True)
c.authenticate()  # ключ из MOEX_ALGOPACK_KEY (.env), на экран не выводится
print("аутентификация:", "OK" if c.authenticated else "нет куки")

for ds in ("stocks.5min",):
    months = c.dataset_months(ds)
    print(f"{ds}: доступно {len(months)} месяцев: {months[:3]} ... {months[-3:] if len(months) > 3 else ''}")
    files = c.list_files(ds)
    print(f"{ds}: файлов {len(files)}")
    for f in files[:3]:
        # секретов в именах нет, но лишние поля не печатаем
        print("  пример:", {k: f.get(k) for k in ("filename", "dataset", "year_month")})
