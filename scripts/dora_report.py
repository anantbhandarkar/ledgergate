"""Print DORA numbers as a Markdown table.

Usage:
  uv run python scripts/dora_report.py --local            # merge commits in this checkout
  uv run python scripts/dora_report.py --github OWNER/REPO # merged PRs via the gh CLI
"""

import argparse

from ledgergate import dora

ap = argparse.ArgumentParser()
g = ap.add_mutually_exclusive_group(required=True)
g.add_argument("--local", action="store_true")
g.add_argument("--github", metavar="OWNER/REPO")
args = ap.parse_args()
prs = dora.from_local_git(".") if args.local else dora.from_github(args.github)
print(dora.markdown(dora.report(prs)))
