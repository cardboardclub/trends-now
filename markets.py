"""Stock, index and commodity quotes (Yahoo, ~15 min delayed) plus a crypto fallback -> site/markets.json.

The widget pulls crypto live from CoinGecko in the browser; the crypto here is only used
when that call fails.
"""
import json
import sys
import time
import urllib.parse

from fetch import http


def stocks(cfg):
    syms = [t["s"] for t in cfg["stocks"]]
    names = {t["s"]: t["n"] for t in cfg["stocks"]}
    out = []
    for i in range(0, len(syms), 20):
        q = urllib.parse.quote(",".join(syms[i:i + 20]), safe=",")
        d = json.loads(http(f"https://query1.finance.yahoo.com/v7/finance/spark?symbols={q}&range=1d&interval=15m"))
        for r in d["spark"]["result"]:
            resp = (r.get("response") or [{}])[0]
            m = resp.get("meta", {})
            closes = [c for c in (resp.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c is not None]
            price = m.get("regularMarketPrice")
            prev = m.get("chartPreviousClose") or m.get("previousClose")
            chg = m.get("regularMarketChangePercent")
            if chg is None and price and prev:
                chg = (price - prev) / prev * 100
            out.append({"s": r["symbol"], "n": names.get(r["symbol"], r["symbol"]), "p": price, "c": chg,
                        "prev": prev, "hi": m.get("regularMarketDayHigh"), "lo": m.get("regularMarketDayLow"),
                        "h52": m.get("fiftyTwoWeekHigh"), "l52": m.get("fiftyTwoWeekLow"),
                        "t": m.get("regularMarketTime"), "spark": [round(c, 4) for c in closes][-40:]})
    order = {s: i for i, s in enumerate(syms)}
    return sorted(out, key=lambda x: order.get(x["s"], 99))


def crypto(ids):
    d = json.loads(http("https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc"
                        "&ids=" + ",".join(ids) + "&sparkline=true&price_change_percentage=24h,7d"))
    out = []
    for c in d:
        sp = (c.get("sparkline_in_7d") or {}).get("price") or []
        out.append({"id": c["id"], "s": c["symbol"].upper(), "n": c["name"], "p": c["current_price"],
                    "c": c.get("price_change_percentage_24h"), "c7": c.get("price_change_percentage_7d_in_currency"),
                    "hi": c.get("high_24h"), "lo": c.get("low_24h"), "mc": c.get("market_cap"),
                    "spark": [round(x, 6) for x in sp[::6]]})
    order = {i: k for k, i in enumerate(ids)}
    return sorted(out, key=lambda x: order.get(x["id"], 99))


def main(out_path):
    cfg = json.load(open("tickers.json"))
    data = {"updated": int(time.time()), "stocks": [], "crypto": []}
    try:
        data["stocks"] = stocks(cfg)
    except Exception as exc:
        print("stocks failed:", exc)
    try:
        data["crypto"] = crypto(cfg["crypto"])
    except Exception as exc:
        print("crypto failed:", exc)
    print(f"markets: {len(data['stocks'])} stocks, {len(data['crypto'])} crypto")
    json.dump(data, open(out_path, "w"), separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site/markets.json")
