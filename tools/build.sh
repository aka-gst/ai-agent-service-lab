#!/usr/bin/env sh
# Rebuild the web practicum from the Markdown labs. Run after editing them.
set -eu

BASE_URL="https://aka-gst.ru/praktikum/llm/"
GENERATED_AT="${1:-$(git log -1 --format=%cs -- labs docs templates README.md ROADMAP.md)}"

python3 tools/build_course.py \
  --id llm-service-lab \
  --stage 3 \
  --generated-at "$GENERATED_AT" \
  --output course/llm-service-lab.json

python3 tools/render_course.py course/llm-service-lab.json \
  --output web \
  --base-url "$BASE_URL"
