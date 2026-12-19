# Daily Growth Feed

A daily, colourful brief for engineers and technical leaders. Five stories, one long read, and one tiny experiment — published as a static site and delivered to Telegram.

- `publish_and_send.py <feed.json>` builds the site, pushes it to GitHub Pages, and sends the Telegram edition.
- `feeds/` keeps every issue's JSON so the archive stays reproducible.
- `public/` is the generated site that GitHub Pages deploys.

The source feed is written by the Growth Scout agent in OpenBot.
