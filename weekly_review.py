#!/usr/bin/env python3
"""Build and send the weekly retrieval-practice review."""
from __future__ import annotations

import datetime as dt
import html
import json
import subprocess
import sys
from pathlib import Path

import publish_and_send as pub

ROOT = pub.ROOT
REVIEWS = pub.PUBLIC / "reviews"
STATE = pub.LEARNING / "reviews.json"
INTERVALS = [3, 7, 14, 30, 60]
MAX_QUESTIONS = 4


def load_state() -> dict:
    if not STATE.exists():
        return {"lessons": {}, "weeks": []}
    data = json.loads(STATE.read_text(encoding="utf-8"))
    data.setdefault("lessons", {})
    data.setdefault("weeks", [])
    return data


def all_feeds() -> list[dict]:
    feeds = []
    for path in sorted(pub.FEEDS.glob("*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if "learning" in data and "sections" in data:
            feeds.append(data)
    feeds.sort(key=lambda item: item["date"], reverse=True)
    return feeds


def learned_lessons(feeds: list[dict]) -> list[dict]:
    seen, lessons = set(), []
    for feed in feeds:
        for lesson in feed.get("learning", []):
            if lesson["lesson_id"] in seen:
                continue
            seen.add(lesson["lesson_id"])
            lessons.append({**lesson, "learned": feed["date"]})
    return lessons


def streak(days: list[str]) -> int:
    dates = sorted({dt.date.fromisoformat(day) for day in days}, reverse=True)
    if not dates:
        return 0
    today = dt.date.today()
    if dates[0] < today - dt.timedelta(days=1):
        return 0
    run, cursor = 1, dates[0]
    for date in dates[1:]:
        if date == cursor - dt.timedelta(days=1):
            run += 1
            cursor = date
        else:
            break
    return run


def pick_review(lessons: list[dict], state: dict) -> list[dict]:
    today = dt.date.today()
    due = []
    for lesson in lessons:
        record = state["lessons"].get(lesson["lesson_id"], {})
        stage = int(record.get("reviews", 0))
        last = dt.date.fromisoformat(record.get("last_reviewed") or lesson["learned"])
        due_on = last + dt.timedelta(days=INTERVALS[min(stage, len(INTERVALS) - 1)])
        if due_on <= today:
            due.append((due_on, lesson))
    due.sort(key=lambda item: (item[0], item[1]["learned"]))
    chosen, tracks = [], set()
    for _, lesson in due:
        if lesson["track"] in tracks:
            continue
        chosen.append(lesson)
        tracks.add(lesson["track"])
        if len(chosen) == MAX_QUESTIONS:
            return chosen
    for _, lesson in due:
        if lesson not in chosen:
            chosen.append(lesson)
        if len(chosen) == MAX_QUESTIONS:
            return chosen
    if chosen:
        return chosen
    return sorted(lessons, key=lambda item: state["lessons"].get(item["lesson_id"], {}).get("last_reviewed", item["learned"]))[:3]


def coverage(feeds: list[dict]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for feed in feeds:
        for section in feed.get("sections", []):
            label = f"{section.get('emoji', '')} {section.get('title', '')}".strip()
            counts[label] = counts.get(label, 0) + len(section.get("stories", []))
    return sorted(counts.items(), key=lambda item: item[1], reverse=True)


def next_tracks(progress: dict) -> list[dict]:
    def pick(keys):
        rows = []
        for key in keys:
            meta = pub.CURRICULUM[key]
            done = len(progress["completed"].get(key, []))
            total = len(meta["lessons"])
            rows.append({"key": key, "name": meta["name"], "emoji": meta["emoji"], "done": done, "total": total})
        return min(rows, key=lambda row: (row["done"] / row["total"], row["done"]))

    return [pick(["finance", "mba", "economics"]), pick(["ai", "design", "architecture", "security", "sre"])]


def render_page(week: str, today: str, lessons: list[dict], stats: dict, focus: list[dict], cov: list[tuple[str, int]]) -> str:
    quiz = "".join(
        f"""
      <article class="lesson quiz-card" style="--accent:{pub.ACCENTS[i % len(pub.ACCENTS)]}">
        <div class="lesson-top"><span class="lesson-track">{pub.esc(lesson['emoji'])} {pub.esc(lesson['track_name'])}</span><span class="lesson-count">learned {pub.esc(lesson['learned'])}</span></div>
        <h3>{pub.esc(lesson['title'])}</h3>
        <p class="lesson-question">{pub.esc(lesson['question'])}</p>
        <details><summary>Reveal the answer</summary><p><b>Takeaway:</b> {pub.esc(lesson['takeaway'])}</p><p>{pub.esc(lesson['explainer'])}</p></details>
      </article>"""
        for i, lesson in enumerate(lessons)
    )
    focus_html = "".join(
        f"<li><b>{pub.esc(row['emoji'])} {pub.esc(row['name'])}</b> — {row['done']}/{row['total']} learned</li>"
        for row in focus
    )
    cov_html = "".join(f"<li><span>{pub.esc(label)}</span><b>{count}</b></li>" for label, count in cov[:6])
    body = f"""
    <section class="hero">
      <div>
        <div class="kicker">Weekly review · {pub.esc(week)} · {pub.esc(pub.pretty_date(today))}</div>
        <h1>What stuck, what faded, and what to revisit.</h1>
      </div>
      <aside class="hero-side">
        <p>Retrieval practice beats rereading. Answer each question before you reveal the takeaway.</p>
        <div class="hero-stats"><span class="pill">{len(lessons)} questions</span><span class="pill">{stats['streak']} day streak</span><span class="pill">{stats['learned']}/{stats['total']} lessons</span></div>
      </aside>
    </section>

    <section class="stats-grid">
      <div class="stat"><div class="big">{stats['issues']}</div><div class="label">Issues read</div></div>
      <div class="stat"><div class="big">{stats['learned']}</div><div class="label">Lessons learned</div></div>
      <div class="stat"><div class="big">{stats['tracks']}</div><div class="label">Tracks touched</div></div>
      <div class="stat"><div class="big">{stats['streak']}</div><div class="label">Day streak</div></div>
    </section>

    <div class="section-label">🔁 Retrieval practice</div>
    <section class="learning-grid">{quiz}</section>

    <section class="review-next">
      <div>
        <div class="section-label">🎯 Next week's focus</div>
        <ul>{focus_html}</ul>
      </div>
      <div>
        <div class="section-label">📚 Coverage so far</div>
        <ul class="coverage-list">{cov_html}</ul>
      </div>
    </section>
    """
    return pub.page_shell(f"Weekly review · {week} · Daily Growth Feed", "A weekly retrieval-practice review of the Daily Growth Feed.", today, body, "../")


def render_archive(state: dict) -> str:
    rows = "".join(
        f'<li><a href="{pub.esc(item["week"])}.html"><span class="date">{pub.esc(item["week"])}</span>'
        f'<span class="title">{pub.esc(item["date"])}<small>{len(item["lesson_ids"])} questions</small></span></a></li>'
        for item in reversed(state["weeks"])
    )
    body = f"""
    <section class="hero">
      <div><div class="kicker">The review archive</div><h1>Retrieval practice,<br>week by week.</h1></div>
      <aside class="hero-side"><p>Older reviews stay here so you can revisit the questions that faded.</p></aside>
    </section>
    <section class="archive" style="border-top:0;padding-top:8px"><ul class="archive-list">{rows}</ul></section>"""
    return pub.page_shell("Reviews · Daily Growth Feed", "Weekly learning reviews.", dt.date.today().isoformat(), body, "../")


def git_commit(message: str) -> None:
    def run(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True)

    run("add", "-A")
    if subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--quiet"]).returncode:
        run("commit", "-m", message)
    run("push", "origin", "HEAD:main")


def send_review(week: str, lessons: list[dict], stats: dict, focus: list[dict], review_url: str) -> None:
    lines = []
    for i, lesson in enumerate(lessons, 1):
        lines.append(
            f"<b>{i}. {pub.esc(lesson['emoji'])} {pub.esc(lesson['track_name'])} · {pub.esc(lesson['title'])}</b>\n"
            f"<i>{pub.esc(lesson['question'])}</i>\n"
            f"<tg-spoiler>{pub.esc(lesson['takeaway'])}</tg-spoiler>"
        )
    focus_text = "\n".join(
        f"• <b>{pub.esc(row['emoji'])} {pub.esc(row['name'])}</b> — {row['done']}/{row['total']} learned"
        for row in focus
    )
    text = (
        f"🧠 <b>WEEKLY LEARNING REVIEW</b>\n"
        f"<i>{pub.esc(week)} · {pub.esc(pub.pretty_date(dt.date.today().isoformat()))}</i>\n\n"
        f"<b>{stats['learned']}</b> lessons learned · <b>{stats['tracks']}</b> tracks · "
        f"<b>{stats['issues']}</b> issues · <b>{stats['streak']}</b> day streak\n\n"
        f"🔁 <b>Retrieval practice</b>\n\n" + "\n\n".join(lines) +
        f"\n\n🎯 <b>Next week's focus</b>\n{focus_text}\n\n"
        f'<a href="{pub.esc(review_url)}">Open the full review →</a>'
    )
    keyboard = json.dumps({
        "inline_keyboard": [
            [{"text": "📖 Open the review", "url": review_url}],
            [{"text": "💬 Tell the editor", "url": pub.FEEDBACK_URL}],
        ]
    }, ensure_ascii=False)
    try:
        pub.tg_call("sendMessage", {
            "chat_id": json.loads(pub.TG_CONFIG.read_text(encoding="utf-8"))["allowedChatIds"][0],
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
            "reply_markup": keyboard,
        })
    except RuntimeError:
        pub.tg_call("sendMessage", {
            "chat_id": json.loads(pub.TG_CONFIG.read_text(encoding="utf-8"))["allowedChatIds"][0],
            "text": pub.plain(text),
            "disable_web_page_preview": "true",
            "reply_markup": keyboard,
        })


def main() -> int:
    today = dt.date.today()
    week = f"{today.isocalendar().year}-W{today.isocalendar().week:02d}"
    feeds = all_feeds()
    lessons = learned_lessons(feeds)
    if not lessons:
        print("no learned lessons yet", file=sys.stderr)
        return 1
    progress = pub.load_progress()
    state = load_state()
    chosen = pick_review(lessons, state)
    total_lessons = sum(len(track["lessons"]) for track in pub.CURRICULUM.values())
    stats = {
        "issues": len(feeds),
        "learned": sum(len(progress["completed"].get(track, [])) for track in pub.CURRICULUM),
        "total": total_lessons,
        "tracks": sum(1 for track in pub.CURRICULUM if progress["completed"].get(track)),
        "streak": streak(progress.get("days", []) + [feed["date"] for feed in feeds]),
    }
    focus = next_tracks(progress)
    cov = coverage(feeds)
    REVIEWS.mkdir(parents=True, exist_ok=True)
    (pub.PUBLIC / "assets").mkdir(exist_ok=True)
    (pub.PUBLIC / "assets" / "style.css").write_text((ROOT / "style.css").read_text(encoding="utf-8"), encoding="utf-8")
    page = REVIEWS / f"{week}.html"
    page.write_text(render_page(week, today.isoformat(), chosen, stats, focus, cov), encoding="utf-8")
    (REVIEWS / "index.html").write_text(render_archive(state), encoding="utf-8")
    review_url = f"{pub.BASE_URL}/reviews/{week}.html"
    print(f"built {review_url}")
    if "--build-only" in sys.argv:
        return 0
    git_commit(f"Weekly review {week}")
    if not pub.wait_for_page(review_url):
        print("warning: review page is not live yet; sending anyway", file=sys.stderr)
    send_review(week, chosen, stats, focus, review_url)
    for lesson in chosen:
        record = state["lessons"].setdefault(lesson["lesson_id"], {"reviews": 0, "last_reviewed": lesson["learned"]})
        record["reviews"] = int(record.get("reviews", 0)) + 1
        record["last_reviewed"] = today.isoformat()
    state["weeks"].append({
        "week": week,
        "date": today.isoformat(),
        "url": review_url,
        "lesson_ids": [lesson["lesson_id"] for lesson in chosen],
    })
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (REVIEWS / "index.html").write_text(render_archive(state), encoding="utf-8")
    git_commit(f"Record weekly review {week}")
    print(f"sent weekly review for {week}")
    pub.LOGS.mkdir(exist_ok=True)
    with (pub.LOGS / "reviews.log").open("a", encoding="utf-8") as log:
        log.write(f"{dt.datetime.now().isoformat()} {week} {review_url} sent\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise
