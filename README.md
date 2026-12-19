# Daily Growth Feed

A daily, colourful newspaper for engineers and technical leaders. Each issue has five sections (security, architecture, AI, SRE, money), a long read, a number that matters, and two tracked lessons from `learning/curriculum.json`.

- `publish_and_send.py <feed.json>` builds the site, pushes it to GitHub Pages, and sends the Telegram edition.
- `choose_lessons.py` prints the next business and technology lessons for today.
- `weekly_review.py` builds the Friday retrieval-practice review and sends it to Telegram.
- `preferences.md` is the editorial memory; `feedback/apply_feedback.py` turns GitHub feedback issues into durable preferences.
- `feeds/` keeps every issue's JSON so the archive stays reproducible.
- `learning/progress.json` tracks completed lessons across days.
- `public/` is the generated site that GitHub Pages deploys.

The source feed is written by the Growth Scout agent in OpenBot.
