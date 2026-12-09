# who-europe-mcp

<!-- mcp-name: io.github.IskakovDamir/who-europe-mcp -->

An MCP server that gives AI agents two WHO mortality sources and a years-of-life-lost calculator:

- the WHO/Europe Data Warehouse API (European Health for All database, European mortality database and 20 other data sets for the 53 countries of the WHO European Region);
- the raw files of the WHO Mortality Database, which hold registered deaths by cause, sex and five-year age group, the detail that years of life lost need and that the WHO/Europe API does not publish;
- a years-of-life-lost (YLL) calculator that values those deaths with a cited reference life table.

The server was built with Central Asia in mind (Kazakhstan, Kyrgyzstan, Tajikistan, Turkmenistan and Uzbekistan), and it works for every country in the WHO European Region. It calls WHO directly, needs no API key, and every response carries a `source` block with the data set, the request URL, the data version, the retrieval time, the citation and the conditions of use.

Status: the package is on [PyPI](https://pypi.org/project/who-europe-mcp/) (first released 2026-12-08). The project is young; please report problems as GitHub issues.

## Install

With [uv](https://docs.astral.sh/uv/), no separate install step is needed:

```bash
uvx who-europe-mcp
```

With pip, in a virtual environment with Python 3.11 or newer:

```bash
pip install who-europe-mcp
who-europe-mcp
```

The server speaks MCP over stdio by default. `who-europe-mcp --transport streamable-http --port 8000` serves it over HTTP on 127.0.0.1 instead.

## Connect it to a client

Claude Desktop: add this to `claude_desktop_config.json` (Settings, Developer, Edit Config) and restart the app.

```json
{
  "mcpServers": {
    "who-europe": {
      "command": "uvx",
      "args": ["who-europe-mcp"]
    }
  }
}
```

Claude Code:

```bash
claude mcp add who-europe -- uvx who-europe-mcp
```

Cursor: put the same `mcpServers` block as for Claude Desktop into `.cursor/mcp.json` in your project, or into `~/.cursor/mcp.json` for all projects.

## Tools

Data Warehouse tools (WHO/Europe API, version 5):

| Tool | What it returns | Example call |
|---|---|---|
| `list_datasets` | The 22 data sets with codes and update dates | `list_datasets()` |
| `search_measures` | Indicators whose code or name matches your words; British and American spellings count as the same word | `search_measures(query="ischemic heart disease deaths", data_set="HFAMDB")` |
| `get_measure_metadata` | Unit, WHO/Europe's notes, data sets, and the countries and years that have data | `get_measure_metadata(measure_code="HFAMDB_113")` |
| `get_measure_data` | Values as tidy rows, with coverage per country and an explicit list of requested countries that returned nothing | `get_measure_data(measure_code="HFAMDB_98", countries=["CARINFONET"], years="2015-2019", sex=["ALL"])` |
| `compare_countries` | One indicator ranked across countries for one year, falling back to the latest earlier year and saying so | `compare_countries(measure_code="HFAMDB_113", countries=["CARINFONET"], year=2019, regional_averages=["WHO_EURO"])` |
| `list_countries` | Countries and country groups, or the members of one group | `list_countries(group="CARINFONET")` |

WHO Mortality Database tools (raw files):

| Tool | What it returns | Example call |
|---|---|---|
| `get_deaths_by_age` | Registered deaths by age group for one country, year, cause and sex, with deaths of unspecified age, the neonatal and postneonatal split where reported, and the share of deaths coded to ill-defined causes (R00-R99) | `get_deaths_by_age(country="KAZ", year=2019, cause="I20-I25")` |
| `list_mortality_causes` | The cause codes present for one country and year, with death counts, so you can see which cause list a country uses | `list_mortality_causes(country="TJK", year=2019, prefix="I")` |

Calculator:

| Tool | What it returns | Example call |
|---|---|---|
| `compute_years_of_life_lost` | YLL by age group and in total, from registered deaths or from deaths you supply, with the life table cited | `compute_years_of_life_lost(country="KGZ", year=2019, cause="I20-I25")` |

`CARINFONET` is the WHO/Europe group code for the Central Asian Republics Information Network, which has exactly the five Central Asian countries. A group code in `countries` expands to its members, and a group code in `regional_averages` returns WHO/Europe's average for the group.

### Two sources, one check

For Kazakhstan in 2019, the WHO/Europe API (`HFAMDB_98`, both sexes) and the WHO Mortality Database raw files (`get_deaths_by_age`, all causes) both give 133,128 deaths. The live tests repeat this check.

## Reference life tables for YLL

YLL are computed as the number of deaths in each age group times a standard remaining life expectancy for that age, without discounting or age weighting. No life table values ship with this package:

- `who_ghe` (default) is the WHO Global Health Estimates standard loss function, Table 2.1 of "WHO methods and data sources for global burden of disease estimates 2000-2023" (WHO/HSD/DDA/GHE/2026.3, September 2026). The server downloads that PDF from WHO on your machine and reads the table there, because the document states no licence that would allow the values to be redistributed in an MIT-licensed package. The PDF prints the 75-79 value as "17,19", which the server reads as 17.19 and reports in its notes. If WHO changes the PDF, the response says that its checksum differs from the version checked on 2026-12-08.
- `gbd` is the reference life table of the Global Burden of Disease study. IHME's user agreement does not allow redistribution and the file needs an IHME login, so download "Theoretical Minimum Risk Life Table [CSV]" from the Files tab of the GHDx record [GBD 2023 Demographics 1950-2023](https://ghdx.healthdata.org/record/ihme-data/gbd-2023-demographics-1950-2023) yourself and pass its path as `life_table_path` (or set `WHO_EUROPE_MCP_GBD_LIFE_TABLE`). On 2026-12-08 the server read IHME's own file, `IHME_GBD_2023_DEMOGRAPHICS_1950_2023_TMRLT_Y2025M06D09.CSV` (life expectancy at exact ages 0, 1, 5 and every five years to 110), and the test suite checks its header. IHME's user agreement asks that any publication that uses or derives from IHME data carry the line "Source: Institute for Health Metrics and Evaluation. Used with permission. All rights reserved."; the citation in the tool's answer includes it.
- `custom` takes your own rows, either life expectancy by exact age or loss per death by age group, with a citation.

The calculator is tested against a published table: Table 1 of Martinez et al., "Reflection on modern methods: years of life lost due to premature mortality", Int J Epidemiol 2019;48(4):1367-1376 (CC BY 4.0). Given that table's deaths and standard life expectancy, the server reproduces every printed YLL value within the rounding of the printed numbers (the total of 85,113,383 comes out 44 years lower).

The `source` block of a YLL answer joins its two inputs: the deaths (the WHO Mortality Database files with their dates, or a note that you supplied the deaths) and the life table with its citation, followed by one combined citation and the caveats of both.

With `who_ghe`, age 0 uses separate neonatal and postneonatal values when the country reports infant deaths by age in days, and all groups from 85 upward use the 85+ value. Open age groups that start below 85 (such as 75+) are refused, since the loss function needs finer groups there. Deaths of unspecified age are spread across age groups in proportion to deaths of known age unless you pass `unspecified_age="exclude"`.

## Evaluation

[health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) measured how often a general-purpose agent answers factual questions about these data correctly. Claude Sonnet 5.5 in Claude Code answered 60 questions, drawn at random from five sources, three times each in three conditions: with no tools, with web search and page fetching, and with this server together with canada-vigilance-mcp and nci60-mcp (540 sessions on 2026-12-08 and 2026-12-09). The design and the rules for drawing the questions were committed before the draw, and every expected answer was computed by separate code that does not import the servers. Over all 60 questions the agent was correct in 169 of 180 runs with the servers, 44 of 180 with web access and 10 of 180 with no tools, and in no condition did it give a value for a question whose data do not exist.

On the questions that this server answers:

| Source | Questions | No tools | Web search and fetch | With the servers |
|---|---|---|---|---|
| WHO/Europe HFA-MDB | 10 | 0 of 30 | 30 of 30 | 30 of 30 |
| WHO Mortality Database | 15 | 4 of 45 | 8 of 45 | 44 of 45 |
| Years of life lost | 5 | 0 of 15 | 0 of 15 | 15 of 15 |

HFA-MDB is served by WHO/Europe's public API, which the agent with web access read directly. The WHO Mortality Database questions and years of life lost need the raw files, which an agent limited to web search and page fetching cannot download and process. The one WHO Mortality Database run without a correct answer ran in a session whose servers had failed to start, and the agent answered UNKNOWN. The run records, the scores and the limits of the evaluation are in [RESULTS.md](https://github.com/IskakovDamir/health-mcp-eval/blob/main/RESULTS.md).

## Data sources, licences and citation

WHO/Europe Data Warehouse. Publisher: WHO Regional Office for Europe, https://gateway.euro.who.int. WHO material is published under CC BY-NC-SA 3.0 IGO unless stated otherwise (https://www.who.int/about/policies/publishing/copyright). WHO/Europe's suggested citation, which every response fills in: WHO Regional Office for Europe. "Indicator title." Database name. Web. Date accessed. https://gateway.euro.who.int

WHO Mortality Database. Publisher: World Health Organization, https://www.who.int/data/data-collection-tools/who-mortality-database. WHO's documentation for the raw files asks users to acknowledge WHO as the source, to credit analyses and conclusions to their author, to make no commercial use of the data, and to refer anyone who wants the files to WHO. This server therefore downloads the files from WHO into your user cache directory and never redistributes them. Responses cite the exact files and their WHO `Last-Modified` dates.

The test fixtures in `tests/fixtures/who_europe` are recorded WHO/Europe API answers and carry WHO's licence. The fixtures for the raw files are synthetic. The code is under the MIT licence.

## Caveats and limits

- WHO/Europe notes that mortality rates for some countries may be biased by under-registration of deaths, particularly in the central Asian republics, the Caucasus and parts of the Balkans. Responses for Central Asian countries carry this caveat.
- The WHO Mortality Database holds deaths registered in national civil registration systems, with the underlying cause as coded nationally. Coverage, coding practice and age formats change between countries and years, and the responses show which cause list and age format each answer uses.
- Some country-years report causes in a condensed list: the ICD-10 Mortality Tabulation List 1 (code 101, used for example by Turkmenistan) or the ICD-9 Basic Tabulation List (09B, used before ICD-10). For list 101, an ICD-10 range such as `I20-I25` is rebuilt from the list's categories, and refused with the nearest usable code when the list cannot isolate it (for example `I21`). ICD-9 years accept `all` or a code of their list: a 09B code such as `09B:B27`, or for the ICD-9 list that some former USSR countries reported (09N, used by Kyrgyzstan, Tajikistan and Uzbekistan in the 1990s) a code such as `09N:B27` or a chapter code from `09N:CH01` to `09N:CH17`. The names and ranges of these lists (Tables 5, 6 and 8 of WHO's documentation) are read from WHO's documentation PDF on your machine, for the same licence reason as the life tables. ICD-10 ranges may carry a fourth character, as in `U07.1-U07.2`; a code that a country reports only at three characters is counted only when the whole category lies inside the range.
- The first call that needs a raw file downloads it from WHO (7 to 14 MB per file). Files are refreshed after 30 days.
- The WHO/Europe API has no keyword search, so `search_measures` searches a measure list that the server caches for a day.

## Other WHO/Europe servers

Two other projects connect agents to the WHO/Europe Data Warehouse. Pipeworx's `mcp-who-euro` (https://github.com/pipeworx-io/mcp-who-euro) relays requests through Pipeworx's hosted gateway, and `who-europe-health-mcp-bridge` (https://github.com/nevzatnyuksel-dotcom/who-europe-health-mcp-bridge) is a JavaScript bridge. This server calls WHO directly from Python, adds the WHO Mortality Database raw files and the YLL calculator, and reports coverage gaps explicitly.

## Development

```bash
git clone https://github.com/IskakovDamir/who-europe-mcp
cd who-europe-mcp
uv venv && uv pip install -e ".[test]"
uv run pytest                # offline tests against recorded and synthetic fixtures
uv run pytest --live         # also run the checks against the real WHO services
uvx ruff check . && uvx ruff format --check .
```

`scripts/record_fixtures.py` re-records the WHO/Europe API answers used by the offline tests. Downloads and parsed extracts are cached under the user cache directory from `platformdirs` (on macOS `~/Library/Caches/who-europe-mcp`); set `WHO_EUROPE_MCP_CACHE_DIR` to use another folder.

## Licence

MIT, see `LICENSE`. The data belong to WHO and are subject to WHO's terms described above.
