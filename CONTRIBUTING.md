# Contributing to who-europe-mcp

Reports and pull requests are welcome. This file says what helps most and how to work on the code.

## Reporting a problem

Open an issue at https://github.com/IskakovDamir/who-europe-mcp/issues. The most useful report is a number that differs from what WHO publishes: give the tool, the arguments, the answer you got, the value you expected and where that value can be seen (for example the WHO/Europe gateway page of the indicator, or the row of the WHO Mortality Database file). For any other problem, include the version (`pip show who-europe-mcp`), your Python version and the full error text.

## Proposing a change

For a new tool or a change in what an existing tool returns, open an issue first and describe the question an agent or a person cannot answer today. Small fixes can go straight to a pull request.

## Working on the code

```bash
git clone https://github.com/IskakovDamir/who-europe-mcp
cd who-europe-mcp
uv venv && uv pip install -e ".[test]"
uv run pytest
uvx ruff check . && uvx ruff format --check .
```

The offline tests run on fixtures and need no network; a test that reaches for the network fails at once. The raw files in the tests are synthetic and built with `tests/synthetic.py`. `uv run pytest --live` also calls the real WHO services and downloads the raw files of the WHO Mortality Database, and a weekly workflow runs the same live tests. Set `WHO_EUROPE_MCP_CACHE_DIR` to keep downloads and caches in a folder of your choice.

## What every change has to keep

- Numbers are returned as WHO publishes them. Where two WHO sources cover the same quantity, the tests check that they agree.
- WHO's files and tables are downloaded to the user's machine and are never shipped with the package.
- Every tool has type hints, and every answer carries a `source` block that names the source, the retrieval time and the caveats the source attaches to its data.
- When the source holds the data under another code or in another file, a tool refuses and says what to ask for. A count of 0 is returned only when the source holds no deaths for the request.
- A bug fix comes with an offline test on synthetic fixtures that fails without the fix. Where a real number is involved, a live test (marked `live`) checks the real value as well.
- A statement about WHO's documentation is checked against the documentation itself; the live tests look for the quoted sentences in the PDF that WHO serves.
- No data files are added to the package. Fixtures stay small and their origin is described next to them.

## Commits and releases

Commit messages follow Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `refactor:`), one logical change per commit. Every user-visible change gets a line in `CHANGELOG.md`. Versions follow semantic versioning, and releases are published to PyPI by the maintainer through the release workflow.

## Licence

The code is under the MIT licence, and contributions are accepted under the same licence.
