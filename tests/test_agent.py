"""Offline tests for Jamie (src/agent.py). No network, no models, no real browser."""

import asyncio
import os
import pathlib
import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

# Jamie() builds inference.LLM, which needs credentials. Dummy values are enough.
os.environ.setdefault("LIVEKIT_API_KEY", "test-key-not-real")
os.environ.setdefault("LIVEKIT_API_SECRET", "test-secret-not-real-0123456789abcdef")
os.environ.setdefault("LIVEKIT_URL", "wss://example.invalid")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

import agent

QUERY = "mantis shrimp punch"
RESULTS_URL = "https://www.youtube.com/results?search_query=mantis+shrimp+punch"


def fake_youtube(monkeypatch, entries):
    """Make YoutubeDL return these search entries."""
    ydl = MagicMock()
    ydl.return_value.__enter__.return_value.extract_info.return_value = {
        "entries": entries
    }
    monkeypatch.setattr(agent, "YoutubeDL", ydl)


class FakeContext:
    """A stand-in for RunContext. It records what Jamie says.

    end_speech() does what the session does when Jamie stops speaking.
    """

    def __init__(self):
        self.lines = []
        self.session = SimpleNamespace(say=self.lines.append)
        self.callbacks = []
        self.speech_handle = SimpleNamespace(add_done_callback=self.callbacks.append)

    async def end_speech(self, jamie):
        for callback in self.callbacks:
            callback(self.speech_handle)
        self.callbacks.clear()
        if jamie._opening:
            await jamie._opening


@pytest.fixture(autouse=True)
def empty_memory(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "MEMORY", tmp_path / "memory.json")


@pytest.fixture
def browser(monkeypatch):
    opener = MagicMock(return_value=True)
    monkeypatch.setattr(agent.webbrowser, "get", lambda: SimpleNamespace(open=opener))
    return opener


def turn(text):
    return SimpleNamespace(text_content=text)


def test_search_skips_live_streams_and_entries_without_id(monkeypatch):
    fake_youtube(
        monkeypatch,
        [
            {"id": None, "title": "No id"},
            {"id": "live1", "title": "Live", "live_status": "is_live"},
            {
                "id": "abc",
                "title": "Mantis Shrimp Packs a Punch | Predator in Paradise",
            },
        ],
    )
    video = agent.search_youtube(QUERY)
    assert video == {
        "title": "Mantis Shrimp Packs a Punch",
        "url": "https://www.youtube.com/watch?v=abc",
    }


@pytest.mark.parametrize(
    ("title", "expected"),
    [("Mantis shrimp wow 🦐🔥", "Mantis shrimp wow"), (None, QUERY)],
)
def test_search_cleans_the_title(monkeypatch, title, expected):
    fake_youtube(monkeypatch, [{"id": "abc", "title": title}])
    assert agent.search_youtube(QUERY)["title"] == expected


def test_search_raises_when_no_entry_is_usable(monkeypatch):
    fake_youtube(monkeypatch, [{"id": "x", "live_status": "is_live"}])
    with pytest.raises(IndexError):
        agent.search_youtube(QUERY)


async def test_pull_up_opens_the_video_after_jamie_speaks(monkeypatch, browser):
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Mantis Shrimp | Nat Geo"}])
    jamie, ctx = agent.Jamie(), FakeContext()
    assert "Found: Mantis Shrimp." in await jamie.pull_up(ctx, QUERY)
    browser.assert_not_called()  # Jamie speaks first.
    # A second call in the same moment opens nothing more.
    assert "already" in await jamie.pull_up(FakeContext(), "other")
    await ctx.end_speech(jamie)
    browser.assert_called_once_with("https://www.youtube.com/watch?v=abc")


async def test_jamie_tells_the_host_if_the_video_does_not_open(monkeypatch, browser):
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Mantis Shrimp"}])
    browser.return_value = False
    jamie, ctx = agent.Jamie(), FakeContext()
    await jamie.pull_up(ctx, QUERY)
    await ctx.end_speech(jamie)
    assert "did not open" in ctx.lines[0]
    # No video is open, so Jamie answers turns without his name.
    await jamie.on_user_turn_completed(None, turn("what happened"))


def test_search_remembers_a_video(monkeypatch):
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Gorilla vs. Goose"}])
    first = agent.search_youtube("gorilla versus goose")
    fake_youtube(monkeypatch, [])  # A new search finds nothing.
    assert agent.search_youtube("Gorilla vs. Goose!") == first


@pytest.mark.parametrize("broken", ["{", "[]", '{"key": '])
def test_a_broken_memory_file_does_not_stop_the_search(monkeypatch, broken):
    agent.MEMORY.write_text(broken)
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Gorilla vs. Goose"}])
    video = agent.search_youtube("gorilla versus goose")
    assert video["url"] == "https://www.youtube.com/watch?v=abc"
    # The search writes a good file again, and leaves no temporary file.
    assert agent.read_memory() == {"gorilla vs goose": video}
    assert not agent.MEMORY.with_suffix(".tmp").exists()


@pytest.mark.parametrize("query", ["", "   "])
async def test_pull_up_with_empty_query_opens_nothing(browser, query):
    jamie = agent.Jamie()
    assert "Ask the host" in await jamie.pull_up(FakeContext(), query)
    browser.assert_not_called()


def search_fails(query):
    raise RuntimeError("no network")


@pytest.mark.parametrize("problem", ["exception", "no entries", "slow"])
async def test_pull_up_falls_back_to_the_results_page(monkeypatch, browser, problem):
    release = threading.Event()
    if problem == "exception":
        monkeypatch.setattr(agent, "search_youtube", search_fails)
    elif problem == "no entries":
        fake_youtube(monkeypatch, [])
    else:
        # A search that never ends. Cut the 4 s limit so the test stays fast.
        monkeypatch.setattr(agent, "search_youtube", lambda q: release.wait(5))
        real_wait_for = asyncio.wait_for
        monkeypatch.setattr(
            agent.asyncio,
            "wait_for",
            lambda aw, timeout: real_wait_for(aw, timeout=min(timeout, 0.1)),
        )
    try:
        jamie, ctx = agent.Jamie(), FakeContext()
        assert f"Found: {QUERY}." in await jamie.pull_up(ctx, QUERY)
        await ctx.end_speech(jamie)
        browser.assert_called_once_with(RESULTS_URL)
    finally:
        release.set()  # Let the slow search thread end.


async def open_a_video(monkeypatch, jamie):
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Mantis Shrimp"}])
    ctx = FakeContext()
    await jamie.pull_up(ctx, QUERY)
    await ctx.end_speech(jamie)


async def test_jamie_answers_each_turn_before_a_video():
    await agent.Jamie().on_user_turn_completed(None, turn("can you hear me"))


async def test_turns_without_jamie_stop_while_a_video_plays(monkeypatch, browser):
    jamie = agent.Jamie()
    await open_a_video(monkeypatch, jamie)
    with pytest.raises(agent.StopResponse):
        await jamie.on_user_turn_completed(None, turn("and then the shrimp hits"))


async def test_each_turn_needs_the_name_after_a_video_opens(monkeypatch, browser):
    jamie = agent.Jamie()
    await open_a_video(monkeypatch, jamie)
    await jamie.on_user_turn_completed(None, turn("OK Jamie, stop"))
    with pytest.raises(agent.StopResponse):
        await jamie.on_user_turn_completed(None, turn("what was that"))


async def test_control_video_sends_each_action_to_chrome(monkeypatch, browser):
    calls = []
    monkeypatch.setattr(agent, "chrome", lambda *a: calls.append(a) or "ok")
    jamie, ctx = agent.Jamie(), FakeContext()
    assert await jamie.control_video(ctx, "pause") == "No video is open."
    await open_a_video(monkeypatch, jamie)
    # Each action returns no result, and Jamie says one short line.
    assert await jamie.control_video(ctx, "pause") is None
    assert await jamie.control_video(ctx, "play") is None
    assert await jamie.control_video(ctx, "skip") is None  # 5 seconds by default.
    assert await jamie.control_video(ctx, "skip", -10) is None
    assert await jamie.control_video(ctx, "jump", 60) is None
    assert await jamie.control_video(ctx, "volume", 50) is None
    assert await jamie.comment(ctx, "What a goose!") is None
    assert await jamie.control_video(ctx, "close") is None
    assert [(c[0], c[3]) for c in calls] == [
        ("pause", 0),
        ("play", 0),
        ("skip", 5),
        ("skip", -10),
        ("jump", 60),
        ("volume", 50),
        ("comment", 0.0),
        ("close", 0),
    ]
    assert all(c[1] == "abc" for c in calls)
    assert calls[4][2] == 60  # The position after the jump, for the fallback.
    assert calls[6][4] == "What a goose!"
    assert len(ctx.lines) == 8
    assert ctx.lines[3] in agent.LINES["back"]
    # After the video closes, Jamie answers turns without his name again.
    await jamie.on_user_turn_completed(None, turn("what was that"))


def test_each_action_has_a_line():
    assert set(agent.Action.__args__) | {"back", "comment"} == set(agent.LINES)


async def test_a_chrome_problem_goes_to_the_brain(monkeypatch, browser):
    monkeypatch.setattr(agent, "chrome", lambda *a: "Chrome did not answer.")
    jamie, ctx = agent.Jamie(), FakeContext()
    await open_a_video(monkeypatch, jamie)
    with pytest.raises(agent.ToolError, match="Chrome did not answer"):
        await jamie.control_video(ctx, "pause")
    assert ctx.lines == []


async def test_a_failed_action_keeps_the_playback_position(monkeypatch, browser):
    jamie, ctx = agent.Jamie(), FakeContext()
    await open_a_video(monkeypatch, jamie)
    monkeypatch.setattr(agent, "chrome", lambda *a: "ok")
    await jamie.control_video(ctx, "jump", 60)
    before = (jamie._position, jamie._playing_since)
    monkeypatch.setattr(agent, "chrome", lambda *a: "Chrome did not answer.")
    for action, amount in [("pause", 0), ("skip", 30), ("restart", 0), ("close", 0)]:
        with pytest.raises(agent.ToolError):
            await jamie.control_video(ctx, action, amount)
    assert (jamie._position, jamie._playing_since) == before
    assert jamie._video_open  # The close failed, so the video is still open.


async def test_no_video_changes_no_position():
    jamie = agent.Jamie()
    assert await jamie.control_video(FakeContext(), "jump", 60) == "No video is open."
    assert (jamie._position, jamie._playing_since) == (0.0, None)


async def test_pause_then_play_keeps_the_position(monkeypatch, browser):
    jamie, ctx = agent.Jamie(), FakeContext()
    await open_a_video(monkeypatch, jamie)
    calls = []
    monkeypatch.setattr(agent, "chrome", lambda *a: calls.append(a) or "ok")
    await jamie.control_video(ctx, "jump", 60)
    await jamie.control_video(ctx, "pause")
    assert jamie._playing_since is None and 60 <= jamie._position < 61
    await jamie.control_video(ctx, "play")
    assert jamie._playing_since is not None
    assert [c[2] for c in calls] == [60, 60, 60]  # The fallback time for each.


def test_chrome_builds_the_command_for_each_action(monkeypatch):
    import chrome

    runs = []

    def run(command, **options):
        runs.append(command)
        return SimpleNamespace(stdout="blocked\n", stderr="")

    monkeypatch.setattr(chrome.sys, "platform", "darwin")
    monkeypatch.setattr(chrome.subprocess, "run", run)
    for action in (*agent.Action.__args__, "comment"):
        result = chrome.chrome(action, "abc", 7, 5, 'say "hi"')
        assert "Allow JavaScript" in result
    js = {command[3]: command[5] for command in runs}
    assert js["skip"] == "document.querySelector('video').currentTime += 5"
    assert '"say \\"hi\\""' in js["comment"]
    fallback = {command[3]: command[6] for command in runs}
    assert fallback["skip"].endswith("watch?v=abc&t=7s") and fallback["mute"] == ""
