#!/usr/bin/env python3
"""Print the next two lessons for today: one business track and one technology track."""
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CURRICULUM = json.loads((ROOT / "learning" / "curriculum.json").read_text(encoding="utf-8"))["tracks"]
PROGRESS_FILE = ROOT / "learning" / "progress.json"
BUSINESS = ["finance", "mba", "economics"]
TECH = ["ai", "design", "architecture", "security", "sre"]


def completed() -> dict[str, list[str]]:
    if not PROGRESS_FILE.exists():
        return {}
    data = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    return data.get("completed", {})


def pick_track(tracks: list[str], done: dict[str, list[str]], day: dt.date) -> str:
    counts = {track: len(done.get(track, [])) for track in tracks}
    lowest = min(counts.values())
    candidates = [track for track, count in counts.items() if count == lowest]
    return candidates[day.toordinal() % len(candidates)]


def next_lesson(track: str, done: dict[str, list[str]]) -> dict:
    finished = set(done.get(track, []))
    for lesson in CURRICULUM[track]["lessons"]:
        if lesson["id"] not in finished:
            return lesson
    raise SystemExit(f"{track} curriculum is finished; add lessons to curriculum.json")


def main() -> None:
    day = dt.date.today()
    done = completed()
    lessons = []
    for group in (BUSINESS, TECH):
        track = pick_track(group, done, day)
        lesson = next_lesson(track, done)
        meta = CURRICULUM[track]
        lessons.append({
            "track": track,
            "track_name": meta["name"],
            "emoji": meta["emoji"],
            "lesson_id": lesson["id"],
            "title": lesson["title"],
            "objective": lesson["objective"],
            "exercise": lesson["exercise"],
            "completed": len(done.get(track, [])),
            "total": len(meta["lessons"]),
        })
    print(json.dumps({"date": day.isoformat(), "lessons": lessons}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
