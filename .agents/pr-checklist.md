# Pull request checklist

Walk this list before you hand the work back. Answer each item with evidence, not with an assumption.

- [ ] Every item in "Before you open a pull request" in [boundaries.md](./boundaries.md) holds
- [ ] The branch targets `dev` or `next`, as "Branches" in [workflow.md](./workflow.md) describes
- [ ] The diff covers the requested task and nothing else
- [ ] The change extends existing logic. No new helper duplicates an old one.
- [ ] Backwards compatibility holds, or the pull request argues that the old behavior was wrong
- [ ] A test under `tests/unit/` or `tests/integration/`, or a renderer test for frontend-only work, covers the change. The test fails before the change and passes after it.
- [ ] You ran the affected test files, or a `-k` selection, and you can paste the output. You did not run the whole integration suite at once.
- [ ] The linters in [build-and-tooling.md](./build-and-tooling.md) report no finding in a line that you wrote
- [ ] The CHANGELOG entry follows "CHANGELOG" in [workflow.md](./workflow.md), and you said which entry needs its pull request number
- [ ] The pull request body links the issue with a closing keyword and names the tests
- [ ] You ran no force push, no merge, and no command that rewrites history
- [ ] You posted no review and no comment, and you drafted none for the human to post
- [ ] Every action from the "Ask before these" list in [boundaries.md](./boundaries.md) got explicit permission
- [ ] Your report states what ran, what failed, and what you skipped
