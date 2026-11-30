"""AI and space headlines with images from publisher RSS feeds -> site/news.json.

Images come from the feed (media:content, media:thumbnail, enclosure, first <img>); items
without one get the article's og:image, looked up once and remembered across runs.
"""
import html
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime

from fetch import http

PUBLISHED = "https://cardboardclub.github.io/trends-now/news.json"
FEEDS = {
    "ai": [
        ("Ars Technica", "https://arstechnica.com/ai/feed/"),
        ("The Verge", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
        ("MIT Technology Review", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
        ("TechCrunch", "https://techcrunch.com/category/artificial-intelligence/feed/"),
        ("Wired", "https://www.wired.com/feed/tag/ai/latest/rss"),
    ],
    "space": [
        ("Space.com", "https://www.space.com/feeds/all"),
        ("NASA", "https://www.nasa.gov/news-release/feed/"),
        ("SpaceNews", "https://spacenews.com/feed/"),
        ("Ars Technica", "https://arstechnica.com/space/feed/"),
        ("Universe Today", "https://www.universetoday.com/feed/"),
    ],
}
KEEP = 40
SHOPPING = re.compile(r"\b(deals?|save \$|\$\d+ off|% off|black friday|cyber monday|prime day|best .{0,40} (we've|we have) (ever )?tested|buying guide|gift guide|coupon|gifts?|present for)\b", re.I)
NS = {"media": "http://search.yahoo.com/mrss/", "atom": "http://www.w3.org/2005/Atom",
      "content": "http://purl.org/rss/1.0/modules/content/"}


def text(s, n=None):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    if n and len(s) > n:
        s = s[:n].rsplit(" ", 1)[0] + "…"
    return s


def when(s):
    if not s:
        return 0
    try:
        return int(parsedate_to_datetime(s).timestamp())
    except Exception:
        try:
            return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
        except Exception:
            return 0


def first_img(*blobs):
    for b in blobs:
        m = re.search(r'<img[^>]+src="([^"]+)"', b or "")
        if m and not m.group(1).startswith("data:"):
            return html.unescape(m.group(1))
    return None


def parse(source, xml):
    root = ET.fromstring(xml)
    out = []
    entries = root.findall(".//item") or root.findall("atom:entry", NS)
    for e in entries:
        g = lambda tag: (e.findtext(tag, default="", namespaces=NS) or "")  # noqa: E731
        link = g("link").strip()
        if not link:
            le = e.find("atom:link[@rel='alternate']", NS)
            le = le if le is not None else e.find("atom:link", NS)
            link = le.get("href") if le is not None else ""
        desc = g("description") or g("atom:summary") or ""
        body = g("content:encoded") or g("atom:content") or ""
        img = None
        for m in e.findall("media:content", NS) + e.findall("media:group/media:content", NS):
            if m.get("medium") == "image" or (m.get("type") or "").startswith("image") or re.search(r"\.(jpe?g|png|webp)", m.get("url") or "", re.I):
                img = m.get("url")
                break
        if not img:
            t = e.find("media:thumbnail", NS)
            img = t.get("url") if t is not None else None
        if not img:
            enc = e.find("enclosure")
            if enc is not None and (enc.get("type") or "").startswith("image"):
                img = enc.get("url")
        img = img or first_img(body, desc)
        out.append({"t": text(g("title") or g("atom:title")), "u": link, "s": source,
                    "d": when(g("pubDate") or g("atom:published") or g("atom:updated")),
                    "x": text(desc or body, 220), "img": img})
    return [i for i in out if i["t"] and i["u"]]


def og_image(url):
    try:
        page = http(url, tries=1)[:200_000]
        m = re.search(r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)', page) or \
            re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image', page)
        return html.unescape(m.group(1)) if m else ""
    except Exception:
        return ""


def main(out_path):
    try:
        prev = json.loads(http(PUBLISHED + f"?_={int(time.time())}"))
    except Exception:
        prev = {}
    known = {i["u"]: i.get("img") for items in prev.get("topics", {}).values() for i in items if i.get("img")}
    topics = {}
    for topic, feeds in FEEDS.items():
        def grab(f):
            try:
                return parse(f[0], http(f[1]))
            except Exception as exc:
                print(f"  {f[0]} failed: {str(exc)[:80]}")
                return []
        with ThreadPoolExecutor(5) as ex:
            items = [i for batch in ex.map(grab, feeds) for i in batch]
        seen, uniq = set(), []
        for i in sorted(items, key=lambda i: -i["d"]):
            k = re.sub(r"\W+", "", i["t"].lower())[:60]
            if k in seen or SHOPPING.search(i["t"]):
                continue
            seen.add(k)
            i["img"] = i["img"] or known.get(i["u"])
            uniq.append(i)
        uniq = uniq[:KEEP]
        missing = [i for i in uniq if not i["img"]][:15]
        with ThreadPoolExecutor(6) as ex:
            for i, img in zip(missing, ex.map(lambda i: og_image(i["u"]), missing)):
                i["img"] = img or None
        topics[topic] = uniq
        print(f"news {topic}: {len(uniq)} items, {sum(1 for i in uniq if i['img'])} with images")
    if not any(topics.values()) and prev.get("topics"):
        topics = prev["topics"]
    json.dump({"updated": int(time.time()), "topics": topics}, open(out_path, "w"), separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site/news.json")
