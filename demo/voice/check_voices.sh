#!/usr/bin/env bash
set -uo pipefail
K=$(readlink -f "${KOKORO_DIR:-$HOME/omlx-models/kokoro-tts}")
for f in "$K"/voices/*.pt; do
  v=$(basename "$f" .pt)
  code=$(curl -s -o /dev/null -m 60 -w "%{http_code}" -H "Authorization: Bearer $OMLX_API_KEY" \
    -H 'content-type: application/json' "$OMLX_URL/audio/speech" \
    -d "{\"model\":\"${TTS_MODEL:-kokoro-tts}\",\"input\":\"Hello, this is a test of the voice.\",\"voice\":\"$v\",\"response_format\":\"wav\"}")
  echo "$v $code"
done
