# CLAUDE.md

Guidance for Claude Code (claude.ai/code) working in this repo.

## Project Overview

Dash is a Python framework for building reactive web-based data visualization applications. Built on Plotly.js, React, and Flask.

## Docs

The table in `AGENTS.md` lists the docs in `.agents/` and says when to read each one. Open the one that covers what you're touching, don't read them all up front.

To find code, grep. Don't rely on a hand-kept file map, it goes stale.

## Contribution process

`AGENTS.md` states the rules that apply to every task:

@AGENTS.md

## Branches

Fixes and chores target `dev`, features target `next`. See "Which branch to target" in `CONTRIBUTING.md`.

## Writing Style

Follow `.agents/writing-style.md` for comments, docstrings, commit messages, PR descriptions, and CHANGELOG entries. For comments in code, also follow "Comments" in `.agents/code-style.md`.

## Quality Gate

Before you say a change works:

1. **Prove it in a running app.** Write a small repro app in the scratchpad and drive it headless with `dash_duo` (a throwaway pytest test is the practical way, see `.agents/testing.md`). Watch the real behavior. "The code looks right" is not done.
2. **Leave a test behind.** Any behavior change or fix needs a test that stays in the tree: an integration/acceptance test under `tests/integration/`, or a renderer test for frontend-only work. It should fail before your change and pass after. Never run the whole integration suite at once, always a specific file or `-k`.
3. **Second-model review.** Before handing back, launch a review subagent on a different model (the Agent tool takes a `model` override, e.g. Sonnet when you're on Opus) to check the diff for correctness and cases you missed. Fold in what holds up. A fresh model catches what the author misses.
