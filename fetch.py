"""Pull Google Trends "Trending now" for one country and write data.json.

Primary source: the internal endpoint behind trends.google.com/trending (full list,
volume, growth, start/end, categories, breakdown). Fallback: the public RSS feed
(top 10 only). If both fail, the last published data.json is reused and marked stale.
"""
import json
import re
import sys
import time
import http.cookiejar
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

GEO = "US"
HOURS = 168  # past 7 days; the page filters 4h / 24h / 48h client-side
NUM_NEWS = 1
PAGES_URL = "https://cardboardclub.github.io/trends-now/data.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

CATEGORIES = {
    1: "Autos and Vehicles", 2: "Beauty and Fashion", 3: "Business and Finance",
    4: "Entertainment", 5: "Food and Drink", 6: "Games", 7: "Health",
    8: "Hobbies and Leisure", 9: "Jobs and Education", 10: "Law and Government",
    11: "Other", 13: "Pets and Animals", 14: "Politics", 15: "Science",
    16: "Shopping", 17: "Sports", 18: "Technology", 19: "Travel and Transportation",
    20: "Climate",
}


JAR = http.cookiejar.CookieJar()
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(JAR))


def http(url, data=None, headers=None, tries=3):
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with OPENER.open(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as exc:  # retry with backoff
            last = exc
            time.sleep(2 * (i + 1))
    raise last


def ts(v):
    """Google timestamps arrive as [seconds, nanos] or a bare number."""
    if isinstance(v, list) and v and isinstance(v[0], (int, float)):
        return int(v[0])
    if isinstance(v, (int, float)):
        return int(v)
    return None


def walk(node):
    yield node
    if isinstance(node, list):
        for child in node:
            yield from walk(child)


def parse_article(node):
    """Find title / url / source / picture inside one news entry, whatever its order."""
    if not isinstance(node, list):
        return None
    strings = [s for s in node if isinstance(s, str)]
    urls = [s for s in strings if s.startswith("http")]
    texts = [s for s in strings if not s.startswith("http")]
    if not urls or not texts:
        return None
    pic = next((u for u in urls if "gstatic" in u or "googleusercontent" in u
                or u.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png", ".webp"))), None)
    link = next((u for u in urls if u != pic), None)
    return {"title": texts[0], "url": link, "source": texts[1] if len(texts) > 1 else None,
            "img": pic}


def first_article(news):
    if not isinstance(news, list):
        return None
    for node in walk(news):
        art = parse_article(node)
        if art and art.get("url"):
            return art
    return None


XSRF = BUILD = None


def fetch_live():
    errors = []
    # Pick up Google's session cookies the way a browser visiting the page would.
    page = http(f"https://trends.google.com/trending?geo={GEO}&hl=en-US&hours={HOURS}")
    print("cookies:", sorted(c.name for c in JAR), "page bytes:", len(page))
    global XSRF, BUILD
    m = re.search(r'"SNlM0e":"([^"]+)"', page)
    XSRF = m.group(1) if m else None
    m = re.search(r'"cfb2h":"([^"]+)"', page)
    BUILD = m.group(1) if m else None
    print("xsrf:", bool(XSRF), "build:", BUILD)
    keys = re.findall(r"AF_initDataCallback\(\{key: '([^']+)'", page)
    print("init blocks:", keys, "| 'seahawks' in page:", "seahawks" in page.lower())
    for m in re.finditer(r"AF_initDataCallback\(\{key: '([^']+)'.*?data:(.*?), sideChannel:", page, re.S):
        raw = m.group(2)
        try:
            d = json.loads(raw)
            shape = [type(x).__name__ + (f"[{len(x)}]" if isinstance(x, list) else "") for x in d] if isinstance(d, list) else type(d).__name__
        except ValueError as exc:
            shape = f"unparsed ({exc})"
        print("BLOCK", m.group(1), "chars", len(raw), "shape", shape)
        print("BLOCK-HEAD", m.group(1), raw[:2500])
    for lang, news in (("en-US", 0), ("en", 0), ("en-US", NUM_NEWS), ("en", NUM_NEWS)):
        try:
            trends = fetch_live_once(lang, news)
            print(f"live ok with lang={lang} num_news={news}")
            return trends
        except Exception as exc:
            errors.append(f"{lang}/{news}: {exc}")
    raise RuntimeError(" | ".join(errors))


def fetch_live_once(lang, num_news):
    inner = json.dumps([None, None, GEO, num_news, lang, HOURS, 1])
    freq = json.dumps([[["i0OFE", inner, None, "generic"]]])
    form = {"f.req": freq}
    if XSRF:
        form["at"] = XSRF
    body = urllib.parse.urlencode(form).encode()
    url = ("https://trends.google.com/_/TrendsUi/data/batchexecute"
           "?rpcids=i0OFE&source-path=%2Ftrending&hl=" + lang
           + ("&bl=" + BUILD if BUILD else "") + "&rt=c")
    text = http(url, data=body, headers={
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "Origin": "https://trends.google.com",
        "X-Same-Domain": "1",
        "Referer": "https://trends.google.com/trending?geo=" + GEO,
    })
    text = text.split("\n", 1)[1] if text.startswith(")]}'") else text
    payload = None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("["):
            continue
        try:
            arr = json.loads(line)
        except ValueError:
            continue
        for node in walk(arr):
            if (isinstance(node, list) and len(node) > 2 and node[0] == "wrb.fr"
                    and node[1] == "i0OFE"):
                if not isinstance(node[2], str):
                    raise RuntimeError(f"server rejected request: {json.dumps(node)[:200]}")
                payload = json.loads(node[2])
                break
        if payload is not None:
            break
    if payload is None:
        raise RuntimeError("no i0OFE payload; head: " + text[:300])

    items = payload[1] if len(payload) > 1 and isinstance(payload[1], list) else payload
    print("raw sample:", json.dumps(items[:2])[:3000])
    trends = []
    for rank, it in enumerate(items):
        if not isinstance(it, list) or not it or not isinstance(it[0], str):
            continue
        get = lambda i: it[i] if len(it) > i else None  # noqa: E731
        cats = [c for c in (get(10) or []) if isinstance(c, int)]
        art = first_article(get(1))
        trends.append({
            "t": it[0],
            "rank": rank,
            "v": get(6) if isinstance(get(6), (int, float)) else None,
            "g": get(8) if isinstance(get(8), (int, float)) else None,
            "s": ts(get(3)),
            "e": ts(get(4)),
            "cats": [CATEGORIES.get(c, "Other") for c in cats],
            "kw": [k for k in (get(9) or []) if isinstance(k, str) and k != it[0]],
            "img": art.get("img") if art else None,
            "news": {k: art[k] for k in ("title", "url", "source")} if art else None,
        })
    if not trends:
        raise RuntimeError("payload parsed but held no trends")
    return trends


def fetch_rss():
    ns = {"ht": "https://trends.google.com/trending/rss"}
    root = ET.fromstring(http("https://trends.google.com/trending/rss?geo=" + GEO))
    out = []
    for rank, item in enumerate(root.iter("item")):
        def txt(tag, el=item):
            node = el.find(tag, ns)
            return node.text.strip() if node is not None and node.text else None
        traffic = (txt("ht:approx_traffic") or "").replace("+", "").replace(",", "")
        mult = 1000 if traffic.endswith("K") else 1_000_000 if traffic.endswith("M") else 1
        try:
            vol = int(float(traffic.rstrip("KM")) * mult)
        except ValueError:
            vol = None
        pub = txt("pubDate")
        news_el = item.find("ht:news_item", ns)
        news = None
        if news_el is not None:
            news = {"title": txt("ht:news_item_title", news_el),
                    "url": txt("ht:news_item_url", news_el),
                    "source": txt("ht:news_item_source", news_el)}
        out.append({
            "t": txt("title"), "rank": rank, "v": vol, "g": None,
            "s": int(parsedate_to_datetime(pub).timestamp()) if pub else None,
            "e": None, "cats": [], "kw": [], "img": txt("ht:picture"), "news": news,
        })
    return out


def merge_rss_pictures(trends, rss):
    pics = {r["t"].lower(): r for r in rss if r.get("t")}
    for t in trends:
        r = pics.get(t["t"].lower())
        if r:
            t["img"] = t["img"] or r.get("img")
            t["news"] = t["news"] or r.get("news")


def main(out_path):
    data = {"geo": GEO, "updated": int(time.time()), "source": None, "trends": []}
    try:
        data["trends"] = fetch_live()
        data["source"] = "live"
        try:
            merge_rss_pictures(data["trends"], fetch_rss())
        except Exception as exc:
            print("rss merge skipped:", exc)
    except Exception as exc:
        print("live fetch failed:", exc)
        try:
            data["trends"] = fetch_rss()
            data["source"] = "rss"
        except Exception as exc2:
            print("rss fetch failed:", exc2)
            prev = json.loads(http(PAGES_URL))
            prev["stale"] = True
            data = prev
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"wrote {len(data['trends'])} trends from {data.get('source')}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site/data.json")
