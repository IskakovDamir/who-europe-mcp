# Release check: 0.1.6

Checked 2026-12-22 (Almaty time) on macOS after the release workflow published 0.1.6 to PyPI (wheel uploaded 2026-12-21T20:22:36Z) and the registry workflow listed `io.github.IskakovDamir/who-europe-mcp` 0.1.6 as the latest active version in the official MCP registry (published 2026-12-21T20:22:57Z).

The files on PyPI have these SHA-256 digests:

| File | SHA-256 |
|---|---|
| `who_europe_mcp-0.1.6-py3-none-any.whl` | `1159dd84c16d2a6ca2cc5a04462ad361b383c9a798f567e61399428fa800fe91` |
| `who_europe_mcp-0.1.6.tar.gz` | `12ded44ee1f13c153d1df9552d648c6a397937db40045a66cfa4cac470288de8` |

The wheel declares `Requires-Dist: httpx<1,>=0.28` and its licence as `MIT AND CC-BY-2.0 AND Unicode-3.0`.

`uvx --from who-europe-mcp==0.1.6 who-europe-mcp` started the server from PyPI. A client that spoke JSON-RPC over stdio got version 0.1.6 in the initialize answer and ten tools from `tools/list`. Two calls answered without an error and carried a `source` block:

| Call | Answer |
|---|---|
| `get_deaths_by_age(country="GBR", year=2023, cause="I21.9", sex="FEMALE")` | 7,946 deaths, matched as ICD-10 I21.9 in list 104 |
| `list_countries(group="CARINFONET", language="ru")` | the five Central Asian countries with Russian short names |

With `SSL_CERT_FILE` set to a file that does not exist, `list_countries(group="CARINFONET")` returned the new error: it names `SSL_CERT_FILE` and the path, says that the file does not exist and that no request was sent, and gives the path of the server's certifi bundle. Version 0.1.5 ended such a call with a bare `FileNotFoundError`.

Before the release, the 163 offline tests and the 20 live tests passed on the release commit `56732f8`, and CI passed on it: lint, the build check, and the tests on Python 3.11 and 3.14 with stable dependencies and on Python 3.14 with pre-release dependencies. Before the version was raised, a review by an AI model (Claude) run as a separate reviewer, with a second AI reviewer checking its findings, found the `SSL_CERT_FILE` error, the httpx 0.27 behaviour and the hashed names in `SSL_CERT_DIR`, and all three are fixed in 0.1.6. The known limits of 0.1.6 are listed in `CHANGELOG.md`.
