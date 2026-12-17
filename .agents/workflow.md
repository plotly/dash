# Workflow

The process rules live in [CONTRIBUTING.md](../CONTRIBUTING.md) and the [pull request template](../.github/pull_request_template.md). The workflows that enforce them are in [contribution-process.md](./contribution-process.md). This document states the parts an agent gets wrong most often.

## Issues

Search before you file. A duplicate costs a maintainer the time to find the original, and a closed issue often records the reason the project declined the idea. Search the closed issues too, and the pull requests, because an open one may already carry the fix.

```bash
gh issue list --state all --search "<keywords>"
gh pr list --state all --search "<keywords>"
```

File through the forms in [.github/ISSUE_TEMPLATE/](../.github/ISSUE_TEMPLATE/). Read the form that fits the work and follow it. Each form names the fields the maintainers expect and applies its own label. [contribution-process.md](./contribution-process.md) says how to file the form so that the issue keeps its label. If you post the issue without a human involved, write the bird emoji (🐦) in the body.

Not every report belongs in an issue. A usage question goes to the [community forum](https://community.plotly.com/c/dash). The source of the pages on dash.plotly.com is not in this repository, so a wrong page gets an issue from the Documentation form, and the maintainers fix the page.

## Before you write code

1. Find the issue that the change addresses. Never open a pull request without one. If no issue covers the change, open an issue that describes the use case and stop there. A pull request without an issue skips the discussion step that decides whether the project wants the change at all.
2. Check the issue labels and assignees against "Before you open a pull request" in [contribution-process.md](./contribution-process.md). If one test fails, stop at the issue. If your human must ask for the issue in a comment, do not write the comment for them.
3. Read no status into an issue label that "Labels with tooling" in [contribution-process.md](./contribution-process.md) does not list. Judge the state of an issue from the conversation instead.
4. Read the issue and decide the category: bug fix, feature, documentation, or maintenance. The category picks the target branch and the CHANGELOG section.
5. For a bug report, reproduce the failure on `dev` before you write a fix. A report can predate the fix, name the wrong cause, or rest on an old version. Read the whole thread too, because a later comment can change or withdraw the request. If the failure does not reproduce, say so and stop.
6. For a new public argument, function, or component prop, read the plan that the maintainers approved in the issue, and follow that plan. The `ready-for-pr` label marks the approval. A reaction is not approval, and neither is agreement among people who do not maintain the library.

## Learn from recent pull requests

Read the last few merged pull requests from maintainers before you write your own. They show the current shape of a good change: the size of the diff, the test that comes with it, the wording of the CHANGELOG entry, and the length of the description.

```bash
gh pr list --state merged --limit 5 --json number,title,author,baseRefName,url
```

## Branches

Never work on `dev`, `next`, or `master`. Confirm the current branch before you edit.

```bash
git rev-parse --abbrev-ref HEAD
```

Pick the target branch with "Which branch to target" in [CONTRIBUTING.md](../CONTRIBUTING.md), and branch from it:

- A fix, a chore, a dependency bump, or a docs change targets `dev`
- A feature, a new API, a deprecation, or a breaking change targets `next`
- If in doubt, target `next`

A pull request into `dev` that adds an `### Added` entry to the CHANGELOG fails the "No features on dev" check.

## Commits

Write the subject in the imperative. Explain the reason in the body, not the mechanics of the diff. The diff already shows the mechanics. Follow [writing-style.md](./writing-style.md).

Stage a lock file or a file in `requirements/` only when the dependencies change. Never stage the build output in `dash/dcc/`, `dash/html/`, `dash/dash_table/`, or `dash/deps/`.

## CHANGELOG

Add an entry to [CHANGELOG.md](../CHANGELOG.md) for each change that users can see. A change to CI or to tests only needs no entry.

- Put the entry under `## [UNRELEASED]`, in the `### Added`, `### Changed`, `### Fixed`, or `### Removed` section, or in another section that the last release uses. Add the section if it does not exist yet.
- Start the entry with the link to the pull request: `- [#1234](https://github.com/plotly/dash/pull/1234)`
- Then name the public function, argument, or prop, and state the change in user terms
- End with the issue link, for example `Fixes [#1233](https://github.com/plotly/dash/issues/1233).`
- Copy the format of the entries in the last release section

You cannot know the pull request number before the pull request exists. Write the entry with a clear placeholder, then fix the number in the first commit after the pull request opens. If a human opens the pull request for you, tell them which entry needs the number.

## Pull request body

The body is the only text you write in the pull request. A human writes every comment and reply after it.

Use the sections of the [pull request template](../.github/pull_request_template.md). Include these:

- one or two sentences on what the change does and why
- a closing keyword for the issue, for example `Closes #1234`. The check workflow finds the issue only through this link.
- the reason the change is correct, for a bug fix
- a brief list of the changes
- the steps to test the change, and the test files that cover it
- screenshots or a video from before and after the change, for any visual change
- an answer to every item in the Checklist section
- the bird emoji (🐦), if you post without a human involved

Keep the body succinct. A reviewer reads the description to decide where to look in the diff. Cut every sentence that does not help that decision.

## After the pull request opens

- Do not force push. Force pushes hide the update history from reviewers. To pick up changes to the target branch, merge it. Do not rebase.
- Select "Allow edits from maintainers" on a fork pull request
- Push follow-up work as new commits
- Answer review feedback with a commit, not with a comment. The thread belongs to the humans. See [boundaries.md](./boundaries.md).
- After the commit, tell the human that the review needs a reply from them. Do not write the reply for them. A push alone does not count as a response, so the stale workflow can close the pull request. See "Respond to a review" in [contribution-process.md](./contribution-process.md).
