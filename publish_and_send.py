#!/usr/bin/env python3
"""Build the Daily Growth Feed site, publish it, and send the Telegram edition."""
from __future__ import annotations

import datetime as dt
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
FEEDS = ROOT / "feeds"
LOGS = ROOT / "logs"
BASE_URL = "https://mohammadaminkoohi.github.io/daily-growth-feed"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
TG_CONFIG = Path.home() / ".hamctl" / "telegram-bridge" / "config.json"
ACCENTS = ["#ff5c35", "#7c5cff", "#0f9b8e", "#e4578f", "#c98a04"]
DISPLAY_DATE = "%A, %d %B %Y"

COVER_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;600;700;800&display=swap');
*{box-sizing:border-box}
html,body{margin:0;width:1080px;height:1350px;overflow:hidden}
body{font-family:'Inter',-apple-system,sans-serif;background:#0c0a10;color:#fff7ea}
.cover{position:relative;width:1080px;height:1350px;padding:62px 72px 54px;display:flex;flex-direction:column;overflow:hidden}
.glow{position:absolute;border-radius:999px;filter:blur(10px);opacity:.9;pointer-events:none}
.g1{width:620px;height:620px;right:-170px;top:-240px;background:radial-gradient(circle at 30% 30%,#ff5c35,#ff5c3500 68%)}
.g2{width:620px;height:620px;left:-240px;top:330px;background:radial-gradient(circle at 50% 50%,#7c5cff,#7c5cff00 68%)}
.g3{width:520px;height:520px;right:-130px;bottom:-150px;background:radial-gradient(circle at 50% 50%,#64e0e6,#64e0e600 68%)}
.top{position:relative;display:flex;justify-content:space-between;align-items:center;z-index:2}
.brand{display:flex;align-items:center;gap:12px;font-family:'Fraunces',Georgia,serif;font-size:25px;font-weight:700;letter-spacing:.06em}
.brand span{background:#d9f26a;color:#12100d;border-radius:7px;padding:5px 10px;font-family:'Inter',sans-serif;font-size:15px;letter-spacing:.16em}
.date{font-size:15px;font-weight:700;letter-spacing:.18em;color:#c9bfb1}
.hero{position:relative;z-index:2;margin-top:110px}
.eyebrow{font-size:14px;font-weight:800;letter-spacing:.22em;color:#d9f26a;margin-bottom:24px}
h1{font-family:'Fraunces',Georgia,serif;font-size:var(--title,82px);line-height:1.02;letter-spacing:-.035em;margin:0;color:#fff7ea;max-width:19ch;text-wrap:balance}
.hero-rule{width:116px;height:7px;background:#ff5c35;border-radius:99px;margin:38px 0 34px}
.inside{position:relative;z-index:2;display:grid;grid-template-columns:1fr;gap:14px;margin-top:6px}
.inside-label{font-size:13px;font-weight:800;letter-spacing:.24em;color:#bdb1a2;margin-bottom:2px}
.item{display:flex;gap:18px;align-items:baseline}
.item .dot{width:12px;height:12px;border-radius:99px;flex:0 0 auto;background:var(--dot,#ff5c35);transform:translateY(-2px)}
.item .text{font-size:29px;font-weight:600;line-height:1.25;color:#f4eadc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.long{position:relative;z-index:2;margin-top:auto;background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.15);border-radius:26px;padding:28px 30px;display:flex;gap:22px;align-items:flex-start}
.long-icon{font-size:34px;line-height:1}
.long-label{font-size:13px;font-weight:800;letter-spacing:.2em;color:#d9f26a;margin-bottom:7px}
.long-title{font-family:'Fraunces',Georgia,serif;font-size:34px;line-height:1.16;letter-spacing:-.02em;color:#fff7ea;max-width:27ch}
.bottom{position:relative;z-index:2;display:flex;justify-content:space-between;align-items:center;margin-top:26px;font-size:12px;font-weight:700;letter-spacing:.17em;color:#a99e90}
.bottom b{color:#d9f26a}
"""


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def clean(value, limit=4000) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def safe_url(value) -> str:
    text = str(value or "").strip()
    return text if re.match(r"^https?://", text) else "#"


def load_feed(path: Path) -> dict:
    text = path.read_text(encoding="utf-8").strip()
    if text.startswith("```"):
        text = "\n".join(text.splitlines()[1:]).rsplit("```", 1)[0].strip()
    data = json.loads(text)
    if not isinstance(data, dict):
        raise SystemExit("feed JSON must be an object")
    date = data.get("date") or dt.date.today().isoformat()
    dt.date.fromisoformat(date)
    intro = clean(data.get("intro"), 260)
    stories = data.get("stories") or []
    if len(stories) != 5:
        raise SystemExit(f"feed needs exactly 5 stories, got {len(stories)}")
    cleaned = []
    for story in stories:
        item = {
            "headline": clean(story.get("headline"), 120),
            "blurb": clean(story.get("blurb"), 420),
            "source": clean(story.get("source"), 60),
            "url": safe_url(story.get("url")),
        }
        if not item["headline"] or not item["blurb"] or item["url"] == "#":
            raise SystemExit(f"story is incomplete: {story}")
        cleaned.append(item)
    long_read = data.get("long_read") or {}
    long_read = {
        "title": clean(long_read.get("title"), 180),
        "source": clean(long_read.get("source"), 80),
        "minutes": int(long_read.get("minutes") or 0),
        "hook": clean(long_read.get("hook"), 600),
        "url": safe_url(long_read.get("url")),
    }
    if not long_read["title"] or not long_read["hook"] or long_read["url"] == "#":
        raise SystemExit(f"long_read is incomplete: {long_read}")
    try_this = clean(data.get("try_this"), 300)
    if not intro or not try_this:
        raise SystemExit("feed needs intro and try_this")
    return {"date": date, "intro": intro, "stories": cleaned, "long_read": long_read, "try_this": try_this}


def pretty_date(date: str) -> str:
    return dt.date.fromisoformat(date).strftime(DISPLAY_DATE)


def short_date(date: str) -> str:
    return dt.date.fromisoformat(date).strftime("%a · %d %b %Y").upper()


def story_card(story: dict, index: int, root: str, featured: bool = False) -> str:
    accent = ACCENTS[index % len(ACCENTS)]
    url = esc(story["url"])
    return f"""
      <article class="story{' featured' if featured else ''}" data-num="{index + 1:02d}" style="--accent:{accent}">
        <div>
          <div class="story-top">
            <span class="num">{index + 1:02d}</span>
            <span class="source">{esc(story['source'])}</span>
          </div>
          <h3><a href="{url}" target="_blank" rel="noopener">{esc(story['headline'])}</a></h3>
          <p>{esc(story['blurb'])}</p>
          <a class="read" href="{url}" target="_blank" rel="noopener">Read the story <span>↗</span></a>
        </div>
      </article>"""


def page_shell(title: str, description: str, date: str, body: str, root: str) -> str:
    cover = f"{BASE_URL}/covers/{date}.png"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="article">
  <meta property="og:image" content="{esc(cover)}">
  <meta name="twitter:card" content="summary_large_image">
  <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🌱</text></svg>">
  <link rel="stylesheet" href="{root}assets/style.css">
</head>
<body>
  <div class="wrap">
    <header class="masthead">
      <a class="brand" href="{root}index.html">DAILY <span>GROWTH</span></a>
      <nav>
        <a href="{root}issues/">Archive</a>
        <a href="{root}index.html">Latest</a>
      </nav>
    </header>
    {body}
    <footer>
      <span>Curated by Growth Scout · one thoughtful brief a day.</span>
      <span><a href="{root}issues/">Browse the archive</a></span>
    </footer>
  </div>
</body>
</html>
"""


def render_issue(feed: dict, archive: list[dict], root: str, is_latest: bool) -> str:
    date = feed["date"]
    long_read = feed["long_read"]
    cards = "".join(story_card(story, i, root, featured=(i == 0)) for i, story in enumerate(feed["stories"]))
    archive_html = ""
    if is_latest:
        rows = "".join(
            f'<li><a href="{root}issues/{item["date"]}.html"><span class="date">{esc(item["date"])}</span>'
            f'<span class="title">{esc(item["intro"])}<small>{esc(pretty_date(item["date"]))}</small></span></a></li>'
            for item in archive
        )
        archive_html = f"""
    <section class="archive">
      <h2>Previous briefs</h2>
      <ul class="archive-list">{rows}</ul>
    </section>"""
    body = f"""
    <section class="hero">
      <div>
        <div class="kicker">{esc(pretty_date(date))}{' · Latest issue' if is_latest else ''}</div>
        <h1>{esc(feed['intro'])}</h1>
      </div>
      <aside class="hero-side">
        <p>The short, high-signal brief for people who build things. Five stories, one long read, and one experiment worth trying.</p>
        <div class="hero-stats">
          <span class="pill">5 stories</span>
          <span class="pill">1 long read</span>
          <span class="pill">1 tiny experiment</span>
          <span class="pill">~4 min</span>
        </div>
      </aside>
    </section>

    <div class="section-label">Five things worth your attention</div>
    <section class="stories">{cards}
    </section>

    <section class="longread">
      <div class="label">📚 Long read of the day</div>
      <h2><a href="{esc(long_read['url'])}" target="_blank" rel="noopener">{esc(long_read['title'])}</a></h2>
      <div class="meta">{esc(long_read['source'])}{' · ~' + str(long_read['minutes']) + ' min read' if long_read['minutes'] else ''}</div>
      <blockquote>{esc(long_read['hook'])}</blockquote>
      <a class="button" href="{esc(long_read['url'])}" target="_blank" rel="noopener">Read the full piece →</a>
    </section>

    <section class="try">
      <div class="icon">🎯</div>
      <div>
        <h2>Try this today</h2>
        <p>{esc(feed['try_this'])}</p>
      </div>
    </section>
    {archive_html}"""
    return page_shell(
        f"{pretty_date(date)} · Daily Growth Feed",
        feed["intro"],
        date,
        body,
        root,
    )


def render_archive(feeds: list[dict]) -> str:
    rows = "".join(
        f'<li><a href="{item["date"]}.html"><span class="date">{esc(item["date"])}</span>'
        f'<span class="title">{esc(item["intro"])}<small>{esc(pretty_date(item["date"]))}</small></span></a></li>'
        for item in feeds
    )
    body = f"""
    <section class="hero">
      <div>
        <div class="kicker">The archive</div>
        <h1>Every brief,<br>kept for later.</h1>
      </div>
      <aside class="hero-side">
        <p>Browse the daily growth feeds. Each issue is a five-story skim, one long read, and one small experiment.</p>
        <div class="hero-stats"><span class="pill">{len(feeds)} issues</span><span class="pill">No noise</span></div>
      </aside>
    </section>
    <section class="archive" style="border-top:0;padding-top:8px">
      <ul class="archive-list">{rows}</ul>
    </section>"""
    return page_shell("Archive · Daily Growth Feed", "Every Daily Growth Feed issue.", feeds[0]["date"] if feeds else "2026-12-19", body, "../")


def render_cover(feed: dict) -> str:
    items = "".join(
        f'<div class="item"><span class="dot" style="--dot:{ACCENTS[i % len(ACCENTS)]}"></span>'
        f'<span class="text">{esc(story["headline"])}</span></div>'
        for i, story in enumerate(feed["stories"])
    )
    size = 88 if len(feed["intro"]) < 82 else 74 if len(feed["intro"]) < 135 else 60
    long_read = feed["long_read"]
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{COVER_CSS}</style></head>
<body><div class="cover">
  <div class="glow g1"></div><div class="glow g2"></div><div class="glow g3"></div>
  <div class="top"><div class="brand">DAILY <span>GROWTH</span></div><div class="date">{esc(short_date(feed['date']))}</div></div>
  <div class="hero"><div class="eyebrow">YOUR 4-MINUTE EDGE</div>
    <h1 style="--title:{size}px">{esc(feed['intro'])}</h1><div class="hero-rule"></div>
    <div class="inside"><div class="inside-label">INSIDE THIS ISSUE</div>{items}</div>
  </div>
  <div class="long"><div class="long-icon">📚</div><div><div class="long-label">LONG READ OF THE DAY</div>
    <div class="long-title">{esc(long_read['title'])}</div></div></div>
  <div class="bottom"><span><b>5</b> STORIES</span><span><b>1</b> LONG READ</span><span><b>1</b> TINY EXPERIMENT</span></div>
</div></body></html>"""


def make_cover(feed: dict, out: Path) -> None:
    if not CHROME.exists():
        raise SystemExit(f"Chrome not found at {CHROME}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="growth-cover-") as temp:
        page = Path(temp) / "cover.html"
        page.write_text(render_cover(feed), encoding="utf-8")
        profile = Path(temp) / "chrome"
        cmd = [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--force-device-scale-factor=1",
            "--window-size=1080,1350",
            "--virtual-time-budget=5000",
            f"--user-data-dir={profile}",
            f"--screenshot={out}",
            page.as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if not out.exists() or out.stat().st_size < 10_000:
        raise SystemExit("cover screenshot failed")


def render_site(feed: dict) -> tuple[str, Path]:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / "assets").mkdir(exist_ok=True)
    (PUBLIC / "issues").mkdir(exist_ok=True)
    (PUBLIC / "covers").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "style.css", PUBLIC / "assets" / "style.css")

    feed_file = FEEDS / f"{feed['date']}.json"
    feed_file.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    all_feeds = []
    for path in sorted(FEEDS.glob("*.json"), reverse=True):
        try:
            all_feeds.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    all_feeds.sort(key=lambda item: item["date"], reverse=True)
    latest = all_feeds[0]

    cover = PUBLIC / "covers" / f"{feed['date']}.png"
    make_cover(feed, cover)

    for item in all_feeds:
        root = "../"
        body = render_issue(item, all_feeds, root, is_latest=(item["date"] == latest["date"]))
        (PUBLIC / "issues" / f"{item['date']}.html").write_text(body, encoding="utf-8")
        if item["date"] != feed["date"]:
            old_cover = PUBLIC / "covers" / f"{item['date']}.png"
            if not old_cover.exists():
                make_cover(item, old_cover)

    latest_html = render_issue(latest, all_feeds, "", is_latest=True)
    (PUBLIC / "index.html").write_text(latest_html, encoding="utf-8")
    (PUBLIC / "issues" / "index.html").write_text(render_archive(all_feeds), encoding="utf-8")
    return f"{BASE_URL}/issues/{feed['date']}.html", cover


def git_publish(date: str) -> None:
    def run(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], check=True, text=True, capture_output=True)

    run("add", "-A")
    changed = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--cached", "--quiet"], text=True
    ).returncode
    if changed:
        run("commit", "-m", f"Publish {date} feed")
    remote = subprocess.run(
        ["git", "-C", str(ROOT), "remote", "get-url", "origin"], text=True, capture_output=True
    )
    if remote.returncode != 0:
        raise SystemExit("git origin is not configured")
    run("push", "origin", "HEAD:main")


def wait_for_page(url: str, timeout=120) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        req = urllib.request.Request(f"{url}?v={uuid.uuid4().hex}", method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                if response.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(8)
    return False


def tg_call(method: str, fields: dict, file_field: str | None = None, file_path: Path | None = None):
    cfg = json.loads(TG_CONFIG.read_text(encoding="utf-8"))
    token = cfg["botToken"]
    api = cfg.get("apiBase", "https://api.telegram.org").rstrip("/")
    endpoint = f"{api}/bot{token}/{method}"
    if file_field and file_path:
        boundary = "----growth" + uuid.uuid4().hex
        parts = []
        for key, value in fields.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode())
        mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{file_path.name}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n".encode()
            + file_path.read_bytes()
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
    else:
        req = urllib.request.Request(
            endpoint,
            data=urllib.parse.urlencode(fields).encode(),
            method="POST",
        )
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as error:
        answer = json.loads(error.read().decode("utf-8", "replace"))
    if not answer.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {answer}")
    return answer


def plain(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", value))


def send_telegram(feed: dict, issue_url: str, cover: Path) -> None:
    cfg = json.loads(TG_CONFIG.read_text(encoding="utf-8"))
    chat_id = cfg["allowedChatIds"][0]
    long_read = feed["long_read"]
    keyboard = json.dumps({
        "inline_keyboard": [
            [{"text": "📖 Open today's feed", "url": issue_url}],
            [
                {"text": "⚡ Long read", "url": long_read["url"]},
                {"text": "🏆 Top story", "url": feed["stories"][0]["url"]},
            ],
        ]
    }, ensure_ascii=False)
    caption = (
        f"🌱 <b>DAILY GROWTH FEED</b>\n"
        f"<i>{esc(pretty_date(feed['date']))}</i>\n\n"
        f"<b>Today:</b> {esc(feed['intro'][:300])}\n\n"
        f"5 stories · 1 long read · 1 tiny experiment"
    )
    tg_call(
        "sendPhoto",
        {
            "chat_id": chat_id,
            "caption": caption,
            "parse_mode": "HTML",
            "reply_markup": keyboard,
        },
        "photo",
        cover,
    )

    stories = []
    for index, story in enumerate(feed["stories"], 1):
        stories.append(
            f"<b>{index}. {esc(story['headline'])}</b>\n"
            f"{esc(story['blurb'])}\n"
            f'<a href="{esc(story["url"])}">{esc(story["source"])} ↗</a>'
        )
    digest = (
        "<b>⚡ Five things worth your attention</b>\n\n"
        + "\n\n".join(stories)
        + f"\n\n<b>📚 Long read of the day</b>\n"
        f"<b>{esc(long_read['title'])}</b>\n"
        f"<i>{esc(long_read['source'])}"
        + (f" · ~{long_read['minutes']} min read" if long_read["minutes"] else "")
        + f"</i>\n<blockquote>{esc(long_read['hook'])}</blockquote>\n"
        f'<a href="{esc(long_read["url"])}">Read the full piece →</a>\n\n'
        f"<b>🎯 Try this today</b>\n{esc(feed['try_this'])}\n\n"
        f'<a href="{esc(issue_url)}">Open the full page →</a>'
    )
    try:
        tg_call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": digest,
                "parse_mode": "HTML",
                "disable_notification": "true",
                "disable_web_page_preview": "true",
                "reply_markup": keyboard,
            },
        )
    except RuntimeError:
        tg_call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": plain(digest),
                "disable_notification": "true",
                "disable_web_page_preview": "true",
                "reply_markup": keyboard,
            },
        )


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: publish_and_send.py <feed.json> [--build-only]", file=sys.stderr)
        return 2
    feed = load_feed(Path(sys.argv[1]))
    issue_url, cover = render_site(feed)
    print(f"built {issue_url}")
    if "--build-only" in sys.argv:
        return 0
    git_publish(feed["date"])
    print("pushed to GitHub")
    if not wait_for_page(issue_url):
        print("warning: page is not live yet; sending anyway", file=sys.stderr)
    send_telegram(feed, issue_url, cover)
    print(f"sent Telegram edition for {feed['date']}")
    LOGS.mkdir(exist_ok=True)
    with (LOGS / "publish.log").open("a", encoding="utf-8") as log:
        log.write(f"{dt.datetime.now().isoformat()} {feed['date']} {issue_url} sent\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise
