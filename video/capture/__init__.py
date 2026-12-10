"""
video.capture — capture backends, split by platform:
  mobile/  Android (ADB): adb_controller, logcat_reader, auto_capture
  web/     Web (Playwright): web_controller, web_auto_capture
Both emit the same contract into incoming_videos/: one mp4 + .markers.json
sidecar, consumed unchanged by video/edit/ (watcher).
"""
