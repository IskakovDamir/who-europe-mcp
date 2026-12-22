# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## 0.1.8 (2026-12-22)

This version changes no code: every tool answers as in 0.1.7. The README was shortened, and the page of the package on PyPI shows the new README.

## 0.1.7 (2026-12-22)

This version changes no code: every tool answers as in 0.1.6. The README and the records of the reviews in this changelog and in `docs/` were reworded, and the page of the package on PyPI shows the new README.

## 0.1.6 (2026-12-22)

This version changes the error for a failed TLS certificate check, which closes the last known limit of 0.1.5, and needs httpx 0.28 or newer. The code that reads data and computes answers is unchanged.

Errors:

- The error for a failed TLS certificate check advised an upgrade of certifi whatever reason OpenSSL gave. The advice now follows the reason. For "unable to get local issuer certificate" the message names the two causes that give this text and what to do for each. The first is a root store without the root of the host's chain, which covers an old certifi bundle and a proxy, antivirus program or company network that intercepts TLS with its own root and does not send that root: upgrade certifi, use a network without the interception, or add the root. The second is a host that sends its certificate without its intermediate certificate: wait until the host sends its full chain, or add the intermediate. The message says that browsers often fill in a missing intermediate and Python does not, so a site can open in a browser and fail in the server.
- For "self-signed certificate in certificate chain", which an intercepting proxy gives when it sends its own root, the message names the root store and interception only. Other reasons, such as an expired certificate, a host name mismatch or a self-signed certificate, get no advice on the root store or the chain. For a certificate outside its dates the message says to check the clock, and for a host name mismatch it names a host that serves the wrong certificate and a captive portal or proxy that answers in its place.
- The message names the store that the server trusts: the certifi bundle with its version when `SSL_CERT_FILE` and `SSL_CERT_DIR` are both unset or empty, and otherwise the file or directory that these variables name, `SSL_CERT_FILE` first, in which case it gives no certifi upgrade. httpx 0.28 and 0.29 take either variable as soon as it is set and do not check the path, so a directory in `SSL_CERT_DIR` that does not exist leaves the server with no trusted certificates. For such a directory the message says so, says that the server reads no certificates from it, and says to point the variable at a directory of certificates prepared with `openssl rehash` or to unset it. For a directory that exists, it says that OpenSSL finds a certificate there only under its hashed name, which `openssl rehash` creates. To add a certificate, it says to write a file that holds the server's certifi bundle, whose path it gives, followed by the certificate in PEM form and to set `SSL_CERT_FILE` to that file, or to add the certificate at the end of the file that `SSL_CERT_FILE` already names, and it says that certificate verification stays on.
- A file in `SSL_CERT_FILE` that does not exist, is a directory or holds no certificate that Python can load stopped every request with Python's own error (`FileNotFoundError`, `IsADirectoryError` or an `SSLError`), which did not name the variable, because httpx loads that file when the client is built and before any request. The error now names `SSL_CERT_FILE`, its path and what is wrong with it, says that no request was sent, and says to point the variable at a file of certificates in PEM form, for example a copy of the server's certifi bundle with the needed certificate added at the end, or to unset it. The tests for these cases build a real client and need no network, since the client fails before it connects.
- The package needs httpx 0.28 or newer, where it accepted 0.27 before. httpx 0.27 falls back to the certifi bundle when a variable names a path that does not exist and reads an empty `SSL_CERT_DIR` as the current directory, so the message would name the wrong store there. The code that builds the SSL context is the same in httpx 0.28.1 and 0.29.0.
- The message gives `openssl s_client -connect <host>:443 -servername <host> -showcerts`, says that it shows the certificates on a direct connection and needs `-proxy` when the server's requests go through a proxy, and says how to read its output: a single certificate means that the host sends no intermediate, and in a chain that ends in an untrusted root the last certificate is that root.
- Checked on 2026-12-21 with local test servers and the server's HTTP client on httpx 0.29.0. A server that sent only its own certificate and a client without the root both gave "unable to get local issuer certificate", and a server that sent its root to a client without that root gave "self-signed certificate in certificate chain". For the server that sent only its own certificate, a file in `SSL_CERT_FILE` that held the test root and the missing intermediate made the request succeed. `SSL_CERT_DIR` is read when `SSL_CERT_FILE` is unset, and `SSL_CERT_FILE` is read before it. With `SSL_CERT_DIR` set to a directory that does not exist and `SSL_CERT_FILE` unset, a request to dw.euro.who.int failed with "self-signed certificate in certificate chain", and the same request with neither variable set succeeded. `openssl s_client` (LibreSSL 3.3.6 and OpenSSL 4.1.1) showed one certificate for the server that sent only its own and the root last for the server that sent its root. httpx 0.28.1 was compared by its source only. This closes the known limit of 0.1.5 on the TLS error, and offline tests fail without each change. A review of these changes on 2026-12-22 by an AI model run as a separate reviewer, with a second AI reviewer checking its findings, found the `SSL_CERT_FILE` error, the httpx 0.27 behaviour and the hashed names in `SSL_CERT_DIR`, and all three are fixed in this version.

Known limits of 0.1.6:

- The first four known limits of 0.1.5, on the garbage-code share, the coding-shift flags, country names and the truncated Russian names, still apply.
- The TLS advice was checked with local test servers and against dw.euro.who.int on macOS. It was not checked behind a real proxy or antivirus program that intercepts TLS.

## 0.1.5 (2026-12-21)

This version closes the known limits of 0.1.4 and the other open points of the second review of its fixes, and adds a data-quality tool and Russian support.

Wrong counts and refusals that are fixed:

- In list 101, a code without a row in the country-year was counted as zero also where its parent row holds deaths that no sub-item row holds. Such a code is now refused with the range its deaths lie in and the parent code to ask for. Turkmenistan 1999 is the case in WHO's files: `C50` and the other codes without a row under Neoplasms (704 deaths outside the sub-item rows), Circulatory diseases (277) and Respiratory diseases (1,124) are refused there. Where the parent row is fully allocated, a code without a row still counts as zero.
- The refusal for a category that a country reports at three characters looked at all sexes together. It now counts the requested sex, so `get_deaths_by_age(country="GBR", year=2023, cause="I21.9", sex="FEMALE")` gives 7,946 deaths where it was refused, and so do Armenia 2024 (172), Croatia 2018 (1,357) and Slovakia 2022 (415) for females.
- A code written with a detailed list, such as `103:U071`, was matched literally and returned 0 where the plain code `U07.1` is refused, and `104:I21` returned 0 because list 104 holds I21 only at four characters. Such codes are now read like the plain ICD-10 code. `103:AAA` still means all causes.
- In the 19 country-years where Y34 and Y349 hold most external-cause deaths, a range that contains Y34 together with other codes (for example `Y10-Y34`) returned all external causes under its own label, with WHO's caveat. Such a range is now refused there with the same caveat and the advice to ask for V01-Y89 or for Y34 alone. `Y34` asked for alone is still answered with the caveat, as in 0.1.4, since its count is the number of deaths coded Y34. External causes given in several parts that together cover V01-Y89, such as `V01-X59,X60-Y89`, now count as all external causes.
- A bare code of a condensed or ICD-9 list, such as `CH07` for an ICD-9 year in list 09N, got "Cannot read the cause" since 0.1.4. It again gets the hint to write it with its list, now with the exact code (`09N:CH07`). The hint is given only for a code that cannot be read as ICD-10. A code that is also an ICD-10 code, such as `B00`, which is herpes in ICD-10 and all causes in lists 09B and 09N, is refused as an ICD-10 code in a condensed list, as in 0.1.4, and the refusal adds the name of the list item with the same code (from WHO's documentation) and says that it is a different cause.
- A code of another detailed list gets the hint to ask for it without the list prefix. For the all-causes code, as in `103:AAA` for a year in list 104, the hint now names `all` or `104:AAA`, since a bare `AAA` cannot be read.
- Cache files were written with mode 0600, which locked other accounts out of a cache directory that they share. They now get the usual permissions of new files (0666 minus the umask). Files that earlier versions wrote keep mode 0600 until the server writes them again, which happens for a raw file after 30 days and for an extract only when WHO's file changes. In a shared cache, `chmod -R a+rX` on the cache directory opens them at once.
- `compare_countries` and `compute_years_of_life_lost` accepted country names while their parameter descriptions still named codes only; the descriptions now say that names work. The error for an unknown country again says which countries are covered and that numeric WHO Mortality Database codes work.

A sweep on 2026-12-21 asked 0.1.4 and this version for all causes, the twenty ICD-10 chapters and eleven codes that these fixes touch, for each sex and for both together, in all 1,984 country-years (190,464 calls each), and compared the whole answers, refusal texts included. 616 answers differ: 57 requests for `Y10-Y34` in the 19 country-years where Y34 holds the external causes are now refused, 3 requests for `C50` in Turkmenistan 1999 are refused, the 4 requests for `I21.9` above are answered, and 552 refusals now count the requested sex in their text (496 for `I21.9` and 56 for `U07.1`). Requests for `Y34` alone give the same numbers as in 0.1.4. No number that 0.1.4 returned changed to another number.

Tests:

- The second review counted three tests that cannot fail; the ledger does not name them. Mutation runs on 0.1.4 found three tests that pass when the behaviour they are named for is broken, and they now fail in that case: the threaded test of atomic writes also passed with a plain write (a new test checks that a write that fails before the rename keeps the old file), the test of half-written cache files checked the helper and not the files the tools read, and the test of cached extracts counted downloads only.
- Every fix above has an offline test that fails without it, and the live tests check the real values.
- A review of this version applied mutants to a scratch copy, and nine rules of the new code had no test that failed when they broke: each condition of a drift, the COVID-19 label outside 2020 to 2023, I45 under two garbage types, R95-R99 in list UE1, the lower bound of list 101, the five years read before the first requested year, and the check of absent list 101 codes by sex. Each now has such a test.
- The test of processes that share an empty cache asserted that every process downloaded the file itself, which fails when one process starts late and finds the file in the cache. It now asserts at least one download and a complete file in every process.

New tool `get_data_quality(country, years)`:

- For each year it gives, from registered deaths of both sexes and all ages in the WHO Mortality Database files: deaths coded to ill-defined causes (R00-R99, WHO/Europe's definition in the note of `HFAMDB_782`) as a count and a share, with R54 and R95-R99 apart where the cause list has them; deaths coded to the garbage codes of Naghavi et al. (2010), Table 2, by type, with the largest categories and the codes the list cannot separate; the cause list and whether it changed; and the step and drift flags of the coding-shifts method on the twenty ICD-10 chapters, with their labels, the leading code of the chapter and the sentence that a flag is a candidate and no proof.
- The garbage codes ship with the package in `src/who_europe_mcp/data/garbage_codes_naghavi2010.json` under CC BY 2.0, the licence of the article, with the printed table and three reading notes. A category reported at three characters while the list names only some of its four-character codes (G93 against G93.1-G93.6) is shown apart. List 101 gets a lower bound, and ICD-9 years get none.
- Completeness of death registration is in neither source the server reads, so the answer gives none and names the World Bank indicator SP.REG.DTHS.ZS and the UN World Population Prospects. The answer says that a low share of ill-defined causes does not prove good data.
- Checked on 2026-12-21: Kazakhstan has 22.2 % of deaths coded to ill-defined causes in 2012 and 6.6 % in 2013, G93 holds 1.6 % of all deaths in 2013 (reported at three characters) and 14.1 % in 2024, and the flags equal those of coding-shifts. Over every country of the Region from 1990 to 2024, the tool gives the same 281 flags with the same labels as the published `flags.csv` of coding-shifts. Georgia has 55.0 % in 2010, and Austria has COVID-19 flags only.

Russian and Kazakh:

- `list_datasets`, `search_measures`, `get_measure_metadata` and `list_countries` take `language` (`"en"`, the default, or `"ru"`), which they pass to the API as `lang=RU`. Answers in English are unchanged.
- The Russian search reads Latin letters that look like Cyrillic ones as Cyrillic, in the names and in the query, since WHO/Europe's Russian names hold such letters (HFA_1 "чиcленноcть" with a Latin c). The Russian full names of HFA_221 to HFA_235, which lack their first letter, are replaced by their intact short names, with the API's text in `api_full_name`. Answers that hold HFA-MDB measures say that their names and notes have no Russian version.
- Every tool that takes a country accepts its name in English, Russian or Kazakh. Names come from Unicode CLDR 49.0.0 (ru and kk, shipped in `src/who_europe_mcp/data/country_names_cldr.json` under the Unicode License V3), from WHO/Europe's Russian and English names read from the Data Warehouse (not shipped), and from the English names of the WHO Mortality Database. Both Кыргызстан (WHO/Europe) and Киргизия (CLDR) give KGZ. The answer says what a name was resolved to, and a name that fits two countries is refused.
- `search_measures` searches common Russian names of 46 cause groups with English words that find the HFA-MDB measures, whose names are in English only. The list ships in `src/who_europe_mcp/data/cause_names_ru.json` under the MIT licence. A name is found where its words stand in the query in the same order, each word equal to the name's word up to a Russian inflection ending, so "ракета" finds no cause. Falls are listed only in phrases such as смертность от падений, because падение also means a decline (падение рождаемости). A name inside a longer one gives way to it (рак inside рак легкого), a query that names two different causes is refused with both whatever the length of their names, and `query_resolved` says what a name was searched as.

Packaging:

- The package declares its licence as `MIT AND CC-BY-2.0 AND Unicode-3.0`, and `NOTICE` names the two data files under other licences. The server has ten tools.

Known limits of 0.1.5:

- The garbage-code share is exact only in the detailed lists 103, 104 and 10M. List 101 gives a lower bound, ICD-9 years and Portugal's list UE1 give none, and a three-character list such as 103 leaves categories like G93 out of the count.
- The flags follow the coding-shifts method, which covers lists 101, 103, 104 and 10M only (10M since the amendment of METHOD.md of 2026-12-21) and sees chapters only.
- A country name has to match a listed name exactly, once case, ё and look-alike letters are evened out; close names are suggested and never used. WHO/Europe's names need a call to the Data Warehouse, so without a connection only codes, CLDR names and English names work.
- The truncated Russian names are recognised by their first word, which has to be the end of a word in the short name. A new kind of defect in WHO/Europe's labels would pass unchanged.
- The TLS error still advises upgrading certifi. Since a missing intermediate certificate gives the same failure (checked on 2026-12-21), it could name both causes.

## 0.1.4

This release follows an audit of 0.1.3 on 2026-12-09 by an AI model run as a separate reviewer. It starts with the answers that were wrong.

Wrong counts and wrong refusals that are fixed:

- A cause with a fourth character returned 0 deaths where a country reports the category at three characters. `get_deaths_by_age(country="FIN", year=2020, cause="U07.1-U07.2")` gave 0 with "No rows matched", while Finland holds its 558 COVID-19 deaths as `U07`, and `compute_years_of_life_lost` then said that the country reports no age breakdown. Both tools now refuse such a request and name the code to ask for with its death count. This concerns the 28 country-years that code COVID-19 as bare `U07`, 99,977 deaths in all: Bosnia and Herzegovina 2020 to 2024, Finland 2020 to 2024, Ireland 2020 to 2022, North Macedonia 2020 to 2024, Serbia 2020 to 2024 and Slovenia 2020 to 2024. The same rule applies to every category that a country reports at three characters, or at both lengths, so an ICD-10 request is answered only when the rows give it exactly. A range that covers a whole category, such as `U07` or `I21.0-I21.9`, counts the three-character rows.
- All causes for Portugal 2004 and 2005 returned 0 deaths, because list UE1 was mapped to an all-causes code that it does not have. Its code is CH00 (Table 10 of WHO's documentation), and the totals are 102,371 and 107,839. A country-year whose all-causes row is absent now gets an error that points to `list_mortality_causes`, where 0.1.3 returned a total of 0.
- Greece 2011 to 2013 were refused as having no deaths, although the ICD-9 file holds them (111,099; 116,668; 111,794). The ICD-9 file is now read for every year.
- The Netherlands 1996 to 1999 and Sweden 1997 and 1998 were refused, because their cause list 10M had no all-causes code and was treated as a condensed list. WHO's documentation calls it the "ICD10 3 and 4 (detailed) character list"; it is now read like lists 103 and 104.
- External causes that a country reports only as Y34 gave 0 or a small count without a warning: Slovakia 2007 returned 0 deaths for `X60-X84` and Bosnia and Herzegovina 2019 returned 7, while Y34 held 2,968 of 2,968 and 918 of 927 external-cause deaths. Where Y34 and Y349 hold more than half of the external-cause deaths of a country-year, an answer for a narrower external cause now carries WHO's sentence on these codes (under Table 9 of its documentation) with the counts, also in the YLL answer, and a request whose own count would be 0 is refused. This concerns 19 country-years: Montenegro 2000 to 2004 and 2006, Azerbaijan 2007, Slovakia 2006 and 2007, and Bosnia and Herzegovina 2011 and 2016 to 2024.
- In the condensed list 101, `U07.0` for Andorra 2020 returned the 81 COVID-19 deaths, because only three characters of the list's entries were compared. Entries that the list defines at four characters now stay apart, so `U07.0` returns 0 and `U07.1-U07.2` returns 81.
- In list 101, `C00-C97` was the sum of the listed malignant sub-items, which misses deaths that the Neoplasms row holds and no sub-item row holds. It is now Neoplasms (1026) minus Remainder of neoplasms (1047), as WHO's table of the list defines the two rows; a difference is used only when every row it subtracts is present in the data, and otherwise the sub-items are added. The same rule changes a few other ranges that end at a parent's edge, for example `C15-C97`. Turkmenistan 2013 changes from 2,471 to 2,472 and Turkmenistan 1999 from 1,116 to 1,820, the values of `HFAMDB_619`. Kazakhstan 2008 and 2010 and the Russian Federation 2015 to 2018 rise by one or two deaths and now lie that much above `HFAMDB_619`, which equals the sum of the sub-items in those six country-years. The other 94 country-years in list 101 do not change.
- `get_deaths_by_age(cause="")` returned a total of 0. An empty cause is now refused.
- After these fixes a sweep over all 1,984 country-years in WHO's ICD-9 and ICD-10 files for the countries the server reads compared the all-cause totals, for both sexes together and for each sex, with an independent parse of the files. All 1,984 match; 1,973 matched in 0.1.3.

Caveats and sources:

- The under-registration caveat follows WHO/Europe's note, which names the central Asian republics, the Caucasus countries and some countries in the Balkans region. It used to go only with Central Asian countries, and `list_mortality_causes` did not carry it. It now also goes with Armenia, Azerbaijan and Georgia and with the members of WHO/Europe's Western Balkans group (Albania, Bosnia and Herzegovina, Montenegro, North Macedonia and Serbia), in every tool that returns mortality data. The note names no countries, and the caveat says how the set was chosen.
- `retrieved_at` and the access date of the citation are now the time the data left WHO: the download time of the raw file, which is reused for 30 days, or the time a cached catalogue answer of the API was stored. They used to be the time of the tool call. The YLL answer gives the download time of WHO's life table PDF in `source.life_table.retrieved_at`.
- `get_measure_metadata` returns `lower_bound` and `upper_bound` for the YEAR dimension, with a note that they are bounds of the measure over all countries. It used to promise the years with data and return an empty list.

Errors and arguments:

- Sessions that share a cache directory no longer fail on a first download. Raw files, their metadata, extracts and the other cache files are written through a temporary file of their own and an atomic rename, and an error from the cache is reported as a message that asks to try the call again. In 0.1.3 the agent saw a bare "Error executing tool".
- `compute_years_of_life_lost` explains a group such as "0-4" with the WHO GHE table (give "0" and "1-4" as two rows), tells a cause without deaths from deaths that a country reports without ages, and refuses negative deaths. It reads the deaths before the life table.
- An unknown measure code together with a filter is answered with the "use search_measures" message. The API answers it with HTTP 400 about the COUNTRY attribute, which 0.1.3 passed on. Measure codes may have surrounding spaces.
- When a country has no deaths for a year, the error lists the years the country has in all files. For Turkmenistan in 2019 it used to say "no years"; it now gives 1981-1982 and 1985-2015.
- `get_measure_data` accepts a single year as a number (`years=2019`).
- A wrong value for `life_table` or `unspecified_age` gets a sentence that names the accepted values.

Changes in the shape of answers:

- `get_measure_data` returns 100 rows by default (500 before) and at most 1,000 (5,000 before). `note` says how many rows match and how to narrow the request or read on, and a field with the same value in every matching row is given once in `same_in_every_row` and left out of the rows. The call `get_measure_data(measure_code="HFAMDB_98")` shrinks from about 114,000 to about 18,000 characters.
- In `get_measure_metadata`, `dimensions.YEAR` has `lower_bound`, `upper_bound` and `note` in place of `values`.
- In `get_deaths_by_age`, `cause.top_codes` marks a code that is subtracted with `"subtracted": true`, `all_causes_total` is null when the all-causes row is absent, and `cause.matched` no longer speaks of three-character codes that were not counted, since such requests are refused.
- `list_countries` without a group names both requests in `source.request_url`.

For MCP clients and registries:

- The server reports its version in the initialize answer, every tool is annotated as read-only with a title, every parameter has a description in the input schema, and `sex`, `life_table` and `unspecified_age` are enumerations there.
- The package metadata declares the licence as the SPDX expression `MIT` with the licence file, lists Python 3.14, and names `pydantic` as a direct dependency. The tests run on Python 3.11 and 3.14.
- The issue forms ask for the version, the Python version, the tool, its arguments and the answer, and blank issues are allowed.

Known limits of 0.1.4, found by a second review of these fixes (an AI model run as a separate reviewer) and left for the next version:

- In list 101, a code whose row is absent from a country-year is counted as zero with a note, also where the parent row holds deaths that no sub-item row holds. Turkmenistan 1999 is the one such country-year: `C50` and ten other codes return 0 there, while the Neoplasms row holds 704 deaths outside the sub-item rows.
- The refusal for a category that a country reports at three characters looks at all sexes together, so a request with a sex filter can be refused although the rows of that sex answer it exactly (for example United Kingdom 2023, `I21.9`, females).
- A code written with its list, such as `103:U071`, is matched literally and returns 0 where the plain code `U07.1` is refused with the code to ask for.
- In a country-year where Y34 holds the external-cause deaths, a range that contains Y34 (for example `Y10-Y34`) returns all external causes together, with WHO's caveat.

## 0.1.3

- The README, which PyPI shows as the package description, has an Evaluation section with this server's results in the agent evaluation [health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) and a link to its results. No change to the code.

## 0.1.2

- `compute_years_of_life_lost` now returns a `source` block like every other tool: the deaths source (WHO Mortality Database files with their dates, request URL, retrieval time and terms, or a note that the caller supplied the deaths), the life table with its citation and where it was read, one combined citation, and the caveats. WHO's under-registration caveat for Central Asian countries now travels with the deaths into the YLL answer, and a caveat states that the YLL are computed by the server and are not a WHO publication.
- `deaths_source` stays in the answer for callers of 0.1.x and will be removed in 0.2.0; read `source` instead.

## 0.1.1

- The package description on PyPI now gives the PyPI install commands; version 0.1.0 still showed the earlier text saying that the package was not on PyPI yet. No change to the code.

## 0.1.0 (first release)

- Tools on the WHO/Europe data warehouse API (European Health for All database, European mortality database and the other WHO/Europe data sets): `list_datasets`, `search_measures`, `get_measure_metadata`, `get_measure_data`, `compare_countries` and `list_countries`, with explicit coverage and gaps in every answer.
- Tools on the raw files of the WHO Mortality Database, downloaded to the user's cache and never shipped: `get_deaths_by_age` (deaths by cause, sex and age group for every cause list the database uses, including ICD-9 lists and the condensed ICD-10 list 101) and `list_mortality_causes`.
- `compute_years_of_life_lost` with the WHO Global Health Estimates standard loss function read from WHO's own PDF, the GBD reference life table from a file the user downloads from IHME (tested on IHME's GBD 2023 file), or a table the caller supplies.
- Every answer carries a `source` block with the source, retrieval time and the caveats that WHO attaches to the data.
