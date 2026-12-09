# Release check: 0.1.4

Checked 2026-12-09 on macOS after the release workflow published 0.1.4 to PyPI (wheel uploaded 2026-12-09T19:09:24Z) and the registry workflow listed `io.github.IskakovDamir/who-europe-mcp` 0.1.4 as the latest active version in the official MCP registry.

`uvx --refresh --from who-europe-mcp==0.1.4 who-europe-mcp` started the server from PyPI (it reports version 0.1.4 in its initialize answer), and an MCP client called each of the nine tools in one session with the arguments of the 0.1.0 release check. Every call answered without an error and carried a top-level `source` block. The first attempt, seconds after the upload, closed its connection before PyPI's index served the new version; the attempts after that succeeded.

Three of the corrected cases, called from the PyPI package:

| Call | 0.1.3 | 0.1.4 |
|---|---|---|
| `get_deaths_by_age(country="PRT", year=2004)` | 0 | 102,371, equal to `HFAMDB_98` |
| `get_deaths_by_age(country="FIN", year=2020, cause="U07")` | 558 | 558; `U07.1-U07.2` returned 0 in 0.1.3 and is now refused with the advice to ask for `U07` |
| `get_deaths_by_age(country="TKM", year=1999, cause="I00-I69")` | 12,478 | 12,478 (a version of this fix that was never released gave 12,755) |

The 103 offline tests and the 16 live tests passed on the same code before the release. The known limits of 0.1.4 are listed in `CHANGELOG.md`.
