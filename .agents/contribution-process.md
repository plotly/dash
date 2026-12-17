<!--
Keep this file identical in every repository that uses the plotly/repo-triage actions.
If you change this file, make the same change in each of those repositories.
Put rules for one repository in the other documents of its agent guide, not here.
-->

# Contribution process

This repository enforces an issue-first contribution process with four workflows from [plotly/repo-triage](https://github.com/plotly/repo-triage). This document states what each workflow checks and what an agent must do to pass the check.

The day counts below are the defaults of the actions. The files in `.github/workflows/` hold the values that this repository uses.

Each workflow posts a comment when it closes an item, posts a warning, or removes an assignee or a label. The comment gives the reason and the next step. Read the comment before you do anything else on that item.

## Labels with tooling

Only these labels have automation behind them:

| Label | Meaning |
|---|---|
| `ready-for-pr` | A maintainer approved the issue for a pull request |
| `needs-info` | The issue waits for information from its author |
| `stale` | A pull request waits for its author after a maintainer review |
| The labels of the issue forms | The issue came from an issue form |

Read no status into any other label. Nobody maintains the rest of the label set, so a `status:` or `type:` label can be years out of date. Judge the state of an issue from the conversation instead.

Only a maintainer adds `ready-for-pr`. A comment, a reaction, or agreement from other users is not approval.

## File an issue

`check-issue-template.yml` closes a new issue that has no label from an issue form.

- File each issue through a form in `.github/ISSUE_TEMPLATE/`. Never write a free-form issue.
- File the issue through the form on GitHub. For a user without write access, `gh issue create` and the API drop the labels of the form, and the workflow closes the issue.
- If you cannot use the form, give the human the text for each field. Let the human submit the form.

## Answer a `needs-info` issue

`close-stale-issues.yml` closes a `needs-info` issue after 21 days without a reply from the issue author.

- A reply is a comment from the author of the issue after the label. A reaction or an edit to the issue is not a reply.
- If an issue of your human has the `needs-info` label, tell your human

## Before you open a pull request

`check-pr-linked-issue.yml` closes a pull request unless one linked issue passes all of these tests:

1. The pull request body links the issue with a closing keyword, for example `Closes #1234`. The workflow finds the issue only through this link.
2. The issue is in this repository, and it is open
3. The issue has the `ready-for-pr` label
4. The issue has no assignee, or the author of the pull request is an assignee

Follow these rules:

- If no issue covers the change, open an issue and stop there
- If the issue has no `ready-for-pr` label, stop at the issue
- If the issue has assignees and your human is not one of them, stop
- Open the pull request from the account of your human. The workflow compares the assignees with the author of the pull request.
- To reserve an unassigned issue, tell your human to ask for the issue in a comment

The maintainers usually do maintenance work themselves, and they rarely add `ready-for-pr` to a chore issue. For a chore, file the issue, state what you would change and why, and hand the issue to the maintainers.

The check runs again after each edit to an open pull request. Keep the closing keyword in the body. If the workflow closes a pull request, fix the problem. Then tell your human to ask a maintainer to reopen the pull request.

## Keep an assignment

`close-stale-issues.yml` removes an assignee after 30 days without a linked pull request from that assignee. An open linked pull request from the assignee keeps the assignment.

If your human can no longer work on an issue, tell your human to say so in the issue.

## Respond to a review

After a maintainer review that requests changes or leaves comments, the author of the pull request must respond. A response is a comment or a review from the author. A reply in a review thread counts. A push or a reaction does not count.

`close-stale-prs.yml` waits 14 days for a response, then posts a warning and adds the `stale` label. After 14 more days without a response, the workflow closes the pull request.

Answer review feedback with a commit. Then tell your human that the review needs a response from the account of the pull request author.
