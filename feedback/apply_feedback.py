#!/usr/bin/env python3
"""Turn new GitHub feedback issues into durable editorial preferences."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFERENCES = ROOT / "preferences.md"
APPLIED = ROOT / "feedback" / "applied.json"
REPO = "MohammadAminKoohi/daily-growth-feed"
MARKER = "## Reader feedback"


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True)


def main() -> int:
    applied = json.loads(APPLIED.read_text(encoding="utf-8")) if APPLIED.exists() else []
    result = run(
        "gh", "issue", "list", "-R", REPO, "--label", "feedback", "--state", "open",
        "--author", "@me", "--json", "number,title,body,createdAt,url", "--limit", "50",
    )
    issues = json.loads(result.stdout or "[]")
    new = [issue for issue in issues if issue["number"] not in applied]
    if not new:
        print("no new feedback")
        return 0

    text = PREFERENCES.read_text(encoding="utf-8")
    if MARKER not in text:
        text += f"\n{MARKER}\n"
    for issue in sorted(new, key=lambda item: item["number"]):
        body = " ".join((issue.get("body") or "").split())
        body = body[:2000]
        if not body:
            continue
        text = text.rstrip() + f"\n- {issue['createdAt'][:10]} (#{issue['number']}): {body}\n"
        applied.append(issue["number"])
        run("gh", "issue", "comment", str(issue["number"]), "-R", REPO, "--body",
            "Applied to the editorial preferences. It will shape the next editions.")
        run("gh", "issue", "close", str(issue["number"]), "-R", REPO)
    PREFERENCES.write_text(text, encoding="utf-8")
    APPLIED.write_text(json.dumps(sorted(applied), indent=2) + "\n", encoding="utf-8")

    run("git", "-C", str(ROOT), "add", "preferences.md", "feedback/applied.json")
    if subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--quiet"]).returncode:
        run("git", "-C", str(ROOT), "commit", "-m", "Apply reader feedback")
        run("git", "-C", str(ROOT), "push", "origin", "HEAD:main")
    print(f"applied {len(new)} feedback issue(s)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print(f"error: {error.stderr or error}", file=sys.stderr)
        raise SystemExit(1)
