import truststore; truststore.inject_into_ssl()
from dotenv import load_dotenv
from moexalgo import session, Market
import os

load_dotenv(r"D:\Algopack\.env")
session.TOKEN = os.environ["APIKEY"]

eq = Market("EQ")
try:
    df = eq.obstats(date="2025-01-10")
    print("obstats rows:", len(df))
    print(df.head(2).to_string()[:1500])
except Exception as e:
    print("obstats error:", type(e).__name__, str(e)[:400])
