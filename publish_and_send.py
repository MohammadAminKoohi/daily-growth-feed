#!/usr/bin/env python3
"""Build the Daily Growth Feed site, publish it, and send the Telegram edition."""
from __future__ import annotations

import copy
import datetime as dt
import html
import json
import mimetypes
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
LEARNING = ROOT / "learning"
LOGS = ROOT / "logs"
BASE_URL = "https://mohammadaminkoohi.github.io/daily-growth-feed"
FEEDBACK_URL = "https://github.com/MohammadAminKoohi/daily-growth-feed/issues/new?template=feedback.yml"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
TG_CONFIG = Path.home() / ".hamctl" / "telegram-bridge" / "config.json"
ACCENTS = ["#ff5c35", "#7c5cff", "#0f9b8e", "#e4578f", "#c98a04"]
DISPLAY_DATE = "%A, %d %B %Y"
CURRICULUM = json.loads((LEARNING / "curriculum.json").read_text(encoding="utf-8"))["tracks"]

COVER_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;600;700;800&display=swap');
*{box-sizing:border-box}
html,body{margin:0;width:1080px;height:1350px;overflow:hidden}
body{font-family:'Inter',-apple-system,sans-serif;background:#0c0a10;color:#fff7ea}
.cover{position:relative;width:1080px;height:1350px;padding:60px 72px 50px;display:flex;flex-direction:column;overflow:hidden}
.glow{position:absolute;border-radius:999px;filter:blur(10px);opacity:.9;pointer-events:none}
.g1{width:620px;height:620px;right:-170px;top:-240px;background:radial-gradient(circle at 30% 30%,#ff5c35,#ff5c3500 68%)}
.g2{width:620px;height:620px;left:-240px;top:330px;background:radial-gradient(circle at 50% 50%,#7c5cff,#7c5cff00 68%)}
.g3{width:520px;height:520px;right:-130px;bottom:-150px;background:radial-gradient(circle at 50% 50%,#64e0e6,#64e0e600 68%)}
.top{position:relative;display:flex;justify-content:space-between;align-items:center;z-index:2}
.brand{display:flex;align-items:center;gap:12px;font-family:'Fraunces',Georgia,serif;font-size:25px;font-weight:700;letter-spacing:.06em}
.brand span{background:#d9f26a;color:#12100d;border-radius:7px;padding:5px 10px;font-family:'Inter',sans-serif;font-size:15px;letter-spacing:.16em}
.date{font-size:15px;font-weight:700;letter-spacing:.18em;color:#c9bfb1}
.hero{position:relative;z-index:2;margin-top:78px}
.eyebrow{font-size:14px;font-weight:800;letter-spacing:.22em;color:#d9f26a;margin-bottom:20px}
h1{font-family:'Fraunces',Georgia,serif;font-size:var(--title,76px);line-height:1.02;letter-spacing:-.035em;margin:0;color:#fff7ea;max-width:20ch;text-wrap:balance}
.hero-rule{width:116px;height:7px;background:#ff5c35;border-radius:99px;margin:30px 0 28px}
.inside{position:relative;z-index:2;display:grid;grid-template-columns:1fr;gap:13px;margin-top:4px}
.inside-label{font-size:13px;font-weight:800;letter-spacing:.24em;color:#bdb1a2;margin-bottom:2px}
.item{display:flex;gap:18px;align-items:baseline}
.item .dot{width:12px;height:12px;border-radius:99px;flex:0 0 auto;background:var(--dot,#ff5c35);transform:translateY(-2px)}
.item .text{font-size:27px;font-weight:600;line-height:1.25;color:#f4eadc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.number-teaser{position:relative;z-index:2;display:flex;align-items:baseline;gap:18px;margin-top:30px;padding:17px 22px;border:1px solid rgba(255,255,255,.15);border-radius:18px;background:rgba(255,255,255,.06)}
.number-teaser .n{font-family:'Fraunces',Georgia,serif;font-size:52px;line-height:1;color:#d9f26a;letter-spacing:-.05em}
.number-teaser .l{font-size:15px;color:#d8cbbb;line-height:1.35;max-width:34ch}
.long{position:relative;z-index:2;margin-top:auto;background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.15);border-radius:26px;padding:26px 30px;display:flex;gap:22px;align-items:flex-start}
.long-icon{font-size:34px;line-height:1}
.long-label{font-size:13px;font-weight:800;letter-spacing:.2em;color:#d9f26a;margin-bottom:7px}
.long-title{font-family:'Fraunces',Georgia,serif;font-size:32px;line-height:1.16;letter-spacing:-.02em;color:#fff7ea;max-width:27ch}
.bottom{position:relative;z-index:2;display:flex;justify-content:space-between;align-items:center;margin-top:24px;font-size:12px;font-weight:700;letter-spacing:.17em;color:#a99e90}
.bottom b{color:#d9f26a}
"""


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def clean(value, limit=4000) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def first_sentence(text: str) -> str:
    match = re.match(r"(.+?[.!?])(\s|$)", text)
    return match.group(1) if match else text


def safe_url(value) -> str:
    text = str(value or "").strip()
    return text if re.match(r"^https?://", text) else "#"


def load_progress() -> dict:
    if not (LEARNING / "progress.json").exists():
        return {"version": 1, "completed": {}, "days": []}
    data = json.loads((LEARNING / "progress.json").read_text(encoding="utf-8"))
    data.setdefault("completed", {})
    data.setdefault("days", [])
    return data


def project_progress(feed: dict, progress: dict) -> dict:
    projected = copy.deepcopy(progress)
    for lesson in feed.get("learning", []):
        done = projected["completed"].setdefault(lesson["track"], [])
        if lesson["lesson_id"] not in done:
            done.append(lesson["lesson_id"])
    return projected


def record_progress(feed: dict) -> None:
    progress = load_progress()
    for lesson in feed["learning"]:
        done = progress["completed"].setdefault(lesson["track"], [])
        if lesson["lesson_id"] not in done:
            done.append(lesson["lesson_id"])
    if feed["date"] not in progress["days"]:
        progress["days"].append(feed["date"])
    (LEARNING / "progress.json").write_text(
        json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def validate_lessons(feed: dict) -> None:
    progress = load_progress()
    tracks = set()
    for lesson in feed["learning"]:
        track = lesson["track"]
        if track in tracks:
            raise SystemExit("the two lessons need different tracks")
        tracks.add(track)
        finished = set(progress["completed"].get(track, []))
        if lesson["lesson_id"] in finished:
            raise SystemExit(f"{lesson['lesson_id']} was already learned; choose the next lesson")
        if not any(item["id"] == lesson["lesson_id"] for item in CURRICULUM[track]["lessons"]):
            raise SystemExit(f"{lesson['lesson_id']} is not in the {track} curriculum")


def load_feed(path: Path) -> dict:
    text = path.read_text(encoding="utf-8").strip()
    if text.startswith("```"):
        text = "\n".join(text.splitlines()[1:]).rsplit("```", 1)[0].strip()
    data = json.loads(text)
    if not isinstance(data, dict):
        raise SystemExit("feed JSON must be an object")
    date = data.get("date") or dt.date.today().isoformat()
    dt.date.fromisoformat(date)
    intro = clean(data.get("intro"), 280)
    sections = data.get("sections") or []
    if not 4 <= len(sections) <= 6:
        raise SystemExit(f"feed needs 4-6 sections, got {len(sections)}")
    cleaned_sections = []
    for section in sections:
        stories = section.get("stories") or []
        if not 1 <= len(stories) <= 3:
            raise SystemExit(f"section {section.get('id')} needs 1-3 stories")
        clean_stories = []
        for story in stories:
            item = {
                "headline": clean(story.get("headline"), 120),
                "blurb": clean(story.get("blurb"), 500),
                "source": clean(story.get("source"), 60),
                "url": safe_url(story.get("url")),
            }
            if not item["headline"] or not item["blurb"] or item["url"] == "#":
                raise SystemExit(f"story is incomplete: {story}")
            clean_stories.append(item)
        cleaned_sections.append({
            "id": clean(section.get("id"), 40) or f"section-{len(cleaned_sections)}",
            "title": clean(section.get("title"), 60),
            "emoji": clean(section.get("emoji"), 8),
            "blurb": clean(section.get("blurb"), 220),
            "stories": clean_stories,
        })
    total_stories = sum(len(section["stories"]) for section in cleaned_sections)
    if total_stories < 6:
        raise SystemExit("feed needs at least 6 stories across its sections")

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

    learning = data.get("learning") or []
    if len(learning) != 2:
        raise SystemExit(f"feed needs exactly 2 learning lessons, got {len(learning)}")
    clean_learning = []
    for lesson in learning:
        track = clean(lesson.get("track"), 40)
        if track not in CURRICULUM:
            raise SystemExit(f"unknown learning track: {track}")
        spec = next((item for item in CURRICULUM[track]["lessons"] if item["id"] == lesson.get("lesson_id")), None)
        if spec is None:
            raise SystemExit(f"unknown lesson id: {lesson.get('lesson_id')}")
        clean_learning.append({
            "track": track,
            "track_name": CURRICULUM[track]["name"],
            "emoji": CURRICULUM[track]["emoji"],
            "lesson_id": spec["id"],
            "title": clean(lesson.get("title") or spec["title"], 120),
            "explainer": clean(lesson.get("explainer"), 900),
            "takeaway": clean(lesson.get("takeaway"), 220),
            "exercise": clean(lesson.get("exercise"), 320),
            "question": clean(lesson.get("question"), 220),
        })
        if not clean_learning[-1]["explainer"] or not clean_learning[-1]["takeaway"]:
            raise SystemExit(f"lesson {spec['id']} needs explainer and takeaway")

    numbers = data.get("numbers") or {}
    numbers = {
        "value": clean(numbers.get("value"), 20),
        "label": clean(numbers.get("label"), 100),
        "context": clean(numbers.get("context"), 500),
        "source": clean(numbers.get("source"), 60),
        "url": safe_url(numbers.get("url")),
    }
    if not numbers["value"] or not numbers["label"] or numbers["url"] == "#":
        raise SystemExit(f"numbers is incomplete: {numbers}")

    try_this = clean(data.get("try_this"), 320)
    if not intro or not try_this:
        raise SystemExit("feed needs intro and try_this")
    return {
        "date": date,
        "intro": intro,
        "sections": cleaned_sections,
        "long_read": long_read,
        "learning": clean_learning,
        "numbers": numbers,
        "try_this": try_this,
    }


def normalize_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url.lower())
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def check_duplicates(feed: dict) -> None:
    seen = {}
    cutoff = dt.date.fromisoformat(feed["date"]) - dt.timedelta(days=30)
    for path in FEEDS.glob("*.json"):
        try:
            other = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if other.get("date") == feed["date"] or "sections" not in other:
            continue
        try:
            if dt.date.fromisoformat(other["date"]) < cutoff:
                continue
        except (KeyError, ValueError):
            continue
        for section in other.get("sections", []):
            for story in section.get("stories", []):
                seen[normalize_url(story.get("url", ""))] = (other["date"], story.get("headline", ""))
        long_read = other.get("long_read") or {}
        if long_read.get("url"):
            seen[normalize_url(long_read["url"])] = (other["date"], long_read.get("title", ""))
    local = {}
    for section in feed["sections"]:
        for story in section["stories"]:
            url = normalize_url(story["url"])
            if url in local:
                raise SystemExit(f"story URL appears twice in this issue: {story['headline']}")
            local[url] = story["headline"]
    url = normalize_url(feed["long_read"]["url"])
    if url in local:
        raise SystemExit("the long read URL is also used by a story")
    local[url] = feed["long_read"]["title"]
    for url, title in local.items():
        if url in seen:
            date, previous = seen[url]
            raise SystemExit(f"already covered on {date}: {title} ({previous}); replace it")


def pretty_date(date: str) -> str:
    return dt.date.fromisoformat(date).strftime(DISPLAY_DATE)


def short_date(date: str) -> str:
    return dt.date.fromisoformat(date).strftime("%a · %d %b %Y").upper()


def story_card(story: dict, index: int, accent: str, featured: bool = False) -> str:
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
        <a href="{root}reviews/">Reviews</a>
        <a href="{root}index.html">Latest</a>
      </nav>
    </header>
    {body}
    <footer>
      <span>Curated by Growth Scout · one thoughtful brief a day.</span>
      <span><a href="{root}issues/">Archive</a> · <a href="{FEEDBACK_URL}" target="_blank" rel="noopener">Send feedback</a></span>
    </footer>
  </div>
</body>
</html>
"""


def render_section(section: dict, accent: str) -> str:
    cards = "".join(story_card(story, i, accent) for i, story in enumerate(section["stories"]))
    count = len(section["stories"])
    return f"""
    <section class="topic" id="section-{esc(section['id'])}">
      <div class="topic-head">
        <div class="topic-title">
          <span class="topic-emoji">{esc(section['emoji'])}</span>
          <h2>{esc(section['title'])}</h2>
          <span class="topic-count">{count} {'story' if count == 1 else 'stories'}</span>
        </div>
        <p class="topic-blurb">{esc(section['blurb'])}</p>
      </div>
      <div class="stories">{cards}
      </div>
    </section>"""


def render_numbers(numbers: dict) -> str:
    return f"""
    <section class="numbers">
      <div class="numbers-value">{esc(numbers['value'])}</div>
      <div class="numbers-copy">
        <div class="numbers-label">📈 By the numbers</div>
        <h2>{esc(numbers['label'])}</h2>
        <p>{esc(numbers['context'])}</p>
        <a class="numbers-source" href="{esc(numbers['url'])}" target="_blank" rel="noopener">{esc(numbers['source'])} ↗</a>
      </div>
    </section>"""


def render_learning(feed: dict, progress: dict) -> str:
    cards = []
    for index, lesson in enumerate(feed["learning"]):
        meta = CURRICULUM[lesson["track"]]
        completed = len(progress["completed"].get(lesson["track"], []))
        total = len(meta["lessons"])
        percent = round(100 * completed / total) if total else 0
        cards.append(f"""
      <article class="lesson" style="--accent:{ACCENTS[index % len(ACCENTS)]}">
        <div class="lesson-top"><span class="lesson-track">{esc(lesson['emoji'])} {esc(lesson['track_name'])}</span><span class="lesson-count">{completed}/{total} learned</span></div>
        <h3>{esc(lesson['title'])}</h3>
        <p class="lesson-explainer">{esc(lesson['explainer'])}</p>
        <div class="takeaway"><b>Takeaway:</b> {esc(lesson['takeaway'])}</div>
        <div class="lesson-practice"><b>Try it:</b> {esc(lesson['exercise'])}</div>
        <div class="lesson-question">“{esc(lesson['question'])}”</div>
        <div class="progress"><span style="width:{percent}%"></span></div>
      </article>""")
    return f"""
    <section class="learning">
      <div class="section-label">🧠 Learn today</div>
      <p class="learning-intro">Two short lessons, tracked across days. One from business, one from technology.</p>
      <div class="learning-grid">{''.join(cards)}
      </div>
    </section>"""


def render_issue(feed: dict, archive: list[dict], root: str, edition: int, is_latest: bool, progress: dict) -> str:
    date = feed["date"]
    long_read = feed["long_read"]
    sections = "".join(render_section(section, ACCENTS[i % len(ACCENTS)]) for i, section in enumerate(feed["sections"]))
    section_nav = "".join(
        f'<a href="#section-{esc(section["id"])}">{esc(section["emoji"])} {esc(section["title"])}</a>'
        for section in feed["sections"]
    )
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
    total_stories = sum(len(section["stories"]) for section in feed["sections"])
    learned = sum(len(progress["completed"].get(track, [])) for track in CURRICULUM)
    total_lessons = sum(len(track["lessons"]) for track in CURRICULUM.values())
    body = f"""
    <section class="hero">
      <div>
        <div class="kicker">{esc(pretty_date(date))} · Issue {edition:03d}{' · Latest' if is_latest else ''}</div>
        <h1>{esc(feed['intro'])}</h1>
      </div>
      <aside class="hero-side">
        <p>A daily newspaper for engineers who want to grow: security, architecture, AI, SRE, money, and two lessons that compound.</p>
        <div class="hero-stats">
          <span class="pill">{total_stories} stories</span>
          <span class="pill">{len(feed['sections'])} sections</span>
          <span class="pill">2 lessons</span>
          <span class="pill">{learned}/{total_lessons} learned</span>
        </div>
      </aside>
    </section>
    <nav class="section-nav">{section_nav}</nav>
    {sections}
    {render_numbers(feed['numbers'])}
    {render_learning(feed, progress)}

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
        <p>Browse the daily growth feeds. Each issue is a multi-section newspaper, two lessons, one long read, and one small experiment.</p>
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
        f'<span class="text">{esc(section["emoji"])} {esc(section["stories"][0]["headline"])}</span></div>'
        for i, section in enumerate(feed["sections"])
    )
    size = 86 if len(feed["intro"]) < 82 else 72 if len(feed["intro"]) < 145 else 58
    long_read = feed["long_read"]
    total_stories = sum(len(section["stories"]) for section in feed["sections"])
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{COVER_CSS}</style></head>
<body><div class="cover">
  <div class="glow g1"></div><div class="glow g2"></div><div class="glow g3"></div>
  <div class="top"><div class="brand">DAILY <span>GROWTH</span></div><div class="date">{esc(short_date(feed['date']))}</div></div>
  <div class="hero"><div class="eyebrow">YOUR DAILY EDGE</div>
    <h1 style="--title:{size}px">{esc(feed['intro'])}</h1><div class="hero-rule"></div>
    <div class="inside"><div class="inside-label">INSIDE THIS ISSUE</div>{items}</div>
    <div class="number-teaser"><span class="n">{esc(feed['numbers']['value'])}</span><span class="l">📈 {esc(feed['numbers']['label'])}</span></div>
  </div>
  <div class="long"><div class="long-icon">📚</div><div><div class="long-label">LONG READ OF THE DAY</div>
    <div class="long-title">{esc(long_read['title'])}</div></div></div>
  <div class="bottom"><span><b>{total_stories}</b> STORIES</span><span><b>2</b> LESSONS</span><span><b>1</b> LONG READ</span></div>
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
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if "sections" in item and "learning" in item:
            all_feeds.append(item)
    all_feeds.sort(key=lambda item: item["date"], reverse=True)
    latest = all_feeds[0]
    progress = project_progress(feed, load_progress())

    cover = PUBLIC / "covers" / f"{feed['date']}.png"
    make_cover(feed, cover)

    for index, item in enumerate(all_feeds):
        edition = len(all_feeds) - index
        root = "../"
        body = render_issue(item, all_feeds, root, edition, item["date"] == latest["date"], progress)
        (PUBLIC / "issues" / f"{item['date']}.html").write_text(body, encoding="utf-8")
        old_cover = PUBLIC / "covers" / f"{item['date']}.png"
        if not old_cover.exists():
            make_cover(item, old_cover)

    latest_html = render_issue(latest, all_feeds, "", len(all_feeds), True, progress)
    (PUBLIC / "index.html").write_text(latest_html, encoding="utf-8")
    (PUBLIC / "issues" / "index.html").write_text(render_archive(all_feeds), encoding="utf-8")
    return f"{BASE_URL}/issues/{feed['date']}.html", cover


def git_publish(date: str) -> None:
    def run(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], check=True, text=True, capture_output=True)

    run("add", "-A")
    changed = subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--quiet"], text=True).returncode
    if changed:
        run("commit", "-m", f"Publish {date} feed")
    remote = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"], text=True, capture_output=True)
    if remote.returncode != 0:
        raise SystemExit("git origin is not configured")
    run("push", "origin", "HEAD:main")


def commit_progress() -> None:
    try:
        subprocess.run(["git", "-C", str(ROOT), "add", "learning/progress.json"], check=True, capture_output=True)
        changed = subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--quiet"]).returncode
        if changed:
            subprocess.run(
                ["git", "-C", str(ROOT), "commit", "-m", "Advance learning progress"],
                check=True, capture_output=True, text=True,
            )
            subprocess.run(["git", "-C", str(ROOT), "push", "origin", "HEAD:main"], check=True, capture_output=True)
    except subprocess.CalledProcessError as error:
        print(f"warning: could not commit progress: {error}", file=sys.stderr)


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
        req = urllib.request.Request(
            endpoint, data=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST",
        )
    else:
        req = urllib.request.Request(
            endpoint, data=urllib.parse.urlencode(fields).encode(), method="POST"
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
    total_stories = sum(len(section["stories"]) for section in feed["sections"])
    keyboard = json.dumps({
        "inline_keyboard": [
            [{"text": "📖 Open today's paper", "url": issue_url}],
            [
                {"text": "⚡ Long read", "url": long_read["url"]},
                {"text": "🏆 Top story", "url": feed["sections"][0]["stories"][0]["url"]},
            ],
            [{"text": "💬 Tell the editor", "url": FEEDBACK_URL}],
        ]
    }, ensure_ascii=False)
    caption = (
        f"🌱 <b>DAILY GROWTH FEED</b>\n"
        f"<i>{esc(pretty_date(feed['date']))}</i>\n\n"
        f"<b>Today:</b> {esc(feed['intro'][:260])}\n\n"
        f"{total_stories} stories · {len(feed['sections'])} sections · 2 lessons · 1 long read"
    )
    tg_call(
        "sendPhoto",
        {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", "reply_markup": keyboard},
        "photo", cover,
    )

    front = []
    for section in feed["sections"]:
        story = section["stories"][0]
        front.append(
            f"<b>{esc(section['emoji'])} {esc(section['title'])}</b>\n"
            f'<a href="{esc(story["url"])}"><b>{esc(story["headline"])}</b></a>\n'
            f"{esc(first_sentence(story['blurb']))}"
        )
    lessons = "\n\n".join(
        f"<b>{i}. {esc(lesson['emoji'])} {esc(lesson['track_name'])} · {esc(lesson['title'])}</b>\n"
        f"{esc(lesson['takeaway'])}"
        for i, lesson in enumerate(feed["learning"], 1)
    )
    numbers = feed["numbers"]
    digest = (
        "<b>📰 THE FRONT PAGE</b>\n\n"
        + "\n\n".join(front)
        + f"\n\n<b>📈 BY THE NUMBERS</b>\n<b>{esc(numbers['value'])}</b> — {esc(numbers['label'])}\n"
        f"{esc(numbers['context'])}"
        + f"\n\n<b>🧠 LEARN TODAY</b>\n\n{lessons}"
        + f"\n\n<b>📚 LONG READ OF THE DAY</b>\n"
        f"<a href=\"{esc(long_read['url'])}\"><b>{esc(long_read['title'])}</b></a>\n"
        f"<i>{esc(long_read['source'])}"
        + (f" · ~{long_read['minutes']} min read" if long_read["minutes"] else "")
        + f"</i>\n<blockquote>{esc(long_read['hook'])}</blockquote>\n\n"
        f"<b>🎯 TRY THIS TODAY</b>\n{esc(feed['try_this'])}\n\n"
        f'<a href="{esc(issue_url)}">Open the full paper →</a>'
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
    validate_lessons(feed)
    check_duplicates(feed)
    issue_url, cover = render_site(feed)
    print(f"built {issue_url}")
    if "--build-only" in sys.argv:
        return 0
    git_publish(feed["date"])
    print("pushed to GitHub")
    if not wait_for_page(issue_url):
        print("warning: page is not live yet; sending anyway", file=sys.stderr)
    send_telegram(feed, issue_url, cover)
    record_progress(feed)
    commit_progress()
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
