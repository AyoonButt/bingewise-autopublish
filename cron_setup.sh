#!/bin/bash
# cron_setup.sh — prints the crontab lines needed to run the pipeline.
#
# Usage:
#   bash cron_setup.sh            # prints lines to copy
#   bash cron_setup.sh --install  # installs directly into crontab
#
# The pipeline has two persistent components:
#   1. auto_capture.py  — runs on a schedule (cron)
#   2. watcher.py       — must run continuously in the background

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$(command -v python3)"
LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"

# cron runs with a stripped PATH that omits Homebrew; set it explicitly so
# ffmpeg/ffprobe (installed via brew) are found by the pipeline.
CRON_PATH="PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

CAPTURE_JOB="0 10 * * 2 $CRON_PATH && cd \"$SCRIPT_DIR\" && $PYTHON video/capture/mobile/auto_capture.py >> \"$LOG_DIR/cron.log\" 2>&1"
WATCHER_JOB="@reboot $CRON_PATH && cd \"$SCRIPT_DIR\" && $PYTHON video/edit/watcher.py >> \"$LOG_DIR/watcher.log\" 2>&1 &"

echo ""
echo "=== BingeWise Auto-Publish Cron Setup ==="
echo ""
echo "Add these lines to your crontab (run 'crontab -e'):"
echo ""
echo "# Run capture every Tuesday at 10:00 AM"
echo "$CAPTURE_JOB"
echo ""
echo "# Start watcher on system boot (or run manually with nohup)"
echo "$WATCHER_JOB"
echo ""

if [[ "${1:-}" == "--install" ]]; then
    echo "Installing into crontab..."
    # Append to existing crontab, avoiding duplicates
    (crontab -l 2>/dev/null | grep -v "bingewise-autopublish"; \
     echo "# BingeWise Auto-Publish"; \
     echo "$CAPTURE_JOB"; \
     echo "$WATCHER_JOB") | crontab -
    echo "Done. Run 'crontab -l' to verify."
fi

echo ""
echo "To start the watcher NOW (without rebooting):"
echo "  nohup $PYTHON \"$SCRIPT_DIR/video/edit/watcher.py\" >> \"$LOG_DIR/watcher.log\" 2>&1 &"
echo ""
