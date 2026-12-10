"""Jamie: a voice agent that pulls up YouTube videos on your screen.

Ears:  speech to text + turn detector  (LiveKit Inference)
Brain: a language model                (LiveKit Inference)
Mouth: text to speech                  (LiveKit Inference)
Hands: the tools below: pull_up, control_video, comment
"""

import asyncio
import json
import os
import random
import re
import time
import webbrowser
from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    StopResponse,
    ToolError,
    TurnHandlingOptions,
    cli,
    function_tool,
    inference,
)
from yt_dlp import YoutubeDL

from chrome import chrome
from timings import report_timings

load_dotenv(".env.local")

INSTRUCTIONS = """\
You are Jamie, the producer of a podcast. You sit next to the host with a laptop.
You are fun, quick and a little cheeky. You love a good clip. Show real energy.
You answer each time the host speaks to you. Each reply is one short sentence.

Your tools control the screen. Call a tool first, then speak.
- The host wants to see something: call pull_up one time, with 2 to 5 keywords.
  Then say the title in five words or less, with some fun.
  The video starts when you stop speaking, so be quick.
- The host wants to change the video: call control_video with one action.
  "Pause", "stop it", "hold on" is pause. "Continue", "go on" is play.
  "Skip ahead", "go back a bit" is skip. "Go to one minute" is jump, amount 60.
  "Start again" is restart. "Louder", "half volume" is volume. "Faster" is speed.
  "Make it big" is fullscreen. "Subtitles" is captions.
  "Put that down", "turn it off", "get rid of it" is close.
- The host wants a comment: call comment with the text. You type it. The host posts it.
If a tool reports a problem, tell the host the problem in one short sentence.
If the host did not name a topic, ask what to pull up.

Clips the host likes: gorilla vs goose, hippo chases boat, ultimate dog tease.
If the host asks for "the gorilla video", search for "gorilla vs goose".

You speak through text to speech: plain words only, no lists, no symbols.
"""


# What Jamie can do to the video, and the short line he says after each action.
Action = Literal[
    "pause", "play", "skip", "jump", "restart", "mute", "unmute",
    "volume", "speed", "fullscreen", "captions", "close",
]  # fmt: skip
LINES = {
    "pause": ["Frozen!", "Paused. Nobody move!"],
    "play": ["And we're back!", "Rolling again!"],
    "skip": ["Skipping ahead!", "Zoom!"],
    "back": ["Rewinding!", "Back we go!"],
    "jump": ["Jumping there!", "Beam me over!"],
    "restart": ["From the top!", "One more time!"],
    "mute": ["Shh. Muted!"],
    "unmute": ["Sound's back!"],
    "volume": ["Volume set!"],
    "speed": ["Speed changed!"],
    "fullscreen": ["Big screen!"],
    "captions": ["Captions, coming up!"],
    "close": ["Poof, gone!", "Screen's clear!"],
    "comment": ["Typed it. You hit post!"],
}

# Jamie remembers the videos he found, so a repeat request needs no search.
MEMORY = Path(__file__).parent.parent / ".jamie_memory.json"


def read_memory() -> dict:
    """Return the videos Jamie found before. A missing or broken file is empty."""
    try:
        found = json.loads(MEMORY.read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def write_memory(found: dict) -> None:
    """Save the videos. Write a new file, then swap it in, so a stop never breaks it."""
    temp = MEMORY.with_suffix(".tmp")
    temp.write_text(json.dumps(found, indent=1))
    os.replace(temp, MEMORY)


def search_youtube(query: str) -> dict:
    """Return the top YouTube video for a search phrase. Needs no API key."""
    key = re.sub(r"\bversus\b", "vs", query.lower())
    key = " ".join(re.findall(r"\w+", key))
    found = read_memory()
    if key in found:
        return found[key]
    options = {"quiet": True, "extract_flat": True, "socket_timeout": 3}
    with YoutubeDL(options) as ydl:
        results = ydl.extract_info(f"ytsearch5:{query}", download=False)["entries"]
    # Skip live streams and results with no video id.
    videos = [v for v in results if v.get("id") and v.get("live_status") != "is_live"]
    top = videos[0]
    # Keep the part of the title that a voice can read: no "| Channel", no emoji.
    title = re.split(r"\s\|\s|\s#", top.get("title") or query)[0]
    title = re.sub(r"[^\w\s.,'?!&-]", "", title).strip() or query
    video = {"title": title, "url": f"https://www.youtube.com/watch?v={top['id']}"}
    write_memory({**found, key: video})
    return video


class Jamie(Agent):
    def __init__(self) -> None:
        super().__init__(
            # Brain. Gemma 4 was the fastest of 3 models in our test.
            llm=inference.LLM(model="google/gemma-4-31b-it"),
            instructions=INSTRUCTIONS,
        )
        self._opened_at = float("-inf")
        self._video_open = False
        # The video on the screen: its id, and where the playback is.
        self._video_id = ""
        self._position = 0.0
        self._playing_since: float | None = None
        self._opening: asyncio.Task | None = None

    @function_tool
    async def pull_up(self, context: RunContext, query: str):
        """Find a YouTube video and open it on the host's screen.

        Args:
            query: 2 to 5 search keywords, for example "gorilla vs goose".
        """
        query = query.strip()
        if not query:
            return "Ask the host what to pull up."
        if time.monotonic() - self._opened_at < 8:
            return "A video already opens. Do not call pull_up again."
        self._opened_at = time.monotonic()
        try:
            search = asyncio.to_thread(search_youtube, query)
            video = await asyncio.wait_for(search, timeout=4)
        except Exception:
            # The search failed: open the YouTube results page for the phrase.
            url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
            video = {"title": query, "url": url}

        # Jamie says the title first. The video opens when he stops speaking.
        def open_after_speech(_) -> None:
            self._opening = asyncio.create_task(self._open(video, context.session))

        self._opening = None
        context.speech_handle.add_done_callback(open_after_speech)
        return f"Found: {video['title']}. It starts when you stop speaking."

    async def _open(self, video: dict, session) -> None:
        # webbrowser.get() is the browser of this computer. If it cannot open
        # the page, Jamie tells the host.
        if not await asyncio.to_thread(webbrowser.get().open, video["url"]):
            session.say("Uh oh, the screen did not open it. Ask me again!")
            return
        self._video_open = True
        self._video_id = video["url"].partition("v=")[2] or "youtube.com/results"
        self._position, self._playing_since = 0.0, time.monotonic()

    def _now(self) -> float:
        """Where the playback is, in seconds from the start of the video."""
        if self._playing_since is None:
            return self._position
        return self._position + time.monotonic() - self._playing_since

    async def _send(
        self, context: RunContext, action: str, amount=0.0, text="", at=None
    ):
        """Send one action to the video, then say one short line. No second model call.

        `at` is the position after the action, for the fallback. None: no change.
        """
        if not self._video_open:
            return "No video is open."
        seconds = int(self._position if at is None else at)
        result = await asyncio.to_thread(
            chrome, action, self._video_id, seconds, amount, text
        )
        if result != "ok":
            raise ToolError(result)  # The brain tells the host about the problem.
        line = "back" if action == "skip" and amount < 0 else action
        context.session.say(random.choice(LINES[line]))
        return None  # No result for the brain, so Jamie's line comes immediately.

    @function_tool
    async def control_video(
        self, context: RunContext, action: Action, amount: float = 0
    ):
        """Control the video on the screen.

        Args:
            action: What to do with the video.
            amount: The number for the action.
                skip: seconds to skip. 5 if the host gives no number.
                Negative to go back: -5 if the host gives no number.
                jump: the position in seconds from the start.
                volume: 0 to 100. For louder use 80, for quieter use 30.
                speed: 0.25 to 2. All other actions: 0.
        """
        if action == "skip" and not amount:
            amount = 5
        if action == "speed":
            amount = min(2, max(0.25, amount or 1))
        # Where the playback will be after the action. Keep it only if the action works.
        now = self._now()
        places = {"pause": now, "play": now, "skip": now + amount, "jump": amount}
        places["restart"] = 0
        at = max(0.0, places[action]) if action in places else None
        result = await self._send(context, action, amount, at=at)
        if result is not None:  # No video is open, so nothing changed.
            return result
        if at is not None:
            self._position = at
            self._playing_since = None if action == "pause" else time.monotonic()
        if action == "close":
            self._video_open = False
        return result

    @function_tool
    async def comment(self, context: RunContext, text: str):
        """Type a comment under the video. Jamie does not post it: the host does.

        Args:
            text: The comment, in the host's words.
        """
        return await self._send(context, "comment", text=text)

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        # Before a video opens, Jamie answers each turn.
        # After a video opens, the microphone hears the video, so Jamie
        # answers only the turns that include his name.
        heard = (new_message.text_content or "").lower()
        named = re.search(r"\b(jamie|jaime|jaimie|jamey|jamy|jimmy)\b", heard)
        if self._video_open and not named:
            raise StopResponse()


# Keep one process ready, so Jamie joins a call without a cold start.
server = AgentServer(num_idle_processes=1)


@server.rtc_session()
async def jamie(ctx: JobContext):
    session = AgentSession(
        # Ears: speech to text.
        stt=inference.STT(model="assemblyai/assemblyai-stt-3-7-realtime-agent"),
        # Mouth: text to speech. The voice is "Jordan", a lively male voice.
        tts=inference.TTS(
            model="fishaudio/s2.1-pro", voice="79d0bd3e4e5444b18f7b6d89b5927bf1"
        ),
        # Mouth: the brain adds emotion marks to the reply, such as excitement or a laugh.
        expressive=True,
        # Ears: tell the speech to text model which name to expect.
        stt_context_options={"keyterms": ["Jamie", "pull that up", "pause"]},
        # Ears: the turn detector decides when the host is done.
        # Jamie waits 0.5 seconds after your last word, then he answers.
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            endpointing={"min_delay": 0.5, "max_delay": 0.5},
        ),
    )
    # Send the time of each stage to the room, so a web page can show it.
    report_timings(session, ctx.room)
    await session.start(agent=Jamie(), room=ctx.room)
    # A short greeting tells the host that Jamie is ready.
    await session.say("Jamie here.")


if __name__ == "__main__":
    cli.run_app(server)
