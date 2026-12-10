#!/usr/bin/env bash
# Usage: gen-diagram.sh <slot> <wide|tall>  -> diagrams/<slot>-<orient>.png (codex gpt-6-luna, effort max)
set -euo pipefail
cd "$(dirname "$0")" && mkdir -p diagrams
slot="$1"; orient="$2"
desc=$(awk -F'\t' -v s="$slot" '$1==s{print $2}' diagrams.tsv)
[ -n "$desc" ] || { echo "no brief for $slot"; exit 2; }
if [ "$orient" = wide ]; then shape="Landscape 3:2 canvas (1536x1024). Lay the diagram out left to right."
else shape="Portrait 2:3 canvas (1024x1536) for a phone screen. Lay the diagram out top to bottom in one column, with even larger text."; fi
prompt="Use your image generation tool to create ONE image. $(cat diagram-style.txt) $shape Content: $desc
Save the final image as PNG to the absolute path $PWD/diagrams/$slot-$orient.png. Do not create or edit any other file. When done, print only: SAVED diagrams/$slot-$orient.png"
codex exec -m gpt-6-luna -c model_reasoning_effort=max -c service_tier=default \
  --sandbox workspace-write -C "$PWD" --skip-git-repo-check "$prompt" < /dev/null > "diagrams/$slot-$orient.log" 2>&1 || true
tail -1 "diagrams/$slot-$orient.log"
