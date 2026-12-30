# Copilot Instructions

This file provides guidance to GitHub Copilot when working with this repository.

For detailed documentation, see the [`.agents/`](../.agents/) directory:
- [Build and tooling](../.agents/build-and-tooling.md) - Build, test, lint
- [Architecture](../.agents/architecture.md) - Backend, layout, callbacks
- [Components](../.agents/components.md) - Component system, generation, resources
- [Boundaries](../.agents/boundaries.md) - Actions that belong to a human, checks before a pull request
- [Workflow](../.agents/workflow.md) - Issues, branches, CHANGELOG, pull requests
- [Pull request checklist](../.agents/pr-checklist.md) - Items to answer before you hand the work back
- [Code style](../.agents/code-style.md) - Formatting, generated code, comments, docstrings
- [Writing style](../.agents/writing-style.md) - Rules for prose

## Contribution Process

Read [AGENTS.md](../AGENTS.md) first. It states the rules that apply to every task.

## Project Overview

Dash is a Python framework for building reactive web-based data visualization applications. Built on Plotly.js, React, and Flask.

## Quick Reference

```bash
# Setup
pip install -e .[ci,dev,testing,celery,diskcache] && npm ci

# Build
npm run build                                    # Linux/Mac
npm run first-build                              # Windows (use Bash)
dash-update-components "dash-core-components"    # Single component

# Test
pytest tests/unit                                # Unit tests
pytest tests/integration                         # Integration tests
pytest -k test_name                              # Specific test

# Lint
npm run lint                                     # All linters
npm run private::format.black                    # Auto-format Python
```

## Key Files

- `dash/dash.py` - Main Dash app class, layout, callbacks, routing
- `dash/_callback.py` - `@callback` decorator and execution
- `dash/dependencies.py` - `Input`, `Output`, `State`, wildcards
- `dash/development/base_component.py` - Component base class, `to_plotly_json()`
- `dash/dash-renderer/` - TypeScript/React frontend
- `components/` - Component packages (dcc, html, table)
