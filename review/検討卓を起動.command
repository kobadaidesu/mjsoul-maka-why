#!/bin/zsh
set -eu
cd -- "${0:A:h}"
url=http://127.0.0.1:18749/
if [[ ! -f ../.cache/mjcap-review-table.html ]]; then
  print -u2 'README の手順で先に検討卓をビルドしてください。'
  exit 1
fi
if ! curl -fs --max-time 2 "$url" -o /dev/null; then
  nohup python3 review_service.py </dev/null >/dev/null 2>&1 &
  for attempt in {1..30}; do
    curl -fs --max-time 1 "$url" -o /dev/null && break
    sleep 0.1
  done
  curl -fsS --max-time 2 "$url" -o /dev/null
fi
open "$url"
