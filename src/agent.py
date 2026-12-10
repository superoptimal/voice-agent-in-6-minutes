"""Jamie: a voice agent that pulls up YouTube videos on your screen.

Ears:  speech to text + turn detector  (LiveKit Inference)
Brain: a language model                (LiveKit Inference)
Mouth: text to speech                  (LiveKit Inference)
Hands: the pull_up tool below
"""

import asyncio
import json
import re
import time
import webbrowser
from pathlib import Path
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
You listen and wait. You answer each time the host speaks to you.
When the host wants to see something, call pull_up one time.
If the host did not name a topic, ask what to pull up.
Use 2 to 5 keywords for the search, not the full sentence.
Then say the title of the video in five words or less.
Keep every reply to one or two short, casual sentences.
You speak through text to speech: plain words only, no lists, no symbols.
"""


# Jamie remembers the videos he found, so a repeat request needs no search.
MEMORY = Path(__file__).parent.parent / ".jamie_memory.json"


def search_youtube(query: str) -> dict:
    """Return the top YouTube video for a search phrase. Needs no API key."""
    key = re.sub(r"\bversus\b", "vs", query.lower())
    key = " ".join(re.findall(r"\w+", key))
    found = json.loads(MEMORY.read_text()) if MEMORY.exists() else {}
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
    MEMORY.write_text(json.dumps({**found, key: video}, indent=1))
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

    @function_tool
    async def pull_up(self, context: RunContext, query: str):
        """Find a YouTube video and open it on the host's screen.

        Args:
            query: 2 to 5 search keywords, for example "gorilla vs goose".
        """
        query = query.strip()
        if not query:
            return "Ask the host what to pull up."
        if time.monotonic() - self._opened_at < 3:
            return "A video already opens. Do not call pull_up again."
        self._opened_at = time.monotonic()
        try:
            search = asyncio.to_thread(search_youtube, query)
            video = await asyncio.wait_for(search, timeout=4)
        except Exception:
            # The search failed: open the YouTube results page for the phrase.
            url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
            video = {"title": query, "url": url}
        # Open the video immediately. Jamie says the title while it loads.
        self._video_open = True
        await asyncio.to_thread(webbrowser.open, video["url"])
        return f"Opening: {video['title']}"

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
        # Mouth: text to speech. The voice is "Adrian", a casual American male.
        tts=inference.TTS(
            model="fishaudio/s2.1-pro", voice="bf322df2096a46f18c579d0baa36f41d"
        ),
        # Ears: tell the speech to text model which name to expect.
        stt_context_options={"keyterms": ["Jamie", "pull that up"]},
        # Ears: the turn detector decides when the host is done.
        # Jamie waits 0.5 seconds after your last word, then he answers.
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            endpointing={"min_delay": 0.5, "max_delay": 0.5},
        ),
    )
    await session.start(agent=Jamie(), room=ctx.room)
    # A short greeting tells the host that Jamie is ready.
    await session.say("Jamie here.")


if __name__ == "__main__":
    cli.run_app(server)
