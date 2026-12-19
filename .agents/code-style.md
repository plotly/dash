# Code style

black owns the formatting of Python code, and prettier owns the formatting of the renderer and component code. This document covers the judgment calls that the formatters and linters cannot make.

## Formatting

`requirements/ci.txt` pins the versions of black, flake8, and pylint. Use those versions, because a different version can format or flag the same code differently.

Run black on every Python file that you add or change:

```bash
black <path>
```

The `lint-unit` CI job runs `npm run lint`, and fails on any finding. That command runs black, flake8, and pylint on `dash/` and `tests/`, and eslint and prettier on `dash/dash-renderer/`. Other CI jobs and the husky pre-commit hook lint the packages under `components/`. Fix every finding in a line that you wrote.

For a file under `dash/dash-renderer/` or `components/`, run `npm run format` in that package, if the package defines it. [build-and-tooling.md](build-and-tooling.md) lists each command.

## Python versions

Write code that runs on the oldest Python version in `python_requires` in `setup.py`. Do not use a feature from a newer version, such as `typing.Self` on Python 3.10.

Use f-strings in the lines that you add. Do not convert the rest of the file. A pull request that modernizes a whole file hides the real change from the reviewer.

## Generated code

Never edit a file under `dash/dcc/`, `dash/html/`, `dash/dash_table/`, or `dash/deps/`. The build writes them, and git ignores them. Make the change in the component source under `components/`, then rebuild with `dash-update-components`.

The Python class and the docstring of a component come from the props of its React component. To change a prop, its type, or its documentation, edit the React source.

## Extend what exists

Update the existing function instead of adding a helper beside it. A new helper that overlaps an old one leaves the reader with two ways to do one thing, and the old one keeps its callers.

Before you write a helper, search for the behavior:

- `dash/_utils.py` for the general helpers, such as `to_json`, `stringify_id`, and `create_callback_id`
- `dash/_callback.py` and `dash/_callback_context.py` for callback registration and the callback context
- `dash/dash-renderer/src/utils/` and `dash/dash-renderer/src/actions/` for the renderer helpers

The same rule applies to types. Reuse a type from `dash/dash-renderer/src/types/` instead of declaring a similar one.

## Do not rename for taste

Keep the diff focused on behavior. Rename an identifier only when the change makes the old name actively wrong. A rename spreads the diff across files and blocks `git blame`.

Do not abbreviate words that the codebase spells out. Write `component`, not `comp`.

## Comments

- Do not rewrite a comment when the replacement means the same thing. Leave the author's phrasing alone.
- Delete a comment that restates the code. `# set the layout` above `app.layout = layout` is noise.
- Code must be self-documenting where possible
- An inline comment gives the reason for the code, not a translation of it
- A docstring is a contract: what the unit does, what the caller supplies, what it returns, and how it fails. See [writing-style.md](writing-style.md).
- Default to no comment. A comment must earn its place for a future maintainer reading the code cold. It must explain *why* something non-obvious is there, never how it was discovered. Naming the specific call site, flag, or test that motivated a defensive line is noise.

## Docstrings

Use reST fields, such as the `:param name:` fields in `dash/_callback.py`. Write the text by the rules in [writing-style.md](writing-style.md). This example function does not exist in the repository:

```python
def clamp_interval(interval, minimum):
    """
    Limit the polling interval of a background callback.

    :param interval: Requested interval, in milliseconds
    :param minimum: Smallest permitted interval, in milliseconds
    :return: The larger of the two values
    """
```

## TypeScript

The renderer moves toward TypeScript. Prefer `.ts` or `.tsx` for a new file under `dash/dash-renderer/src/`. Do not run a bulk migration of existing `.js` files as part of another change.

Put `import type` on its own line:

```ts
import {path} from 'ramda';
import type {ICallback} from '../types/callbacks';
```

## Markdown

- Default to writing long sentences without line breaks. Only add line breaks for long lines if the surrounding text uses them.

## Efficiency beats cleverness

The renderer walks the whole layout when it loads and on every callback that returns children. A layout can carry thousands of components, so the code that runs per component pays for every abstraction. [performance.md](performance.md) lists the hot paths that the benchmarks found.

- Use a plain `for` loop in a per-component path. A chain of ramda functions allocates an array per step and walks the data once per step.
- Hoist the invariant work out of the loop: property lookups, closures, and regular expressions
- Walk the data once. A short expression that hides a second pass, or an O(n²) scan, costs more than ten plain lines that scan once.
- Never reach for a clever construct to save a line in a hot path. The reviewer must see the cost of the code from the shape of the code.

Outside the hot paths, clarity wins. Callback registration and app setup run once per app, so write them for the reader.
