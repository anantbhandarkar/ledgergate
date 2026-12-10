"""DORA metrics per pull request: lead time for changes and change fail rate.

Lead time = first commit on the PR -> merge. Change fail rate = share of merged PRs
that a later revert or hotfix PR points at ("Reverts #n" or "Fixes-PR: #n").
PRs are split into agent-written and human-written:
agent-written = a commit has a "Co-Authored-By: Claude" trailer, or the PR has the label
'agent-written'. This is ONE small project, so the numbers describe this repo only.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
from datetime import datetime

AGENT_TRAILER = re.compile(r"^Co-Authored-By:\s*Claude\b", re.I | re.M)
POINTER = re.compile(r"(?:Reverts|Fixes-PR:)\s*#(\d+)", re.I)


def author_kind(pr: dict) -> str:
    if "agent-written" in pr.get("labels", []):
        return "agent"
    if any(AGENT_TRAILER.search(m or "") for m in pr.get("commit_messages", [])):
        return "agent"
    return "human"


def _hours(pr: dict) -> float:
    return (pr["merged_at"] - pr["first_commit_at"]).total_seconds() / 3600


def _p90(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.9 * len(ordered)) - 1)]


def report(prs: list[dict]) -> dict:
    failed_numbers = {int(n) for p in prs for n in POINTER.findall(p.get("body") or "")}
    out = {}
    for kind in ("agent", "human"):
        group = [p for p in prs if author_kind(p) == kind]
        hours = [_hours(p) for p in group]
        failed = sum(1 for p in group if p["number"] in failed_numbers)
        out[kind] = {
            "prs": len(group),
            "lead_time_median_h": round(statistics.median(hours), 2) if hours else None,
            "lead_time_p90_h": round(_p90(hours), 2) if hours else None,
            "failed": failed,
            "change_fail_rate": round(failed / len(group), 3) if group else None,
        }
    return out


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def from_local_git(path: str = ".") -> list[dict]:
    """Treat each 'Merge pull request #n' merge commit on the current branch as one PR."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", path, *args], check=True, capture_output=True, text=True).stdout

    prs = []
    for line in git("log", "--merges", "--first-parent", "--format=%H%x00%cI%x00%s").splitlines():
        sha, merged, subject = line.split("\x00")
        m = re.search(r"#(\d+)", subject)
        if not m:
            continue
        raw = git("log", "--format=%aI%x00%B%x1e", f"{sha}^1..{sha}^2")
        commits = [c.strip("\n").split("\x00", 1) for c in raw.split("\x1e") if c.strip()]
        body = git("log", "-1", "--format=%b", sha)
        prs.append({
            "number": int(m.group(1)),
            "first_commit_at": min(_dt(c[0]) for c in commits),
            "merged_at": _dt(merged),
            "labels": [],
            "body": body,
            "commit_messages": [c[1] for c in commits],
        })
    return prs


GH_QUERY = """
query($owner:String!,$name:String!,$cursor:String){repository(owner:$owner,name:$name){
 pullRequests(states:MERGED,first:50,after:$cursor,orderBy:{field:UPDATED_AT,direction:DESC}){
  pageInfo{hasNextPage endCursor}
  nodes{number body mergedAt labels(first:20){nodes{name}}
   commits(first:100){nodes{commit{authoredDate message}}}}}}}
"""


def from_github(repo: str, max_pages: int = 10) -> list[dict]:
    """Read merged PRs with the gh CLI (uses the caller's own gh login)."""
    owner, name = repo.split("/", 1)
    prs, cursor = [], None
    for _ in range(max_pages):
        args = ["gh", "api", "graphql", "-f", f"query={GH_QUERY}", "-F", f"owner={owner}", "-F", f"name={name}"]
        if cursor:
            args += ["-F", f"cursor={cursor}"]
        data = json.loads(subprocess.run(args, check=True, capture_output=True, text=True).stdout)
        page = data["data"]["repository"]["pullRequests"]
        for n in page["nodes"]:
            commits = [c["commit"] for c in n["commits"]["nodes"]]
            if not commits:
                continue
            prs.append({
                "number": n["number"],
                "first_commit_at": min(_dt(c["authoredDate"]) for c in commits),
                "merged_at": _dt(n["mergedAt"]),
                "labels": [l["name"] for l in n["labels"]["nodes"]],
                "body": n["body"] or "",
                "commit_messages": [c["message"] for c in commits],
            })
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return prs


def markdown(r: dict) -> str:
    rows = ["| Group | PRs | Lead time median (h) | Lead time p90 (h) | Change fail rate |", "|---|---|---|---|---|"]
    for kind in ("agent", "human"):
        g = r[kind]
        rows.append(f"| {kind} | {g['prs']} | {g['lead_time_median_h']} | {g['lead_time_p90_h']} | {g['change_fail_rate']} |")
    return "\n".join(rows) + "\n\nOne small learning project. These numbers describe this repo only.\n"
