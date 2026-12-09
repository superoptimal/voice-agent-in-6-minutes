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
    """A RunContext where the test decides when Jamie stops speaking."""

    def __init__(self):
        self.done_speaking = asyncio.Event()
        self.speech_handle = SimpleNamespace(wait_for_playout=self.done_speaking.wait)


@pytest.fixture
def browser(monkeypatch):
    opener = MagicMock()
    monkeypatch.setattr(agent.webbrowser, "open", opener)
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


async def test_pull_up_opens_the_video_once_after_jamie_speaks(monkeypatch, browser):
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Mantis Shrimp | Nat Geo"}])
    jamie, ctx = agent.Jamie(), FakeContext()
    assert await jamie.pull_up(ctx, QUERY) == "Opening: Mantis Shrimp"
    await asyncio.sleep(0.05)
    browser.assert_not_called()  # Jamie still speaks.
    # A second call while the first video waits opens nothing more.
    assert "already" in await jamie.pull_up(FakeContext(), "other")
    ctx.done_speaking.set()
    await jamie._opener
    browser.assert_called_once_with("https://www.youtube.com/watch?v=abc")


@pytest.mark.parametrize("query", ["", "   "])
async def test_pull_up_with_empty_query_opens_nothing(browser, query):
    jamie = agent.Jamie()
    assert "Ask the host" in await jamie.pull_up(FakeContext(), query)
    assert jamie._opener is None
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
        assert await jamie.pull_up(ctx, QUERY) == f"Opening: {QUERY}"
        ctx.done_speaking.set()
        await jamie._opener
        browser.assert_called_once_with(RESULTS_URL)
    finally:
        release.set()  # Let the slow search thread end.


async def open_a_video(monkeypatch, jamie):
    fake_youtube(monkeypatch, [{"id": "abc", "title": "Mantis Shrimp"}])
    ctx = FakeContext()
    ctx.done_speaking.set()
    await jamie.pull_up(ctx, QUERY)
    await jamie._opener


async def test_turns_pass_before_any_video():
    await agent.Jamie().on_user_turn_completed(None, turn("what is up"))


async def test_turns_without_jamie_stop_while_a_video_plays(monkeypatch, browser):
    jamie = agent.Jamie()
    await open_a_video(monkeypatch, jamie)
    with pytest.raises(agent.StopResponse):
        await jamie.on_user_turn_completed(None, turn("and then the shrimp hits"))


async def test_saying_jamie_ends_the_quiet_window(monkeypatch, browser):
    jamie = agent.Jamie()
    await open_a_video(monkeypatch, jamie)
    await jamie.on_user_turn_completed(None, turn("OK Jamie, stop"))
    await jamie.on_user_turn_completed(None, turn("what was that"))
