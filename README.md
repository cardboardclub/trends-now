# trends-now

Google Trends "Trending now" (US) as an embeddable page for start.me.

- Page: https://cardboardclub.github.io/trends-now/
- Data refreshes every 15 minutes via GitHub Actions (`fetch.py` → `site/data.json`).
- Preset filters with URL parameters: `?hours=24&cat=Technology&sort=vol&active=1&rows=25`
  - `hours`: 4, 24, 48, 168 · `sort`: rel, vol, new, title

## Add to start.me
Add an **Embed** widget and paste the page URL (with any preset parameters).
