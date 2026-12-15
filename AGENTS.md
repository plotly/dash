# Agent guide for Dash

Read this file first. It states the rules that apply to every task in this repository. The `.agents/` folder holds the detail.

This guide is for coding agents. Human contributors must read [CONTRIBUTING.md](CONTRIBUTING.md) and the [pull request template](.github/pull_request_template.md) instead.

## The short version

1. Work from an issue. If no issue covers the change, open one and stop there. Open a PR only for an issue with the `ready-for-pr` label. The issue must have no assignee, or list your human's GitHub username as an assignee.
2. A human reviews the code before it reaches a pull request. If you cannot see the app in a browser, do not open a pull request for a visible change.
3. You can write the opening post of an issue or a pull request. A human writes every comment and reply after that post, so never post a comment. If you post any text without a human involved, put the bird emoji (🐦) in it.
4. Backwards compatibility and API consistency come first. Reuse an existing argument name, prop name, or value before you invent one.
5. Never edit the generated code under `dash/dcc/`, `dash/html/`, `dash/dash_table/`, or `dash/deps/`. Change the component source under `components/`, and rebuild with `dash-update-components`.
6. Support every Python version in `python_requires` in `setup.py`. Extend existing logic instead of adding a new helper.
7. Open a fix or a chore against `dev`, and a feature against `next`. Add a `CHANGELOG.md` entry for every change that users can see.
8. Run `black` on every Python file that you add or change
9. Write prose in Simplified Technical English. Cap instruction sentences at 20 words.
10. Prove a change in a running app with `dash_duo`, and leave a test that fails before the change. Run one test file or a `-k` selection, never the whole integration suite.
11. Report what you actually ran. Never state that a test passed if you did not run it.
12. Walk [.agents/pr-checklist.md](.agents/pr-checklist.md) before you hand the work back, and answer every item

## Documents

| Document | Read it when |
|---|---|
| [.agents/boundaries.md](.agents/boundaries.md) | At the start of every task, and before any command that changes state outside the working tree. |
| [.agents/contribution-process.md](.agents/contribution-process.md) | You file an issue, check whether an issue is ready for a PR, or a workflow comments on your issue or PR. |
| [.agents/workflow.md](.agents/workflow.md) | You plan a branch, a commit, a CHANGELOG entry, or a pull request body. |
| [.agents/code-style.md](.agents/code-style.md) | You edit any file under `dash/`, `components/`, or `tests/`. |
| [.agents/architecture.md](.agents/architecture.md) | You need to find the right file, or you touch callbacks, pages, backends, or stores. |
| [.agents/renderer.md](.agents/renderer.md) | You touch `dash/dash-renderer/`. |
| [.agents/components.md](.agents/components.md) | You touch a component, component generation, or the resource system. |
| [.agents/testing.md](.agents/testing.md) | You add behavior, fix a bug, or change a test. |
| [.agents/build-and-tooling.md](.agents/build-and-tooling.md) | You need an environment, a build, a test command, or a linter. |
| [.agents/performance.md](.agents/performance.md) | You touch a hot path in the renderer, or run the benchmarks. |
| [.agents/troubleshooting.md](.agents/troubleshooting.md) | A build, a test, or an app fails in a way that you do not understand. |
| [.agents/writing-style.md](.agents/writing-style.md) | You write a comment, a docstring, a CHANGELOG entry, a commit message, or a PR body. |
| [.agents/pr-checklist.md](.agents/pr-checklist.md) | You believe the task is done. |

## When the rules conflict

`CONTRIBUTING.md` and the pull request template hold the authority on process. This folder adds agent-specific rules on top of them. If a detail disagrees, follow the repository document and tell the human about the conflict.

One exception outranks that rule: where a document in `.agents/` restricts what an agent can do, the restriction wins. The repository documents address a human contributor who can look at an app in a browser, judge a visual change, and answer in a review thread. Follow the restriction and hand the step to a human.
