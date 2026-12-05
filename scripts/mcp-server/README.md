# MADLAB public demo template MCP

`get_public_demo_template_coverage` reads the same synthetic templates as
the [MADLAB landing page](https://madlab.quest/). It returns a total and a
summary by category with template counts, task ranges and relative lead-day
ranges. This describes the public demo catalogue independently of scheduled
events or workspace projects.

Set up the isolated environment from the repository root with Python 3.11 and
[`uv`](https://docs.astral.sh/uv/).

```sh
uv sync --locked --project scripts/mcp-server --python 3.11
uv run --offline --locked --project scripts/mcp-server python scripts/mcp-server/server.py
```

Use absolute paths to the project directory and `server.py` when configuring
an MCP client. The local stdio tool takes an empty object and makes one bounded
anonymous request to `https://madlab.quest/api/demo-projects`. The `uv --offline`
flag keeps the dependency launcher offline. The tool itself reads the public route.

```sh
uv run --offline --locked --project scripts/mcp-server python -m unittest discover -s scripts/mcp-server
```
