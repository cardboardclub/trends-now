"""Pull US Google search interest for each category in terms.json into site/interest.json.

Google scales every request 0-100 on its own and takes at most 5 terms per request,
so requests are chained through a shared bridge term and rescaled onto one scale.
Within a category, the highest point of any term is 100.
"""
import json
import sys
import time
import urllib.parse

from fetch import http

TZ = 480  # minutes behind UTC: Pacific
RANGES = {"7d": "now 7-d", "3m": "today 3-m"}  # hourly for Today / 3 days, daily for 7 / 30 days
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


def scaled_range(terms, geo, timeframe):
    """Chain 5-term requests: each new batch carries one already-measured "bridge" term.

    Terms run largest to smallest, so the bridge is always the smallest nonzero term
    measured so far. Small terms get compared against something close to their size
    instead of being rounded to 0 next to a giant.
    """
    out, raw, queue = {}, {}, list(terms)
    first = queue[:5]
    queue = queue[5:]
    dates, series, _ = timeline(first, geo, timeframe)
    out.update({t: list(map(float, series[t])) for t in first})
    raw.update({t: sum(series[t]) / max(1, len(series[t])) for t in first})
    while queue:
        # smallest term that was measured precisely enough (raw average of 3+ on Google's 0-100)
        solid = [t for t in out if raw[t] >= 3]
        bridge = min(solid or out, key=lambda t: sum(out[t]) if solid else -sum(out[t]))
        batch, queue = queue[:4], queue[4:]
        time.sleep(4)
        _, series, _ = timeline([bridge] + batch, geo, timeframe)
        n = min(len(dates), len(series[bridge]))
        here = sum(series[bridge][:n])
        if not here:
            # a newly added term dwarfs the bridge: re-measure against the biggest term instead
            bridge = max(out, key=lambda t: sum(out[t]))
            time.sleep(4)
            _, series, _ = timeline([bridge] + batch, geo, timeframe)
            here = sum(series[bridge][:n])
            print(f"  re-bridged {batch} through {bridge!r}")
        factor = sum(out[bridge][:n]) / here if here else 1.0
        if not here:
            print(f"  bridge {bridge!r} read 0; {batch} left unscaled")
        for t in batch:
            out[t] = [v * factor for v in series[t][:len(dates)]]
            raw[t] = sum(series[t]) / max(1, len(series[t]))
    peak = max((max(v) for v in out.values() if v), default=0) or 1
    return {"dates": dates, "series": {t: [round(v * 100 / peak, 2) for v in out[t]] for t in terms}}


def related(terms, geo):
    out = {}
    for term in terms:
        try:
            widgets = explore([term], geo, RANGES["3m"])
            rq = next((w for w in widgets if w["id"].startswith("RELATED_QUERIES")), None)
            if not rq:
                continue
            lists = widget_data("relatedsearches", rq)["rankedList"]
            pick = lambda lst: [{"q": k["query"], "v": k["value"], "f": k.get("formattedValue")}  # noqa: E731
                                for k in lst.get("rankedKeyword", [])[:15]]
            out[term] = {"top": pick(lists[0]) if lists else [],
                         "rising": pick(lists[1]) if len(lists) > 1 else []}
        except Exception as exc:
            print(f"  related {term!r} failed: {exc}")
        time.sleep(4)
    return out


def category(cat, geo, prev):
    grouped = [t for g in cat["groups"].values() for t in g]
    terms = [t for t in cat.get("order", []) if t in grouped] + [t for t in grouped if t not in cat.get("order", [])]
    # largest first, using the last run's 12-month averages when we have them
    last = (prev or {}).get("ranges", {}).get("3m", {}).get("series", {})
    if last:
        terms.sort(key=lambda t: -(sum(last[t]) / len(last[t]) if last.get(t) else 0))
    data = {"key": cat["key"], "label": cat["label"], "groups": cat["groups"],
            "terms": terms, "updated": int(time.time()), "ranges": {}, "related": {}}
    for key, tf in RANGES.items():
        try:
            data["ranges"][key] = scaled_range(terms, geo, tf)
            print(f"{cat['key']} {key}: {len(data['ranges'][key]['dates'])} points")
        except Exception as exc:
            print(f"{cat['key']} {key} failed: {exc}")
            if prev and key in prev.get("ranges", {}):
                data["ranges"][key] = prev["ranges"][key]
                data["updated"] = prev.get("updated", data["updated"])
        time.sleep(4)
    data["related"] = related(cat.get("related_for", []), geo) or (prev or {}).get("related", {})
    print(f"{cat['key']} related:", {k: len(v["rising"]) for k, v in data["related"].items()})
    return data


def main(out_path):
    cfg = json.load(open("terms.json"))
    try:
        prev = {c["key"]: c for c in json.load(open(out_path)).get("categories", [])}
    except Exception:
        prev = {}
    http("https://trends.google.com/trends/explore?geo=" + cfg["geo"])  # session cookie
    cats = []
    for cat in cfg["categories"]:
        try:
            cats.append(category(cat, cfg["geo"], prev.get(cat["key"])))
        except Exception as exc:
            print(f"{cat['key']} failed entirely: {exc}")
            if cat["key"] in prev:
                cats.append(prev[cat["key"]])
    cats = [c for c in cats if c.get("ranges")]
    if not cats:
        sys.exit("nothing fetched; keeping previous file")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"geo": cfg["geo"], "updated": int(time.time()), "categories": cats}, f, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site/interest.json")
