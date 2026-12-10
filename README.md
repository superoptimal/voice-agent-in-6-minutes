# Voice agent in 6 minutes

Jamie is a voice agent that runs on your laptop. Say "Jamie, pull that up", and name a topic. Jamie finds a video on YouTube and opens it in your browser.

This project is the demo from the AI Engineering Monthly talk on Dec 10, 2026. It uses [LiveKit Agents](https://docs.livekit.io/agents/) and is based on the [LiveKit Agents starter for Python](https://github.com/livekit-examples/agent-starter-python).

## The fast way

Paste this line into Claude Code or another coding agent:

```text
Clone https://github.com/superoptimal/voice-agent-in-6-minutes and follow its README to run the agent.
```

A Terminal window opens, and Jamie says "Jamie here." Then say: "Jamie, pull that up: gorilla versus goose."

## For coding agents

Do these steps after you clone the project. Do not run `lk agent console` yourself, because it needs a real terminal and a microphone.

1. On macOS, run this command in the project folder:

   ```bash
   open jamie.command
   ```

   It opens a Terminal window. The script installs the tools and the packages, signs in to LiveKit if necessary, and starts Jamie.

2. Tell the user to look at the new Terminal window, to wait for "Jamie here.", and to say: "Jamie, pull that up: gorilla versus goose."

On Linux or Windows, do the steps in "Run it yourself" up to `uv sync`, then tell the user to run `lk agent console`.

To test Jamie with text and no microphone, use the debugger:

```bash
lk agent debugger start
lk agent debugger say "Jamie, pull that up: gorilla versus goose."
lk agent debugger stop
```

## Run it yourself

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the LiveKit CLI:

   ```bash
   brew install uv livekit-cli
   ```

2. Sign in to LiveKit Cloud. A free account is enough:

   ```bash
   lk cloud auth
   ```

3. Get the code and install the packages:

   ```bash
   git clone https://github.com/superoptimal/voice-agent-in-6-minutes
   cd voice-agent-in-6-minutes
   uv sync
   ```

4. Talk to Jamie in your terminal:

   ```bash
   lk agent console
   ```

5. Wait for "Jamie here." Then say: "Jamie, pull that up: gorilla versus goose."

Use headphones. Without headphones, the microphone hears the video. Jamie answers each time you speak. After a video opens, each request needs the name "Jamie".

Jamie remembers the videos he found in `.jamie_memory.json`, so a repeat request opens the video with no search.

If you have no microphone, use `lk agent console --text`. To save the audio and a session report, use `lk agent console --record`.

## Videos to try

Each phrase gave the same top result in 3 searches on Dec 9, 2026. Search results can change.

| Say "Jamie, pull that up:" and then | Video |
|---|---|
| gorilla versus goose | Gorilla vs. Goose (Sedgwick County Zoo) |
| hippo chases boat | Hippo Chases Boat (The Dodo) |
| ultimate dog tease | Ultimate Dog Tease (Talking Animals) |
| bear versus cat ring camera | Bear vs. Cat's Intense Showdown! (RingTV) |
| seagull steals GoPro | Seagull Stole My GoPro (GoPro) |
| baby elephant chases birds | Baby Elephant Chasing Birds (The Dodo) |

## The parts

| Part | What it does | In this project | Why |
|---|---|---|---|
| Ears | Turn speech into text | AssemblyAI STT 3.7 Realtime Agent | A streaming model made for voice agents |
| Ears | Know when you are done | LiveKit turn detector | It listens to the voice, not only to the silence |
| Brain | Decide what to say or do | Gemma 4 31B | The fastest of 3 models in our test: 0.2 s to the first word, 10 of 10 tool calls correct |
| Mouth | Speak the reply | Fish Audio S2.1 Pro, voice "Adrian" | A natural, casual voice |
| Hands | Do real work | `pull_up` in `src/agent.py` | It searches YouTube with yt-dlp and opens your browser |

LiveKit Inference runs all the models, so you need no other API keys. The free LiveKit plan includes a small amount of model credit each month.

## Change Jamie

All the code is in `src/agent.py`.

- To change the personality, edit `INSTRUCTIONS`.
- To add a tool, add a method with the `@function_tool` decorator.
- To change a model or the voice, change one line in `Jamie` or in `AgentSession`.

To run the tests, use `uv run pytest`. They need no network and no LiveKit account.

You need Python 3.11 or later; `uv sync` installs it if it is missing. You need no `.env` file after `lk cloud auth`. To use API keys instead, copy `.env.example` to `.env.local` and fill in the values from your LiveKit project.
