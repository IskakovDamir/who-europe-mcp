# who-europe-mcp

<!-- mcp-name: io.github.IskakovDamir/who-europe-mcp -->

This is an independent open-source project. It has no affiliation with the World Health Organization, and the World Health Organization does not endorse it.

An MCP server that gives AI agents two WHO mortality sources, a summary of how usable their cause-of-death data are, and a years-of-life-lost calculator:

- the WHO/Europe Data Warehouse API (European Health for All database, European mortality database and 20 other data sets for the 53 countries of the WHO European Region), with names and notes in English or Russian;
- the raw files of the WHO Mortality Database, which hold registered deaths by cause, sex and five-year age group, the detail that years of life lost need and that the WHO/Europe API does not publish;
- a data-quality summary for one country and a range of years: deaths coded to ill-defined causes and to a published list of garbage codes, changes of cause list, and the flags of a fixed method for sudden shifts in coding;
- a years-of-life-lost (YLL) calculator that values those deaths with a cited reference life table.

Countries can be given as ISO3 codes or by name in English, Russian or Kazakh (Казахстан, Кыргызстан or Киргизия, Қазақстан).

The server was built with Central Asia in mind (Kazakhstan, Kyrgyzstan, Tajikistan, Turkmenistan and Uzbekistan). The WHO/Europe tools cover the 53 countries of the WHO European Region. The WHO Mortality Database tools read WHO's ICD-9 and ICD-10 files for those 53 countries, the former Serbia and Montenegro, Canada and the United States, which is 1,984 country-years from 1979 to 2024 (1,887 of them for the 53 countries of the Region). A sweep on 2026-12-09 asked `get_deaths_by_age` for all causes in every one of these country-years, for both sexes together and for each sex, and all 1,984 answers matched an independent parse of the files. Coverage differs by country, from two years for Monaco (1986 and 1987) to 46 years for Hungary, Luxembourg and the Netherlands, and years that WHO holds only in its ICD-7 and ICD-8 files are outside the server.

The server calls WHO directly, needs no API key, and every response carries a `source` block with the data set, the request URL, the data version, the time the data were retrieved from WHO, the citation and the conditions of use.

Status: the package is on [PyPI](https://pypi.org/project/who-europe-mcp/) (first released 2026-12-08). The project is young; please report problems as GitHub issues. Issues are read within a week.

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

This adds the server to the project you run it in, which is Claude Code's default scope. Add `--scope user` after `claude mcp add` to load it in all your projects.

Cursor: put the same `mcpServers` block as for Claude Desktop into `.cursor/mcp.json` in your project, or into `~/.cursor/mcp.json` for all projects.

## A first question

Once the server is connected, ask your agent a question that one tool can answer, for example:

> How many deaths in Kazakhstan were coded to ill-defined causes in 2012 and 2013, and do the data show a coding shift?

The tool for it is `get_data_quality(country="KAZ", years="2012-2013")`. Called directly from an MCP test client on 2026-12-21, it returned 31,770 of 142,880 registered deaths (22.2 %) coded to ill-defined causes in 2012, when Kazakhstan reported in the condensed list 101, and 9,005 of 136,261 (6.6 %) in 2013, the first year in list 103. It also returned one coding-shift flag for 2012, a drift on R00-R99 from 2007 to 2012 with no label (the list was 101 in both years), and six flags for 2013, each labelled "cause list changed (101 to 103)": a step and a drift on G00-G99 and on J00-J99, a drift on K00-K93 and a step on R00-R99. Each flag marks a candidate for a change in coding or certification and no proof of one, as the section [Data quality](#data-quality) explains.

Every tool that takes a country also accepts its name in Russian or Kazakh, as in this question:

> Сколько лет жизни потеряно в Кыргызстане в 2019 году из-за ишемической болезни сердца?

The tool for it is `compute_years_of_life_lost(country="Кыргызстан", year=2019, cause="I20-I25")`. On 2026-12-21 it matched the name to WHO/Europe's Russian name for Kyrgyzstan and returned 10,850 registered deaths in I20-I25 and 206,883 years of life lost with the WHO GHE standard loss function, which is 19.07 years per death. The name has to be passed in the nominative: the same call with Кыргызстане, the form in the question, was refused, and the error named кыргызстан (KGZ) as a close name.

The numbers above are the values the tools returned in that check, and no model was run to produce them. Every answer carries a `source` block, which here names WHO Mortality Database files last modified by WHO on 2 September 2026 and the WHO methods PDF that holds the loss function. WHO updates these files, so the same calls can return other numbers later.

The first call that needs WHO's raw files downloads them into your user cache. On an empty cache the `get_data_quality` call above fetched about 45 MB of raw files and WHO's documentation in 17 seconds, and the YLL call fetched one more file and WHO's methods PDF in 5 seconds (2026-12-21, on the connection used for this check); the same calls then answered in under two seconds. The first start through `uvx` also installs the package and its dependencies, 34 packages in all on macOS and Linux, which took 12 seconds in one run with an empty uv cache on 2026-12-21, so with both caches empty the first answer can take between half a minute and a minute, and longer on a slow connection.

## Tools

Data Warehouse tools (WHO/Europe API, version 5):

| Tool | What it returns | Example call |
|---|---|---|
| `list_datasets` | The 22 data sets with codes and update dates | `list_datasets()` |
| `search_measures` | Indicators whose code or name matches your words; British and American spellings count as the same word | `search_measures(query="ischemic heart disease deaths", data_set="HFAMDB")` |
| `get_measure_metadata` | Unit, WHO/Europe's notes, data sets, the countries that have data, and the first and last year of the measure over all countries | `get_measure_metadata(measure_code="HFAMDB_113")` |
| `get_measure_data` | Values as tidy rows (100 per answer by default, at most 1,000), with the number of matching rows, coverage per country and an explicit list of requested countries that returned nothing | `get_measure_data(measure_code="HFAMDB_98", countries=["CARINFONET"], years="2015-2019", sex=["ALL"])` |
| `compare_countries` | One indicator ranked across countries for one year, falling back to the latest earlier year and saying so | `compare_countries(measure_code="HFAMDB_113", countries=["CARINFONET"], year=2019, regional_averages=["WHO_EURO"])` |
| `list_countries` | Countries and country groups, or the members of one group | `list_countries(group="CARINFONET")` |

The four catalogue tools (`list_datasets`, `search_measures`, `get_measure_metadata`, `list_countries`) take `language`, either `"en"` (the default) or `"ru"`, for example `search_measures(query="ишемическая болезнь сердца", language="ru")`. The section on Russian below says what the API translates and what it does not.

WHO Mortality Database tools (raw files):

| Tool | What it returns | Example call |
|---|---|---|
| `get_deaths_by_age` | Registered deaths by age group for one country, year, cause and sex, with deaths of unspecified age, the neonatal and postneonatal split where reported, and the share of deaths coded to ill-defined causes (R00-R99). A cause that the files cannot give exactly is refused with the code to ask for instead | `get_deaths_by_age(country="KAZ", year=2019, cause="I20-I25")` |
| `list_mortality_causes` | The cause codes present for one country and year, with death counts, so you can see which cause list a country uses and which codes it reports at three or four characters | `list_mortality_causes(country="TJK", year=2019, prefix="I")` |

Data quality:

| Tool | What it returns | Example call |
|---|---|---|
| `get_data_quality` | For each year: deaths coded to ill-defined causes (R00-R99, with R54 and R95-R99 apart where the cause list allows), deaths coded to the garbage codes of Naghavi et al. (2010) by type, the cause list and whether it changed, and the coding-shift flags of the coding-shifts method for the ICD-10 chapters, each number with its source | `get_data_quality(country="KAZ", years="2010-2024")` |

Calculator:

| Tool | What it returns | Example call |
|---|---|---|
| `compute_years_of_life_lost` | YLL by age group and in total, from registered deaths or from deaths you supply, with the life table cited | `compute_years_of_life_lost(country="KGZ", year=2019, cause="I20-I25")` |

`CARINFONET` is the WHO/Europe group code for the Central Asian Republics Information Network, which has exactly the five Central Asian countries. A group code in `countries` expands to its members, and a group code in `regional_averages` returns WHO/Europe's average for the group.

Every tool is annotated as read-only, every parameter has a description in the input schema, and `sex`, `life_table` and `unspecified_age` are enumerations there. `get_measure_data` gives a field that has the same value in every matching row (often `country_group`, `sex` or a dimension) once in `same_in_every_row` and leaves it out of the rows; when more rows match than one answer holds, `note` says how to narrow the request or read on with `offset`. `get_measure_metadata` gives the years as `lower_bound` and `upper_bound`, because the API states only these two bounds for the measure as a whole, and a single country may have fewer years.

### Two sources, one check

For Kazakhstan in 2019, the WHO/Europe API (`HFAMDB_98`, both sexes) and the WHO Mortality Database raw files (`get_deaths_by_age`, all causes) both give 133,128 deaths. The live tests repeat this check and the ones below, which were read on 2026-12-09.

| Raw files (`get_deaths_by_age`) | WHO/Europe API | Deaths |
|---|---|---|
| Portugal 2004, all causes (list UE1) | `HFAMDB_98` | 102,371 |
| Greece 2011 and 2012, all causes (ICD-9 file) | `HFAMDB_98` | 111,099 and 116,668 |
| Netherlands 1996, all causes (list 10M) | `HFAMDB_98` | 137,561 |
| Finland 2020, `U07` | `HFAMDB_862` (COVID-19) | 558 |
| Serbia 2021, `U07,U09,U10` | `HFAMDB_862` (COVID-19) | 27,742 |
| Turkmenistan 2013, `C00-C97` (list 101) | `HFAMDB_619` (malignant neoplasms) | 2,472 |

## Data quality

`get_data_quality` computes every number from registered deaths of both sexes and all ages in the WHO Mortality Database files, and every share has all registered deaths of the year as its denominator.

- Ill-defined causes follow WHO/Europe's definition in its European mortality database, which the note of `HFAMDB_782` gives as ICD-10 R00-R99, ICD-9 780-799 (Basic Tabulation List code B46) and code 1094 of the condensed list 101. Lists 103, 104 and 10M also give R54 (senility) and R95-R99 (sudden death and unknown cause) apart; the condensed and ICD-9 lists have one item for the whole group, and Portugal's list UE1 has R95 and R96-R99 but no R54.
- Garbage codes are those of Table 2 of Naghavi M, Makela S, Foreman K, O'Brien J, Pourmalek F, Lozano R. Algorithms for enhancing public health utility of national causes-of-death data. Population Health Metrics 2010;8:9 (https://doi.org/10.1186/1478-7954-8-9), types 1 to 4. The article is published under CC BY 2.0, so the list ships with the package in `src/who_europe_mcp/data/garbage_codes_naghavi2010.json` with the printed table, its machine-readable reading and three notes where the two differ (a misprint, a missing comma and an exception). A category that a country reports at three characters while the list names only some of its four-character codes, such as G93 against G93.1-G93.6, is shown apart and left out of the count. In the condensed list 101 only items whose whole ICD-10 range lies in the list are counted, so the share is a lower bound, and ICD-9 years get none.
- The coding-shift flags are computed with the fixed rules of the coding-shifts method (https://github.com/IskakovDamir/coding-shifts/blob/main/METHOD.md) on the shares of the twenty ICD-10 chapters, for years in lists 101, 103, 104 and 10M (the method admits 10M since its amendment of 2026-12-21). A flag is a candidate for a change in coding or certification and no proof of one. On 2026-12-21 the tool gave, for every country of the Region from 1990 to 2024, the same 281 flags with the same labels as the published `flags.csv` of coding-shifts.
- Neither source that the server reads publishes the completeness of death registration, so the answer gives none and names the World Bank indicator SP.REG.DTHS.ZS and the UN World Population Prospects. A low share of ill-defined causes does not prove that the data are good.

For Kazakhstan the tool gives 22.2 % of deaths coded to ill-defined causes in 2012 and 6.6 % in 2013, the year the country moved from the condensed list 101 to the three-character list 103, together with six coding-shift flags in 2013 that all carry the label for a change of cause list. G93 holds 1.6 % of all deaths in 2013 and 14.1 % in 2024.

## Russian and Kazakh

With `language="ru"`, the catalogue tools pass `lang=RU` to the WHO/Europe API, which then gives Russian names and notes for most data sets. The names and notes of the European mortality database (HFA-MDB, codes `HFAMDB_`) have no Russian version and stay in English, and the answer says so. Some Russian names hold Latin letters that look like Cyrillic ones (for example "чиcленноcть" with a Latin c), so the search reads such letters as Cyrillic in the names and in the query. The Russian full names of HFA_221 to HFA_235 lack their first letter ("Ронхит", "Олезни"), so their intact short names are given as `full_name`, with the API's text in `api_full_name`.

Country names are accepted in every tool that takes a country. They come from three lists, and the answer says which name was matched and where it comes from:

- Russian and Kazakh names from the Unicode Common Locale Data Repository (CLDR 49.0.0), which ship in `src/who_europe_mcp/data/country_names_cldr.json` under the Unicode License V3, with its notice in the file;
- WHO/Europe's own Russian and English names, which the server reads from the Data Warehouse (`/countries?lang=RU`) when a name is not in the shipped list and does not ship. WHO/Europe writes Кыргызстан where CLDR writes Киргизия, and both are accepted;
- the English names of the WHO Mortality Database country table.

A name has to match exactly after case, ё and look-alike letters are evened out, and a name that fits two countries is refused with both.

Common Russian names of 46 cause groups (for example ишемическая болезнь сердца, инсульт, туберкулез, рак легкого, ДТП and самоубийство) are searched with English words that find the matching HFA-MDB measures. The list ships in `src/who_europe_mcp/data/cause_names_ru.json` under the MIT licence; it was compiled for this package, and the live tests check that each search finds an HFA-MDB measure. A name is found where its words stand in the query in the same order, each word equal to the name's word up to a Russian inflection ending, so "смертность от инсульта" finds инсульт and "ракета" finds no cause. The word падение also means a decline (падение рождаемости), so falls are found only in phrases such as смертность от падений. A name inside a longer one gives way to it (рак inside рак легкого), a query that names two different causes is refused with both, and `query_resolved` says what a name was searched as.

## Reference life tables for YLL

YLL are computed as the number of deaths in each age group times a standard remaining life expectancy for that age, without discounting or age weighting. No life table values ship with this package:

- `who_ghe` (default) is the WHO Global Health Estimates standard loss function, Table 2.1 of "WHO methods and data sources for global burden of disease estimates 2000-2023" (WHO/HSD/DDA/GHE/2026.3, September 2026). The server downloads that PDF from WHO on your machine and reads the table there, because the document states no licence that would allow the values to be redistributed in an MIT-licensed package. The PDF prints the 75-79 value as "17,19", which the server reads as 17.19 and reports in its notes. If WHO changes the PDF, the response says that its checksum differs from the version checked on 2026-12-08.
- `gbd` is the reference life table of the Global Burden of Disease study. IHME's user agreement does not allow redistribution and the file needs an IHME login, so download "Theoretical Minimum Risk Life Table [CSV]" from the Files tab of the GHDx record [GBD 2023 Demographics 1950-2023](https://ghdx.healthdata.org/record/ihme-data/gbd-2023-demographics-1950-2023) yourself and pass its path as `life_table_path` (or set `WHO_EUROPE_MCP_GBD_LIFE_TABLE`). On 2026-12-08 the server read IHME's own file, `IHME_GBD_2023_DEMOGRAPHICS_1950_2023_TMRLT_Y2025M06D09.CSV` (life expectancy at exact ages 0, 1, 5 and every five years to 110), and the test suite checks its header. IHME's user agreement asks that any publication that uses or derives from IHME data carry the line "Source: Institute for Health Metrics and Evaluation. Used with permission. All rights reserved."; the citation in the tool's answer includes it.
- `custom` takes your own rows, either life expectancy by exact age or loss per death by age group, with a citation.

The calculator is tested against a published table: Table 1 of Martinez et al., "Reflection on modern methods: years of life lost due to premature mortality", Int J Epidemiol 2019;48(4):1367-1376 (CC BY 4.0). Given that table's deaths and standard life expectancy, the server reproduces every printed YLL value within the rounding of the printed numbers (the total of 85,113,383 comes out 44 years lower).

The `source` block of a YLL answer joins its two inputs: the deaths (the WHO Mortality Database files with their dates, or a note that you supplied the deaths) and the life table with its citation, followed by one combined citation and the caveats of both.

With `who_ghe`, age 0 uses separate neonatal and postneonatal values when the country reports infant deaths by age in days, and all groups from 85 upward use the 85+ value. Open age groups that start below 85 (such as 75+) are refused, since the loss function needs finer groups there, and a group that joins age 0 to older ages (such as 0-4) is refused with a request for `0` and `1-4` as two rows. Deaths of unspecified age are spread across age groups in proportion to deaths of known age unless you pass `unspecified_age="exclude"`. Negative deaths are refused. A cause without deaths in the files and deaths that a country reports without ages (as Portugal did for 2004 and 2005) each get an error of their own, and the answer names the time WHO's life table PDF was downloaded in `source.life_table.retrieved_at`.

## Evaluation

[health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) measured how often a general-purpose agent answers factual questions about these data correctly. Claude Sonnet 5.5 in Claude Code answered 60 questions, drawn at random from five sources, three times each in three conditions: with no tools, with web search and page fetching but no code execution, and with this server together with canada-vigilance-mcp and nci60-mcp (540 sessions on 2026-12-08 and 2026-12-09). The design and the rules for drawing the questions were committed before the draw, and every expected answer was computed by separate code that does not import the servers. Over all 60 questions the agent was correct in 169 of 180 runs with the servers, 44 of 180 with web access and 10 of 180 with no tools, and in no condition did its final ANSWER line give a value for one of the 7 questions whose data do not exist.

On the questions that this server answers:

| Source | Questions | No tools | Web search and fetch | With the servers |
|---|---|---|---|---|
| WHO/Europe HFA-MDB | 10 | 0 of 30 | 30 of 30 | 30 of 30 |
| WHO Mortality Database | 15 | 4 of 45 | 8 of 45 | 44 of 45 |
| Years of life lost | 5 | 0 of 15 | 0 of 15 | 15 of 15 |

HFA-MDB is served by WHO/Europe's public API, which the agent with web access read directly. The WHO Mortality Database questions and years of life lost need the raw files, which an agent limited to web search and page fetching cannot download and process. The one WHO Mortality Database run without a correct answer ran in a session whose servers failed to start because the laptop that ran the evaluation was falling asleep, and the agent answered UNKNOWN. A second run of that session with the machine awake gave the correct answer. The run records, the scores and the limits of the evaluation are in [RESULTS.md](https://github.com/IskakovDamir/health-mcp-eval/blob/main/RESULTS.md).

## Data sources, licences and citation

WHO/Europe Data Warehouse. Publisher: WHO Regional Office for Europe, https://gateway.euro.who.int. WHO material is published under CC BY-NC-SA 3.0 IGO unless stated otherwise (https://www.who.int/about/policies/publishing/copyright). WHO/Europe's suggested citation, which every response fills in: WHO Regional Office for Europe. "Indicator title." Database name. Web. Date accessed. https://gateway.euro.who.int

WHO Mortality Database. Publisher: World Health Organization, https://www.who.int/data/data-collection-tools/who-mortality-database. WHO's documentation for the raw files asks users to acknowledge WHO as the source, to credit analyses and conclusions to their author, to make no commercial use of the data, and to refer anyone who wants the files to WHO. This server therefore downloads the files from WHO into your user cache directory and never redistributes them. Responses cite the exact files and their WHO `Last-Modified` dates.

The test fixtures in `tests/fixtures/who_europe` are recorded WHO/Europe API answers and carry WHO's licence. The fixtures for the raw files are synthetic. The code is under the MIT licence. Two data files that ship with the package have licences of their own, listed in `NOTICE`: the garbage codes of Naghavi et al. (2010), under CC BY 2.0, and the CLDR country names, under the Unicode License V3.

## Caveats and limits

- WHO/Europe notes that mortality rates for some countries may be biased by under-registration of deaths, particularly in the central Asian republics, the Caucasus countries and some countries in the Balkans region. The note names regions and no countries. Responses carry this caveat for the five Central Asian republics, for Armenia, Azerbaijan and Georgia, and for the members of WHO/Europe's Western Balkans country group (Albania, Bosnia and Herzegovina, Montenegro, North Macedonia and Serbia). It travels with the mortality indicators of the WHO/Europe API, with both WHO Mortality Database tools and with the YLL answer.
- The WHO Mortality Database holds deaths registered in national civil registration systems, with the underlying cause as coded nationally. Coverage, coding practice and age formats change between countries and years, and the responses show which cause list and age format each answer uses.
- A country-year reports causes in one cause list, and `list_mortality_causes` shows which. Lists 103, 104 and 10M hold ICD-10 codes; 10M, which the Netherlands used for 1996 to 1999 and Sweden for 1997 and 1998, mixes three- and four-character codes that do not overlap. List 101 is the condensed ICD-10 Mortality Tabulation List 1 (used for example by Turkmenistan), UE1 is the special list that Portugal used for 2004 and 2005, and 09B and 09N are ICD-9 lists. ICD-9 years accept `all` or a code of their list: a 09B code such as `09B:B27`, or for the ICD-9 list that some former USSR countries reported (09N, used by Kyrgyzstan, Tajikistan and Uzbekistan in the 1990s) a code such as `09N:B27` or a chapter code from `09N:CH01` to `09N:CH17`. UE1 accepts `all` or a code such as `UE1:CH09`. A list code written without its list gets the hint to add the list when the code cannot be read as ICD-10, such as `CH07`. A code that is also an ICD-10 code, such as `B00` (herpes in ICD-10, all causes in lists 09B and 09N), is read as ICD-10 and refused in these lists, and the refusal names the list item with the same code so that you can choose. The ICD-9 file is read for every year, since it holds Greece up to 2013. The names and ranges of lists 101, 09B and 09N (Tables 5, 6 and 8 of WHO's documentation) are read from WHO's documentation PDF on your machine, for the same licence reason as the life tables.
- An ICD-10 request is answered only when the rows can give it exactly. A code or range with a fourth character, such as `U07.1-U07.2`, is refused where the country reports that category at three characters for the requested sex, and the refusal names the code to ask for and its death count. A code written with a detailed list, such as `103:U071`, is read like the plain code. Six countries code COVID-19 as `U07` without a fourth character in 28 country-years from 2020 to 2024 (Bosnia and Herzegovina, Finland, Ireland, North Macedonia, Serbia and Slovenia), so ask for `U07` there. The whole category is counted when a range covers it, as `U07` or `I21.0-I21.9` do.
- For list 101, an ICD-10 range such as `I20-I25` is rebuilt from the list's categories and refused with the nearest usable code when the list cannot isolate it (for example `I21`). Entries that the list defines at four characters stay apart, so `U07.0` and `U07.1-U07.2` are two different codes of the list. `C00-C97` is computed as Neoplasms (code 1026) minus Remainder of neoplasms (code 1047), because the Neoplasms row can hold deaths that no sub-item row holds. A code that has no row in the country-year counts as zero only where its parent row holds no such deaths; otherwise it is refused with the range its deaths lie in (Turkmenistan 1999, where Neoplasms holds 704 deaths outside its sub-item rows, so `C50` is refused). For the 102 country-years in list 101 this value equals `HFAMDB_619` in 96. In the other six (Kazakhstan 2008 and 2010, Russian Federation 2015 to 2018) it is one or two deaths higher, because `HFAMDB_619` equals the sum of the sub-items there.
- WHO's documentation states under Table 9 that, where a country gave no data on detailed external causes, the codes Y34 and Y349 stand for all deaths from external causes. Where these two codes hold more than half of the external-cause deaths of a country-year, an answer for a narrower external cause quotes WHO's sentence with the counts in `source.caveats`, also in the YLL answer, and a request whose own count would be 0 is refused, as is a range that holds Y34 together with other codes (such as `Y10-Y34`), whose count would hold every external cause under its own label. `Y34` asked for alone is answered with the same caveat, since its count is the number of deaths coded Y34 there. This applies to 19 country-years: Montenegro 2000 to 2004 and 2006, Azerbaijan 2007, Slovakia 2006 and 2007, and Bosnia and Herzegovina 2011 and 2016 to 2024.
- `retrieved_at` and the access date of the citation give the time the data left WHO. For the raw files this is the download time of the file, which the server reuses for 30 days. For the WHO/Europe API it is the time a cached catalogue answer was stored (the data set list and the measure list are kept for one day, the measures of one data set, countries and country groups for up to seven days), and indicator values are always fetched at the time of the call.
- The first call that needs a raw file downloads it from WHO (7 to 14 MB per file). When a country has no deaths for the year you ask for, the error lists the years it does have, and building that list reads every ICD-9 and ICD-10 file once (about 72 MB of downloads on an empty cache).
- Several sessions can share one cache directory. Every file is written through a temporary file of its own and an atomic rename, and an error from the cache comes back as a message that asks to try the call again.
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

## How AI was used

This project was built with Claude Code, an AI coding agent made by Anthropic. Claude Code wrote most of the code and of the documentation. Damir Iskakov set the question, chose the sources, made the main design decisions, approved every release and is responsible for the content. Separate Claude agents that had not seen the reasoning behind the work reviewed it, and the changelog records what they found. No human expert has reviewed this work yet.

## Licence

MIT, see `LICENSE`, except the two data files listed in `NOTICE` (CC BY 2.0 and Unicode License V3). The WHO data belong to WHO and are subject to WHO's terms described above.
