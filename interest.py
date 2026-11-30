"""Pull US Google search interest for the terms in terms.json and write site/interest.json.

Google scales every request 0-100 on its own, and one request holds at most 5 terms,
so every batch carries the anchor term and is rescaled onto the first batch's anchor.
The final numbers are then normalized so the highest point across all terms is 100.
"""
import json
import sys
import time
import urllib.parse

from fetch import http

TZ = 480  # minutes behind UTC: Pacific
RANGES = {"3m": "today 3-m", "12m": "today 12-m", "5y": "today 5-y"}
BASE = "https://trends.google.com/trends/api"


def get_json(url, tries=5):
    """Trends API answers with a )]}' guard line; back off hard on 429s."""
    for i in range(tries):
        try:
            text = http(url, tries=1)
            return json.loads(text[text.index("{"):])
        except Exception as exc:
            wait = 15 * (i + 1)
            print(f"  retry {i + 1} in {wait}s: {str(exc)[:120]}")
            time.sleep(wait)
    raise RuntimeError("gave up on " + url[:120])


def explore(terms, geo, timeframe):
    req = {"comparisonItem": [{"keyword": t, "geo": geo, "time": timeframe} for t in terms],
           "category": 0, "property": ""}
    url = f"{BASE}/explore?hl=en-US&tz={TZ}&req=" + urllib.parse.quote(json.dumps(req))
    return get_json(url)["widgets"]


def widget_data(kind, widget):
    url = (f"{BASE}/widgetdata/{kind}?hl=en-US&tz={TZ}&req="
           + urllib.parse.quote(json.dumps(widget["request"])) + "&token=" + widget["token"])
    time.sleep(2)
    return get_json(url)["default"]


def timeline(terms, geo, timeframe):
    widgets = explore(terms, geo, timeframe)
    ts = next(w for w in widgets if w["id"] == "TIMESERIES")
    rows = [r for r in widget_data("multiline", ts)["timelineData"] if not r.get("isPartial")]
    dates = [int(r["time"]) for r in rows]
    series = {t: [r["value"][i] for r in rows] for i, t in enumerate(terms)}
    return dates, series, widgets


def batches(terms, anchor):
    rest = [t for t in terms if t != anchor]
    return [[anchor] + rest[i:i + 4] for i in range(0, len(rest), 4)] or [[anchor]]


def scaled_range(cfg, timeframe):
    anchor, geo = cfg["anchor"], cfg["geo"]
    dates, out, ref = None, {}, None
    for b in batches(cfg["terms"], anchor):
        d, series, _ = timeline(b, geo, timeframe)
        if ref is None:
            dates, ref = d, series[anchor]
            factor = 1.0
        else:
            n = min(len(ref), len(series[anchor]))
            here = sum(series[anchor][:n])
            factor = (sum(ref[:n]) / here) if here else 1.0
        for t in b:
            if t not in out:
                out[t] = [v * factor for v in series[t][:len(dates)]]
        time.sleep(4)
    peak = max((max(v) for v in out.values() if v), default=0) or 1
    return {"dates": dates,
            "series": {t: [round(v * 100 / peak, 2) for v in out[t]] for t in cfg["terms"] if t in out}}


def related(cfg):
    out = {}
    for term in cfg.get("related_for", []):
        widgets = explore([term], cfg["geo"], RANGES["3m"])
        rq = next((w for w in widgets if w["id"].startswith("RELATED_QUERIES")), None)
        if not rq:
            continue
        lists = widget_data("relatedsearches", rq)["rankedList"]
        pick = lambda lst: [{"q": k["query"], "v": k["value"], "f": k.get("formattedValue")}  # noqa: E731
                            for k in lst.get("rankedKeyword", [])[:15]]
        out[term] = {"top": pick(lists[0]) if lists else [],
                     "rising": pick(lists[1]) if len(lists) > 1 else []}
        time.sleep(4)
    return out


def main(out_path):
    cfg = json.load(open("terms.json"))
    try:
        prev = json.load(open(out_path))
    except Exception:
        prev = {}
    http("https://trends.google.com/trends/explore?geo=US")  # session cookie
    data = {"geo": cfg["geo"], "anchor": cfg["anchor"], "terms": cfg["terms"],
            "groups": cfg.get("groups", {}),
            "updated": int(time.time()), "ranges": {}, "related": {}}
    for key, tf in RANGES.items():
        try:
            data["ranges"][key] = scaled_range(cfg, tf)
            print(f"{key}: {len(data['ranges'][key]['dates'])} points")
        except Exception as exc:
            print(f"{key} failed: {exc}")
            if key in prev.get("ranges", {}):
                data["ranges"][key] = prev["ranges"][key]
    try:
        data["related"] = related(cfg)
        print("related:", {k: len(v["rising"]) for k, v in data["related"].items()})
    except Exception as exc:
        print("related failed:", exc)
        data["related"] = prev.get("related", {})
    if not data["ranges"]:
        sys.exit("no ranges fetched; keeping previous file")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site/interest.json")
