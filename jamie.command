#!/bin/sh
# Start Jamie. Double-click this file on a Mac, or run: open jamie.command
cd "$(dirname "$0")" || exit 1
export LK_NO_SKILLS_PROMPT=1

if ! command -v uv >/dev/null || ! command -v lk >/dev/null; then
  if ! command -v brew >/dev/null; then
    echo "Jamie needs Homebrew to install uv and the LiveKit CLI."
    echo "Install Homebrew from https://brew.sh, then open jamie.command again."
    exit 1
  fi
  echo "Installing uv and the LiveKit CLI..."
  brew install uv livekit-cli || exit 1
fi
if ! lk project list >/dev/null 2>&1; then
  echo "Sign in to LiveKit Cloud. A free account is enough."
  lk cloud auth || exit 1
fi
uv sync --quiet || exit 1
# Jamie pauses and closes the video in Google Chrome. macOS asks one time
# if this terminal can control Chrome. Click Allow.
osascript -e 'tell application "Google Chrome" to count windows' >/dev/null 2>&1
clear
echo "Jamie starts. Wait for \"Jamie here.\", then say:"
echo "  Jamie, pull that up: gorilla versus goose."
echo "Then try: Jamie, pause the video. Jamie, skip ahead. Jamie, put that down."
echo "Use headphones. Stop with Ctrl + C."
echo
exec lk agent console
