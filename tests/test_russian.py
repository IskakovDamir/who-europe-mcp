"""Russian names and notes, and Russian and Kazakh country names.

The WHO/Europe answers with lang=RU are recorded fixtures (tests/fixtures/who_europe/*_ru.json, recorded on
2026-12-21); the raw files are synthetic.
"""

import httpx
import pytest
from synthetic import row, zipped

from who_europe_mcp import _names, _wmd
from who_europe_mcp._http import HttpClient, SourceError


@pytest.fixture
def kaz_files():
    from who_europe_mcp.tools import _mortality

    rows = [
        row("4182", 2019, "104", "AAA", 1, "00", {18: 7}),
        row("4184", 2019, "104", "AAA", 1, "00", {18: 5}),
    ]
    served = {f"{name}.zip": zipped(name, []) for name in _wmd.ALL_FILES}
    served["morticd10_part5.zip"] = zipped("Morticd10_part5", rows)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=served[request.url.path.rsplit("/", 1)[-1]])
    )
    _mortality.use_files(_wmd.MortalityFiles(http=HttpClient(transport=transport, backoff=0)))
    yield
    _mortality.use_files(None)


async def test_data_sets_and_countries_in_russian(who_api, call_tool):
    data = (await call_tool("list_datasets", {"language": "ru"})).structured_content
    assert data["language"] == "ru" and data["source"]["request_url"].endswith("/data_sets?lang=RU")
    hfa = next(d for d in data["data_sets"] if d["code"] == "HFA")
    assert any("а" <= ch <= "я" for ch in hfa["full_name"].lower())
    countries = (await call_tool("list_countries", {"language": "ru"})).structured_content
    names = {c["code"]: c["short_name"] for c in countries["countries"]}
    assert names["KGZ"] == "Кыргызстан" and names["KAZ"] == "Казахстан"
    group = (await call_tool("list_countries", {"group": "CARINFONET", "language": "ru"})).structured_content
    assert "Таджикистан" in {c["short_name"] for c in group["countries"]}
    # English stays the default and keeps its answers.
    english = (await call_tool("list_datasets")).structured_content
    assert "language" not in english and english["source"]["request_url"].endswith("/data_sets")


async def test_russian_search_reads_latin_look_alike_letters(who_api, call_tool):
    """WHO/Europe writes HFA_1 as "Среднегодовая чиcленноcть наcеления" with Latin c, which a plain search missed."""
    for query in ("численность населения", "чиcленноcть наcеления"):
        data = (await call_tool("search_measures", {"query": query, "language": "ru"})).structured_content
        assert data["match_mode"] == "all_words", query
        assert "HFA_1" in [m["code"] for m in data["matches"]], query


async def test_truncated_russian_names_use_the_short_name(who_api, call_tool):
    data = (await call_tool("search_measures", {"query": "бронхит эмфизема", "language": "ru"})).structured_content
    hfa_221 = next(m for m in data["matches"] if m["code"] == "HFA_221")
    assert hfa_221["full_name"].startswith("СКС бронхит") and hfa_221["api_full_name"].startswith("Ронхит")
    assert "lacks its first letter" in hfa_221["name_note"]
    meta = (await call_tool("get_measure_metadata", {"measure_code": "HFA_275", "language": "ru"})).structured_content
    assert meta["language"] == "ru" and "name_note" not in meta  # HFA_275 has an intact full name
    assert any("а" <= ch <= "я" for note in meta["notes"] for ch in note.lower())


async def test_hfa_mdb_names_have_no_russian_version(who_api, call_tool):
    meta = (
        await call_tool("get_measure_metadata", {"measure_code": "HFAMDB_113", "language": "ru"})
    ).structured_content
    assert meta["full_name"].startswith("All causes") and "no Russian version" in meta["language_note"]
    data = (
        await call_tool("search_measures", {"query": "ишемическая болезнь сердца", "language": "ru"})
    ).structured_content
    codes = [m["code"] for m in data["matches"]]
    assert "HFA_107" in codes and "HFAMDB_427" in codes  # the Russian HFA name, and HFA-MDB through the cause name
    assert codes.index("HFA_107") < codes.index("HFAMDB_427")
    assert data["query_resolved"]["searched_as"] == "ischaemic heart disease"
    assert data["query_resolved"]["russian_name"] == "ишемическая болезнь сердца"
    assert "MIT" in data["query_resolved"]["licence"] and "no Russian version" in data["language_note"]


async def test_a_russian_cause_name_finds_hfa_mdb_in_english(who_api, call_tool):
    data = (
        await call_tool("search_measures", {"query": "смертность от инсульта", "data_set": "HFAMDB"})
    ).structured_content
    assert data["match_mode"] == "cause_name" and data["query_resolved"]["searched_as"] == "cerebrovascular diseases"
    assert data["matches"] and all("Cerebrovascular" in m["full_name"] for m in data["matches"])
    refused = await call_tool("search_measures", {"query": "рак желудка и рак печени", "data_set": "HFAMDB"})
    assert refused.is_error and "more than one cause" in refused.content[0].text
    assert "рак желудка" in refused.content[0].text and "рак печени" in refused.content[0].text
    plain = (await call_tool("search_measures", {"query": "численность населения"})).structured_content
    assert "pass language='ru'" in plain["note"]
    wrong = await call_tool("list_datasets", {"language": "de"})
    assert wrong.is_error and "Unknown language 'de'. Use en or ru." in wrong.content[0].text


async def test_a_word_that_only_starts_like_a_cause_name_finds_no_cause(who_api, call_tool):
    """'падение рождаемости' (falling birth rates) put Accidental falls first, and 'ракета' resolved to 'рак'."""
    data = (await call_tool("search_measures", {"query": "падение рождаемости", "language": "ru"})).structured_content
    assert data["match_mode"] != "cause_name" and "query_resolved" not in data
    assert not any("falls" in str(m["full_name"]).lower() for m in data["matches"])
    assert _names.find_cause("ракета") is None
    assert _names.find_cause("падение смертности") is None
    # Inflected forms of a name are still found, and so are falls in a phrase that names them.
    assert _names.find_cause("рака легких")["searched_as"] == "malignant neoplasm trachea bronchus lung"
    assert _names.find_cause("смерти от утопления")["searched_as"] == "accidental drowning"
    assert _names.find_cause("смертность от падений")["searched_as"] == "accidental falls"
    assert _names.find_cause("падение смертности от инсульта")["searched_as"] == "cerebrovascular diseases"
    assert _names.same_word("инсульта", "инсульт") and not _names.same_word("ракета", "рак")


def test_two_causes_are_refused_whatever_the_length_of_their_names():
    """'рак легкого и инсульт' returned lung cancer and dropped stroke, because the two names differ in length."""
    for query, names in (
        ("рак легкого и инсульт", ("рак легкого", "инсульт")),
        ("рак и цирроз печени", ("рак", "цирроз печени")),
        ("рак желудка и рак печени", ("рак желудка", "рак печени")),
    ):
        with pytest.raises(SourceError, match="more than one cause") as refused:
            _names.find_cause(query)
        assert all(repr(name) in str(refused.value) for name in names), query
    # Two names of one cause are no rivals.
    assert _names.find_cause("вич и спид")["searched_as"] == "AIDS/HIV"


def test_cause_names_prefer_the_most_specific_one():
    assert _names.find_cause("рак легкого у мужчин")["searched_as"] == "malignant neoplasm trachea bronchus lung"
    assert _names.find_cause("онкологические заболевания")["searched_as"] == "malignant neoplasms"
    assert _names.find_cause("ДТП")["searched_as"] == "motor vehicle traffic accidents"
    assert _names.find_cause("heart disease") is None


async def test_country_names_in_russian_and_kazakh_for_the_raw_files(kaz_files, call_tool):
    for name, source in (
        ("Казахстан", "Unicode CLDR ru"),
        ("Қазақстан", "Unicode CLDR kk"),
        ("Kaзахстан", "Unicode CLDR ru"),  # with a Latin K and a
        ("Kazakhstan", "English name in the WHO Mortality Database"),
    ):
        data = (await call_tool("get_deaths_by_age", {"country": name, "year": 2019})).structured_content
        assert data["country"]["iso3"] == "KAZ" and data["total"] == 7, name
        assert (
            data["country"]["resolved_from"]["input"] == name and source in data["country"]["resolved_from"]["matched"]
        )
    kirgiziya = (await call_tool("get_deaths_by_age", {"country": "Киргизия", "year": 2019})).structured_content
    assert kirgiziya["country"]["iso3"] == "KGZ"
    code = (await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})).structured_content
    assert "resolved_from" not in code["country"]


async def test_who_europe_russian_names_are_read_from_the_api(kaz_files, who_api, call_tool):
    """Кыргызстан is WHO/Europe's name; CLDR writes Киргизия. Both are accepted."""
    data = (await call_tool("get_deaths_by_age", {"country": "Кыргызстан", "year": 2019})).structured_content
    assert data["country"]["iso3"] == "KGZ" and "WHO/Europe's RU name" in data["country"]["resolved_from"]["matched"]
    assert "/countries?lang=RU" in who_api.requests
    unknown = await call_tool("get_deaths_by_age", {"country": "Атлантида", "year": 2019})
    text = unknown.content[0].text
    assert unknown.is_error and "Unknown country 'Атлантида'" in text
    # The error still says which countries are covered and that numeric codes work, as in 0.1.4.
    assert "of the WHO European Region (for example KAZ), CAN or USA" in text
    assert "the numeric WHO Mortality Database code" in text and "Russian or Kazakh" in text


async def test_country_names_in_the_data_warehouse_tools(who_api_with, call_tool):
    seen = []

    def api(request: httpx.Request) -> httpx.Response | None:
        if not request.url.path.endswith("/measures/HFAMDB_98"):
            return None
        seen.append(request.url.params["filter"])
        fact = {"dimensions": {"COUNTRY": "KAZ", "YEAR": "2019", "SEX": "ALL"}, "value": {"numeric": 12.0}}
        return httpx.Response(200, json={"code": "HFAMDB_98", "full_name": "Invented", "data": [fact]})

    who_api_with(api)
    args = {"measure_code": "HFAMDB_98", "countries": ["Казахстан", "Кыргызстан"], "years": "2019"}
    data = (await call_tool("get_measure_data", args)).structured_content
    assert seen == ["COUNTRY:KAZ,KGZ;YEAR:2019"] and data["filters"]["countries"] == ["KAZ", "KGZ"]
    assert [(r["input"], r["code"]) for r in data["resolved_names"]] == [("Казахстан", "KAZ"), ("Кыргызстан", "KGZ")]
    compare_args = {"measure_code": "HFAMDB_98", "countries": ["Казахстан"], "year": 2019}
    compared = (await call_tool("compare_countries", compare_args)).structured_content
    assert compared["resolved_names"][0]["code"] == "KAZ"


def test_a_name_of_two_countries_is_never_guessed():
    table = {"македония": {"MKD": "invented", "GRC": "invented"}}
    with pytest.raises(SourceError, match="fits more than one country: GRC"):
        _names.resolve_name("Македония", [table])
    assert _names.resolve_name("Нарния", [table]) is None


def test_every_alias_list_names_its_source_and_licence():
    assert "Unicode License V3" in _names.cldr_source()["licence"] and "CLDR 49" in _names.cldr_source()["source"]
    assert "COPYRIGHT AND PERMISSION NOTICE" in _names._data(_names.CLDR_FILE)["licence_text"]
    assert _names.cause_source()["licence"].startswith("MIT")
