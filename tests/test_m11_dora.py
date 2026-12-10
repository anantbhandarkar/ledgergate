"""Milestone 11: DORA lead time and change fail rate per PR, agent-written vs human-written."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ledgergate import dora

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def pr(number, hours, *, agent=False, labels=(), body=""):
    msg = "feat: x\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" if agent else "feat: x"
    return {
        "number": number,
        "first_commit_at": T0,
        "merged_at": T0 + timedelta(hours=hours),
        "labels": list(labels),
        "body": body,
        "commit_messages": [msg],
    }


def test_classifies_agent_written_prs_by_trailer_or_label():
    assert dora.author_kind(pr(1, 1, agent=True)) == "agent"
    assert dora.author_kind(pr(2, 1, labels=["agent-written"])) == "agent"
    assert dora.author_kind(pr(3, 1)) == "human"


def test_lead_time_median_and_p90_per_group():
    prs = [pr(1, 2, agent=True), pr(2, 4, agent=True), pr(3, 6, agent=True),
           pr(4, 10), pr(5, 20)]
    r = dora.report(prs)
    assert r["agent"]["prs"] == 3
    assert r["agent"]["lead_time_median_h"] == 4.0
    assert r["human"]["lead_time_median_h"] == 15.0
    assert r["agent"]["lead_time_p90_h"] == 6.0


def test_change_fail_rate_counts_prs_that_a_revert_or_hotfix_points_at():
    prs = [pr(1, 1, agent=True), pr(2, 1, agent=True), pr(3, 1),
           pr(4, 1, labels=["hotfix"], body="Fixes-PR: #1"),
           pr(5, 1, body="Reverts #3")]
    r = dora.report(prs)
    # PR 1 (agent) and PR 3 (human) failed. Fix PRs count as changes too.
    assert r["agent"]["failed"] == 1 and r["agent"]["prs"] == 2
    assert r["agent"]["change_fail_rate"] == 0.5
    assert r["human"]["failed"] == 1 and r["human"]["prs"] == 3


def test_empty_group_reports_none_not_zero():
    r = dora.report([pr(1, 3)])
    assert r["agent"]["prs"] == 0
    assert r["agent"]["lead_time_median_h"] is None
    assert r["agent"]["change_fail_rate"] is None


def test_local_git_adapter_reads_merge_commits(tmp_path):
    import subprocess

    def git(*a, env=None):
        return subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, text=True,
                              env=env).stdout

    import os
    base_env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}

    def at(ts):
        return {**base_env, "GIT_AUTHOR_DATE": ts, "GIT_COMMITTER_DATE": ts}

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "root", env=at("2026-12-01T08:00:00Z"))
    git("checkout", "-q", "-b", "feature")
    git("commit", "-q", "--allow-empty", "-m", "work\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>",
        env=at("2026-12-01T09:00:00Z"))
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "feature", "-m", "Merge pull request #7 from x/feature",
        env=at("2026-12-01T12:00:00Z"))
    prs = dora.from_local_git(str(tmp_path))
    assert len(prs) == 1
    assert prs[0]["number"] == 7
    assert dora.author_kind(prs[0]) == "agent"
    assert dora.report(prs)["agent"]["lead_time_median_h"] == 3.0
