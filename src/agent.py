"""Jamie: a voice agent that pulls up YouTube videos on your screen.

Ears:  speech to text + turn detector  (LiveKit Inference)
Brain: a language model                (LiveKit Inference)
Mouth: text to speech                  (LiveKit Inference)
Hands: the pull_up tool below
"""

import asyncio
import contextlib
import re
import time
import webbrowser
from urllib.parse import quote_plus

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    StopResponse,
    TurnHandlingOptions,
    cli,
    function_tool,
    inference,
)
from yt_dlp import YoutubeDL

load_dotenv(".env.local")

INSTRUCTIONS = """\
You are Jamie, a podcast producer. You sit next to the host with a laptop.
When the host wants to see something, call pull_up one time.
Use 2 to 5 keywords for the search, not the full sentence.
Then say the title of the video in one short sentence.
Keep every reply to one or two short, casual sentences.
You speak through text to speech: plain words only, no lists, no symbols.
"""


def search_youtube(query: str) -> dict:
    """Return the top YouTube video for a search phrase. Needs no API key."""
    options = {"quiet": True, "extract_flat": True, "socket_timeout": 3}
    with YoutubeDL(options) as ydl:
        results = ydl.extract_info(f"ytsearch5:{query}", download=False)["entries"]
    # Skip live streams and results with no video id.
    videos = [v for v in results if v.get("id") and v.get("live_status") != "is_live"]
    top = videos[0]
    # Keep the part of the title that a voice can read: no "| Channel", no emoji.
    title = re.split(r"\s\|\s|\s#", top.get("title") or query)[0]
    title = re.sub(r"[^\w\s.,'?!&-]", "", title).strip() or query
    return {"title": title, "url": f"https://www.youtube.com/watch?v={top['id']}"}


class Jamie(Agent):
    def __init__(self) -> None:
        super().__init__(
            # Brain. Gemma 4 was the fastest of 3 models in our test.
            llm=inference.LLM(model="google/gemma-4-31b-it"),
            instructions=INSTRUCTIONS,
        )
        self._opener: asyncio.Task | None = None
        self._video_started = float("-inf")

    @function_tool
    async def pull_up(self, context: RunContext, query: str):
        """Find a YouTube video and open it on the host's screen.

        Args:
            query: 2 to 5 search keywords, for example "gorilla vs goose".
        """
        query = query.strip()
        if not query:
            return "Ask the host what to pull up."
        if self._opener and not self._opener.done():
            return "A video already opens. Do not call pull_up again."
        try:
            search = asyncio.to_thread(search_youtube, query)
            video = await asyncio.wait_for(search, timeout=4)
        except Exception:
            # The search failed: open the YouTube results page for the phrase.
            url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
            video = {"title": query, "url": url}
        self._opener = asyncio.create_task(
            self._open_after_speech(context, video["url"])
        )
        return f"Opening: {video['title']}"

    async def _open_after_speech(self, context: RunContext, url: str) -> None:
        """Open the browser after Jamie says the title, so the video does not talk over him."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(context.speech_handle.wait_for_playout(), timeout=15)
        self._video_started = time.monotonic()
        await asyncio.to_thread(webbrowser.open, url)

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        # While a video plays, the microphone hears it. For 60 seconds after a
        # video opens, ignore every turn until the host says "Jamie".
        heard = (new_message.text_content or "").lower()
        if re.search(r"\b(jamie|jaime|jamey|jimmy)\b", heard):
            self._video_started = float("-inf")
        elif time.monotonic() - self._video_started < 60:
            raise StopResponse()


server = AgentServer()


@server.rtc_session()
async def jamie(ctx: JobContext):
    session = AgentSession(
        # Ears: speech to text.
        stt=inference.STT(model="assemblyai/assemblyai-stt-3-7-realtime-agent"),
        # Mouth: text to speech. The voice is "Adrian", a casual American male.
        tts=inference.TTS(
            model="fishaudio/s2.1-pro", voice="bf322df2096a46f18c579d0baa36f41d"
        ),
        # Ears: tell the speech to text model which name to expect.
        stt_context_options={"keyterms": ["Jamie"]},
        # Ears: the turn detector decides when the host is done.
        turn_handling=TurnHandlingOptions(turn_detection=inference.TurnDetector()),
    )
    await session.start(agent=Jamie(), room=ctx.room)
    await session.say("Jamie here. What should I pull up?")


if __name__ == "__main__":
    cli.run_app(server)
