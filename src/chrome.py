"""Control the YouTube tab in Google Chrome on a Mac. Jamie's remote control.

AppleScript finds the tab of the video. To pause or play, it runs one line of
JavaScript in the tab. Chrome allows this only if you turn on
View > Developer > Allow JavaScript from Apple Events. If it is off, the script
uses the fallback: it shows a "paused" page, or loads the video again at the
same time.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = """
on run {action, videoKey, js, fallback}
  tell application "Google Chrome"
    repeat with w in windows
      repeat with t in tabs of w
        if URL of t contains videoKey then
          if action is "close" then
            close t
          else
            try
              execute t javascript js
            on error
              set URL of t to fallback
            end try
          end if
          return "ok"
        end if
      end repeat
    end repeat
  end tell
  return "no tab"
end run
"""

PAUSED_PAGE = """<!doctype html><title>Paused</title>
<body style="margin:0;background:#000;display:grid;place-items:center;height:100vh">
<img id="i" style="max-width:100%;max-height:100vh;opacity:.55">
<div style="position:fixed;color:#fff;font:700 120px system-ui">&#10074;&#10074;</div>
<script>
i.src = "https://i.ytimg.com/vi/" + new URLSearchParams(location.search).get("v") + "/hqdefault.jpg"
</script>"""


def chrome(action: str, video_id: str, seconds: int = 0) -> str:
    """Do "pause", "play" or "close" on the tab of this video. Return "ok" or the problem."""
    if sys.platform != "darwin":
        return "This works only on a Mac with Google Chrome."
    page = Path(tempfile.gettempdir()) / "jamie_paused.html"
    page.write_text(PAUSED_PAGE)
    if action == "pause":
        js = "document.querySelector('video').pause()"
        fallback = f"{page.as_uri()}?v={video_id}"
    else:
        js = "document.querySelector('video').play()"
        fallback = f"https://www.youtube.com/watch?v={video_id}&t={seconds}s"
    try:
        command = ["osascript", "-e", SCRIPT, action, video_id, js, fallback]
        done = subprocess.run(command, capture_output=True, text=True, timeout=4)
    except subprocess.TimeoutExpired:
        return "Chrome did not answer. The host must allow the control of Chrome."
    return done.stdout.strip() or done.stderr.strip()
