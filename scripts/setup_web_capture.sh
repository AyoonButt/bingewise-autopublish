#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m pip install -r requirements.txt
python3 -m pip install playwright
python3 -m playwright install chromium

echo "Web capture deps installed. Run:"
echo "  WEB_BASE_URL=https://your-web-app python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web"
