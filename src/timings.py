"""Measure each stage of a turn, and send the times to the room.

A web page in the room can read them from the text stream "jamie.timings".
Each message is a small JSON, for example {"ears": 540} or {"hands": 45, "tool": "pull_up"}.
All times are in milliseconds.

- ears:  from the end of your speech to the decision that your turn is done.
- brain: from that decision to the tool call. With no tool: to the first word.
- hands: the run time of the tool.
- mouth: from the end of the brain or the hands to the first sound.
"""

import asyncio
import json

from livekit import rtc
from livekit.agents import AgentSession
from livekit.agents.llm import ChatMessage


def report_timings(session: AgentSession, room: rtc.Room) -> None:
    marks: dict[str, float] = {}
    tasks: set[asyncio.Task] = set()

    def ms(seconds: float) -> int:
        return round(seconds * 1000)

    def send(**times) -> None:
        async def publish() -> None:
            try:
                text = json.dumps(times)
                await room.local_participant.send_text(text, topic="jamie.timings")
            except Exception:
                pass  # No room, for example in the terminal console.

        task = asyncio.create_task(publish())
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    @session.on("agent_state_changed")
    def on_state(event) -> None:
        if event.new_state == "thinking":
            marks.update(start=event.created_at, tool=0)
        elif event.new_state == "speaking" and "start" in marks:
            send(mouth=ms(event.created_at - marks.pop("start")))

    @session.on("tool_execution_updated")
    def on_tool(event) -> None:
        update = event.update
        if update.type == "tool_call_started":
            start = marks.get("start", event.created_at)
            marks.update(tool=event.created_at)
            send(brain=ms(event.created_at - start), tool=update.function_call.name)
        elif update.type == "tool_call_ended" and marks.get("tool"):
            send(hands=ms(event.created_at - marks["tool"]), status=update.status)
            marks.update(start=event.created_at, tool_ran=1)

    @session.on("conversation_item_added")
    def on_item(event) -> None:
        if not isinstance(event.item, ChatMessage):
            return
        times = event.item.metrics or {}
        if event.item.role == "user" and times.get("end_of_turn_delay"):
            marks.pop("tool_ran", None)
            send(ears=ms(times["end_of_turn_delay"]))
        elif event.item.role == "assistant" and not marks.pop("tool_ran", None):
            # A turn with no tool: the exact times of the brain and the mouth.
            brain, mouth = times.get("llm_node_ttft"), times.get("tts_node_ttfb")
            if brain and mouth:
                send(brain=ms(brain), mouth=ms(mouth))
