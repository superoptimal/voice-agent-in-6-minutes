"""Control the YouTube tab in Google Chrome on a Mac. Jamie's remote control.

AppleScript finds the tab of the video and runs one line of JavaScript in it.
Chrome allows this only if you turn on
View > Developer > Allow JavaScript from Apple Events. If it is off, the script
uses the fallback where one exists: it shows a "paused" page, or loads the
video again at the correct time.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = """
on run argv
  set {action, videoKey, js, fallback} to {item 1, item 2, item 3, item 4} of argv
  tell application "Google Chrome"
    repeat with w in windows
      repeat with t in tabs of w
        if URL of t contains videoKey then
          if action is "close" then
            close t
            return "ok"
          end if
          try
            execute t javascript js
          on error
            if fallback is "" then return "blocked"
            set URL of t to fallback
          end try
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

# Type a comment: scroll to the comment box, click it, then type. Do not post.
COMMENT = """(async () => {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  for (let i = 0; i < 40; i++) {
    const box = document.querySelector("#simplebox-placeholder");
    if (box) {
      box.click();
      await wait(400);
      const input = document.querySelector("#contenteditable-root");
      input.focus();
      document.execCommand("insertText", false, TEXT);
      input.scrollIntoView({ block: "center" });
      return;
    }
    window.scrollBy(0, 300);
    await wait(250);
  }
})()"""

PROBLEMS = {
    "no tab": "I cannot find the tab of the video in Chrome.",
    "blocked": "Chrome blocks this. The host must turn on View, Developer, "
    "Allow JavaScript from Apple Events.",
}


def chrome(
    action: str, video_id: str, seconds: int = 0, amount: float = 0, text: str = ""
) -> str:
    """Do one action on the tab of this video. Return "ok" or the problem.

    `seconds` is the position in the video after the action. It is for the fallback.
    """
    if sys.platform != "darwin":
        return "This works only on a Mac with Google Chrome."
    page = Path(tempfile.gettempdir()) / "jamie_paused.html"
    page.write_text(PAUSED_PAGE)
    watch = f"https://www.youtube.com/watch?v={video_id}&t={seconds}s"
    v = "document.querySelector('video')"
    click = "document.querySelector('.ytp-{}-button').click()"
    # Each action: the JavaScript, and the fallback URL if Chrome blocks JavaScript.
    actions = {
        "pause": (f"{v}.pause()", f"{page.as_uri()}?v={video_id}"),
        "play": (f"{v}.play()", watch),
        "skip": (f"{v}.currentTime += {amount}", watch),
        "jump": (f"{v}.currentTime = {amount}", watch),
        "restart": (f"{v}.currentTime = 0; {v}.play()", watch),
        "mute": (f"{v}.muted = true", ""),
        "unmute": (f"{v}.muted = false", ""),
        "volume": (f"{v}.muted = false; {v}.volume = {amount} / 100", ""),
        "speed": (f"{v}.playbackRate = {amount}", ""),
        "fullscreen": (click.format("size"), ""),  # The large "theater" view.
        "captions": (click.format("subtitles"), ""),
        "comment": (COMMENT.replace("TEXT", json.dumps(text)), ""),
        "close": ("", ""),
    }
    js, fallback = actions[action]
    try:
        # The last two arguments are for a stand-in that shows the video elsewhere.
        command = ["osascript", "-e", SCRIPT, action, video_id, js, fallback]
        command += [str(amount), text]
        done = subprocess.run(command, capture_output=True, text=True, timeout=4)
    except subprocess.TimeoutExpired:
        return "Chrome did not answer. The host must allow the control of Chrome."
    result = done.stdout.strip() or done.stderr.strip()
    return PROBLEMS.get(result, result or "The screen did not answer.")
