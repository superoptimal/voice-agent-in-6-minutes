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

1. On macOS, make sure that `uv` and `lk` are installed. If one is missing, the script installs it with [Homebrew](https://brew.sh). If Homebrew is also missing, tell the user to install it first.

   ```bash
   command -v uv lk brew
   ```

2. Run this command in the project folder:

   ```bash
   open jamie.command
   ```

   It opens a Terminal window. The script installs the tools and the packages, signs in to LiveKit if necessary, and starts Jamie.

3. Tell the user to look at the new Terminal window. You cannot see that window, so the user must tell you if it shows an error. On the first run, the user must do these things:
   - Sign in to LiveKit Cloud in the browser page that opens. A free account is enough.
   - Click Allow when macOS asks for the microphone, and when it asks to control Google Chrome.

4. Tell the user to wait for "Jamie here.", and then to say: "Jamie, pull that up: gorilla versus goose."

On Linux or Windows, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the [LiveKit CLI](https://docs.livekit.io/home/cli/), and run `uv sync` in the project folder. Then tell the user to run `lk cloud auth` and `lk agent console`.

To test Jamie with text and no microphone, use the debugger:

```bash
lk agent debugger start
lk agent debugger say "Jamie, pull that up: gorilla versus goose."
lk agent debugger stop
```

## Run it yourself

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the LiveKit CLI. On a Mac with [Homebrew](https://brew.sh):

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

## What you can say

| Say | Jamie's tool | What it does |
|---|---|---|
| "Jamie, pull up that video of the gorilla." | `pull_up` | Finds the video. Jamie says the title, then the video plays in your browser |
| "Jamie, pause the video." | `control_video` pause | Pauses the video |
| "Jamie, keep going." | `control_video` play | Plays the video again |
| "Jamie, skip ahead." or "Jamie, skip 30 seconds." | `control_video` skip | Skips 5 seconds, or the number you say |
| "Jamie, go back a bit." | `control_video` skip | Goes back 5 seconds |
| "Jamie, go to one minute." | `control_video` jump | Goes to that position |
| "Jamie, start it again." | `control_video` restart | Plays the video from the start |
| "Jamie, mute it." or "Jamie, half volume." | `control_video` mute, unmute, volume | Changes the sound |
| "Jamie, double speed." | `control_video` speed | Changes the speed |
| "Jamie, make it big." | `control_video` fullscreen | Shows the large view |
| "Jamie, turn on subtitles." | `control_video` captions | Shows the captions |
| "Jamie, type a comment: this goose has no fear." | `comment` | Types the comment. Jamie does not post it: you do |
| "Jamie, put that down." or "Jamie, turn it off." | `control_video` close | Closes the tab of the video |

The video controls work on a Mac with Google Chrome as the default browser. The first time, macOS asks if your terminal can control Google Chrome. Click Allow.

Turn on this setting in Chrome: View > Developer > Allow JavaScript from Apple Events. With the setting off, only these actions work: pause shows a "paused" page, play, skip, jump and restart load the video again at the correct time, and close closes the tab. For the comment, sign in to YouTube first.

If an action fails, Jamie tells you the problem in one sentence.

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
| Mouth | Speak the reply | Fish Audio S2.1 Pro, voice "Jordan", expressive mode | A lively voice. The brain adds emotion marks to each reply |
| Hands | Do real work | 3 tools in `src/agent.py` | They search YouTube with yt-dlp, open your browser and control the video |

LiveKit Inference runs all the models, so you need no other API keys. The free LiveKit plan includes a small amount of model credit each month.

## Change Jamie

The agent is in `src/agent.py`. The control of Chrome is in `src/chrome.py`.

- To change the personality, edit `INSTRUCTIONS`.
- To add a tool, add a method with the `@function_tool` decorator.
- `src/timings.py` measures each stage of a turn (ears, brain, hands, mouth) in milliseconds and sends the times to the room on the text stream `jamie.timings`.
- To change a model or the voice, change one line in `Jamie` or in `AgentSession`.

To run the tests, use `uv run pytest`. They need no network and no LiveKit account.

You need Python 3.11 or later; `uv sync` installs it if it is missing. You need no `.env` file after `lk cloud auth`. To use API keys instead, copy `.env.example` to `.env.local` and fill in the values from your LiveKit project.
