# trends-now

Google Trends "Trending now" (US) as an embeddable page for start.me.

- Page: https://cardboardclub.github.io/trends-now/
- Data refreshes every 15 minutes via GitHub Actions (`fetch.py` → `site/data.json`).
- Preset filters with URL parameters: `?hours=24&cat=Technology&sort=vol&active=1&rows=25`
  - `hours`: 4, 24, 48, 168 · `sort`: rel, vol, new, title

## Add to start.me
Add an **Embed** widget and paste the page URL (with any preset parameters).

## Search interest widget
- Page: https://cardboardclub.github.io/trends-now/interest.html
- Categories (Borrowing, Betting), their terms and color groups live in `terms.json`; data refreshes daily (`interest.py` → `site/interest.json`).
- Edit the page in `interest.src.html`, then run `python3 build.py` to embed the font into `site/interest.html`.
- Link options: `?cat=borrowing|betting`, `?window=1d|3d|7d|30d`, `?view=rising`

## Editing tracked terms
The **+** button in the search interest widget opens the term editor (add/remove terms and groups, toggle related searches).
Edits go through the Supabase edge function `trends-config` (source in `supabase/functions/trends-config`), which commits
`terms.json` here; that push starts the `interest` workflow, and the site redeploys when it finishes (about 10 minutes).

## Markets widget
- Page: https://cardboardclub.github.io/trends-now/markets.html
- Crypto is live in the browser (CoinGecko); stocks, indexes and commodities come from Yahoo Finance every 15 minutes (`markets.py`).
- Coins and tickers live in `tickers.json`. Hover pauses a row; drag, scroll or use the arrows to move it.

## Weather widget
- Page: https://cardboardclub.github.io/trends-now/weather.html
- `weather.py` builds `site/weather.json`: a 7-day Open-Meteo forecast on a 2° grid (refreshed every 3 hours), detected storm systems, and active National Weather Service warnings (every 15 minutes).

## News widgets
- AI & Space: https://cardboardclub.github.io/trends-now/news.html (`?topic=ai` or `?topic=space`) — `news.py` pulls publisher RSS feeds with images every 15 minutes.
- Peripherall: https://cardboardclub.github.io/trends-now/feed.html?key=… — same filters as the Peripherall News Feed, served by Peripherall's key-gated `/api/widget/feed`.
