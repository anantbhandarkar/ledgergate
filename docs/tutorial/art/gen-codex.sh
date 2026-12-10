#!/usr/bin/env bash
# Usage: gen-codex.sh <slot>   -> codex/<slot>.png  (codex gpt-6-luna, effort max)
set -euo pipefail
cd "$(dirname "$0")" && mkdir -p codex
slot="$1"
desc=$(awk -F'\t' -v s="$slot" '$1==s{print $2}' briefs.tsv)
[ -n "$desc" ] || { echo "no brief for $slot"; exit 2; }
prompt="Use your image generation tool to create ONE image. Subject: $desc $(cat style.txt)
Save the final image as PNG to the absolute path $PWD/codex/$slot.png. Do not create or edit any other file. When done, print only: SAVED codex/$slot.png"
codex exec -m gpt-6-luna -c model_reasoning_effort=max -c service_tier=default \
  --sandbox workspace-write -C "$PWD" --skip-git-repo-check "$prompt" < /dev/null > "codex/$slot.log" 2>&1 || true
tail -1 "codex/$slot.log"; ls -la "codex/$slot.png" 2>/dev/null | awk '{print $5, $9}'
