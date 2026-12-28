#!/bin/bash
# Set up the Python environment and make the skill available to Claude Code from any folder.
# Usage: ./install.sh
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
mkdir -p "$HOME/.claude/skills"
ln -sfn "$(pwd)/.claude/skills/paper-screen" "$HOME/.claude/skills/paper-screen"
echo "Installed. Open Claude Code in this folder (cd $(pwd) && claude) and type /paper-screen."
echo "For the automatic fetch, connect Claude in Chrome (the browser extension) or Claude's computer use first."
