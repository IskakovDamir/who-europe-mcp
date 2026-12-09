async def test_list_datasets(who_api, call_tool):
    result = await call_tool("list_datasets")
    assert not result.is_error
    data = result.structured_content
    assert data["count"] == 22
    codes = {d["code"] for d in data["data_sets"]}
    assert {"HFA", "HFAMDB"} <= codes
    source = data["source"]
    assert source["api_version"] == "5.0.0.75"
    assert source["citation"].startswith("WHO Regional Office for Europe.")
    assert "CC BY-NC-SA 3.0 IGO" in source["licence"]
    assert source["retrieved_at"].endswith("Z")


async def test_search_folds_spelling_and_ranks_counts_first(who_api, call_tool):
    result = await call_tool("search_measures", {"query": "ischemic heart disease deaths", "data_set": "hfamdb"})
    data = result.structured_content
    assert data["match_mode"] == "all_words"
    assert data["matches"][0]["short_name"] == "Deaths(#), Ischaemic heart disease"
    assert data["source"]["dataset"] == "European mortality database (MDB)"
    assert data["source"]["data_updated_on"]


async def test_search_by_exact_code(who_api, call_tool):
    data = (await call_tool("search_measures", {"query": "HFAMDB_98"})).structured_content
    assert data["match_mode"] == "code"
    assert [m["code"] for m in data["matches"]] == ["HFAMDB_98"]


async def test_search_partial_match_is_labelled(who_api, call_tool):
    data = (await call_tool("search_measures", {"query": "heart transplant waiting"})).structured_content
    assert data["match_mode"] == "some_words"
    assert data["total_matches"] > 0
    assert "No measure matched every word" in data["note"]


async def test_search_limit_and_total(who_api, call_tool):
    data = (await call_tool("search_measures", {"query": "heart", "limit": 3})).structured_content
    assert data["returned"] == 3
    assert data["total_matches"] > 3


async def test_search_unknown_data_set_lists_known_codes(who_api, call_tool):
    result = await call_tool("search_measures", {"query": "deaths", "data_set": "NOPE"})
    assert result.is_error
    text = result.content[0].text
    assert "'NOPE' does not exist" in text
    assert "HFAMDB" in text


async def test_search_empty_query_is_an_error(who_api, call_tool):
    result = await call_tool("search_measures", {"query": "  "})
    assert result.is_error


async def test_measure_metadata(who_api, call_tool):
    data = (await call_tool("get_measure_metadata", {"measure_code": "HFAMDB_113"})).structured_content
    assert data["code"] == "HFAMDB_113"
    assert data["unit"]
    assert any("under-registration" in note for note in data["notes"])
    assert "<br" not in " ".join(data["notes"])
    assert "KAZ" in data["dimensions"]["COUNTRY"]["values"]
    assert "AND" not in data["dimensions"]["COUNTRY"]["values"]  # recorded as having no data for this measure
    assert len(data["dimensions"]["COUNTRY"]["values"]) > 40
    assert {v["code"] for v in data["dimensions"]["SEX"]["values"]} == {"MALE", "FEMALE", "ALL"}
    # The API gives the years as two bounds without values; the answer used to hold an empty list here.
    years = data["dimensions"]["YEAR"]
    assert (years["lower_bound"], years["upper_bound"]) == (1968, 2024)
    assert "A single country may hold fewer" in years["note"] and "values" not in years
    assert data["data_sets"][0]["code"] == "HFAMDB"


async def test_unknown_measure_is_explained(who_api, call_tool):
    result = await call_tool("get_measure_metadata", {"measure_code": "HFAMDB_XYZ"})
    assert result.is_error
    assert "search_measures" in result.content[0].text


async def test_list_countries_and_groups(who_api, call_tool):
    data = (await call_tool("list_countries")).structured_content
    assert {"KAZ", "KGZ", "TJK", "TKM", "UZB"} <= {c["code"] for c in data["countries"]}
    assert "CARINFONET" in {g["code"] for g in data["country_groups"]}


async def test_list_group_members(who_api, call_tool):
    data = (await call_tool("list_countries", {"group": "carinfonet"})).structured_content
    assert [c["code"] for c in data["countries"]] == ["KAZ", "KGZ", "TJK", "TKM", "UZB"]


async def test_unknown_group_suggests_close_code(who_api, call_tool):
    result = await call_tool("list_countries", {"group": "CARINFONT"})
    assert result.is_error
    assert "Did you mean CARINFONET" in result.content[0].text
