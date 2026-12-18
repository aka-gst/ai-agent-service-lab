#!/usr/bin/env sh
# Rebuild the web practicum from the DOCX master. Run after editing the DOCX.
set -eu

DOCUMENT="docs/praktikum_codex_hermes_full_windows_macos_ru_v3.docx"
RAW="https://github.com/aka-gst/agent-lab/raw/main/docs"
BASE_URL="https://aka-gst.ru/praktikum/testirovanie/"
GENERATED_AT="${1:-$(git log -1 --format=%cs -- "$DOCUMENT")}"

python3 tools/build_course.py "$DOCUMENT" \
  --id qa-local-agent \
  --stage 2 \
  --generated-at "$GENERATED_AT" \
  --download "PDF=$RAW/praktikum_codex_hermes_full_windows_macos_ru_v3.pdf" \
  --download "DOCX=$RAW/praktikum_codex_hermes_full_windows_macos_ru_v3.docx" \
  --output course/qa-local-agent.json

python3 tools/render_course.py course/qa-local-agent.json \
  --output web \
  --base-url "$BASE_URL"
