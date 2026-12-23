#!/bin/bash
set -e

# uv
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# pnpm via corepack (bundled with Node)
if ! command -v pnpm >/dev/null; then
  if ! command -v corepack >/dev/null; then
    npm install --global corepack@0.34.0
  fi
  corepack enable
  corepack prepare pnpm@10.11.0 --activate
fi

cd /workspaces/chess-coach/backend && uv sync --extra maia
uv run --extra maia maia3-cache --model maia3-5m --revision b6559de2398d7140b985f28fd2c19fb5e47ddabe
cd /workspaces/chess-coach/frontend && pnpm install
