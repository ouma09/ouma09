"""Refresh the live sections of the profile README from the GitHub API.

Usage: python scripts/update_readme.py <github-username> [README path]
Set GITHUB_TOKEN to raise the API rate limit (the workflow does this).
Uses only the Python standard library.
"""

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

API = "https://api.github.com"
MAX_REPOS = 6
MAX_EVENTS = 8


def get(path):
    req = urllib.request.Request(API + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "profile-readme-updater",
    })
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def repos_section(user):
    repos = get(f"/users/{user}/repos?sort=pushed&per_page=30&type=owner")
    repos = [r for r in repos if not r["fork"] and r["name"].lower() != user.lower()]
    if not repos:
        return "_No public repositories yet._"
    lines = ["| Project | Description | Language | ⭐ |", "|---|---|---|---|"]
    for r in repos[:MAX_REPOS]:
        desc = (r["description"] or "-").replace("|", "\\|")
        lines.append(
            f"| [{r['name']}]({r['html_url']}) | {desc} | {r['language'] or '-'} | {r['stargazers_count']} |"
        )
    return "\n".join(lines)


def describe(event):
    repo = event["repo"]["name"]
    link = f"[{repo}](https://github.com/{repo})"
    p = event.get("payload", {})
    t = event["type"]
    if t == "PushEvent":
        n = p.get("size") or len(p.get("commits", [])) or 1
        return f"🔨 Pushed {n} commit{'s' if n != 1 else ''} to {link}"
    if t == "CreateEvent":
        if p.get("ref_type") == "repository":
            return f"✨ Created repository {link}"
        return f"🌿 Created {p.get('ref_type')} `{p.get('ref')}` in {link}"
    if t == "WatchEvent":
        return f"⭐ Starred {link}"
    if t == "ForkEvent":
        return f"🍴 Forked {link}"
    if t == "PullRequestEvent":
        pr = p.get("pull_request", {})
        num = pr.get("number") or p.get("number")
        url = pr.get("html_url") or f"https://github.com/{repo}/pull/{num}"
        action = "Merged" if pr.get("merged") or pr.get("merged_at") else p.get("action", "").capitalize()
        return f"🔀 {action} PR [#{num}]({url}) in {link}"
    if t == "IssuesEvent":
        issue = p.get("issue", {})
        issue.setdefault("html_url", f"https://github.com/{repo}/issues/{issue.get('number')}")
        return f"❗ {p.get('action', '').capitalize()} issue [#{issue.get('number')}]({issue.get('html_url')}) in {link}"
    if t == "IssueCommentEvent":
        issue = p.get("issue", {})
        issue.setdefault("html_url", f"https://github.com/{repo}/issues/{issue.get('number')}")
        return f"💬 Commented on [#{issue.get('number')}]({issue.get('html_url')}) in {link}"
    if t == "ReleaseEvent":
        return f"🚀 Released `{p.get('release', {}).get('tag_name')}` in {link}"
    return None


def activity_section(user):
    events = get(f"/users/{user}/events/public?per_page=50")
    lines = []
    for e in events:
        text = describe(e)
        if text:
            day = e["created_at"][:10]
            lines.append(f"{len(lines) + 1}. {text} <sub>{day}</sub>")
        if len(lines) >= MAX_EVENTS:
            break
    return "\n".join(lines) or "_No recent public activity._"


def hf_section(hf_user):
    items = []
    for kind, path, prefix in (("📊 Dataset", "datasets", "datasets/"), ("🧠 Model", "models", "")):
        req = urllib.request.Request(
            f"https://huggingface.co/api/{path}?author={hf_user}&full=true&limit=100",
            headers={"User-Agent": "profile-readme-updater"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            for r in json.load(resp):
                items.append((r.get("downloads", 0), r.get("likes", 0), kind, r["id"], prefix))
    if not items:
        return "_No public models or datasets yet._"
    items.sort(reverse=True)
    total = sum(i[0] for i in items)
    lines = [
        f"**{len(items)} public datasets and models · {total:,} downloads (last 30 days)**",
        "",
        "| Name | Type | ⬇️ Downloads | ❤️ |",
        "|---|---|---|---|",
    ]
    for dl, likes, kind, rid, prefix in items[:8]:
        name = rid.split("/", 1)[1]
        lines.append(f"| [{name}](https://huggingface.co/{prefix}{rid}) | {kind} | {dl:,} | {likes} |")
    return "\n".join(lines)


def replace(text, name, content):
    pattern = re.compile(rf"(<!-- {name}:START -->)(.*?)(<!-- {name}:END -->)", re.S)
    if not pattern.search(text):
        raise SystemExit(f"Marker <!-- {name}:START --> not found in README")
    return pattern.sub(lambda m: f"{m.group(1)}\n{content}\n{m.group(3)}", text)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    user = sys.argv[1]
    path = sys.argv[2] if len(sys.argv) > 2 else "README.md"
    with open(path, encoding="utf-8") as f:
        text = f.read()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    hf_user = os.environ.get("HF_USERNAME")
    # Each section is optional: delete its markers from the README to drop it.
    sections = {
        "REPOS": lambda: repos_section(user),
        "ACTIVITY": lambda: activity_section(user),
        "HF": lambda: hf_section(hf_user) if hf_user else None,
        "UPDATED": lambda: f"Auto-updated by GitHub Actions · last refresh {now}",
    }
    for name, build in sections.items():
        if f"<!-- {name}:START -->" in text:
            content = build()
            if content is not None:
                text = replace(text, name, content)

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"README updated for {user} at {now}")


if __name__ == "__main__":
    main()
