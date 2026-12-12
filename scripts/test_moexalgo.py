import truststore; truststore.inject_into_ssl()
from moexalgo import Market

eq = Market("EQ")
try:
    df = eq.obstats(date="2025-01-10")
    print("obstats rows:", len(df))
    print(df.head(3).to_string()[:1200])
except Exception as e:
    print("obstats error:", type(e).__name__, str(e)[:400])
