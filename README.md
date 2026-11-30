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
- Link options: `?cat=borrowing|betting`, `?range=3m|12m|5y`, `?view=rising`
