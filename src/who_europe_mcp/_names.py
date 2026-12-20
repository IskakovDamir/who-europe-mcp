"""Russian and Kazakh names: normalisation, country names and Russian cause names.

Two kinds of alias lists are used, each with its source and licence in the repository:

- ``data/country_names_cldr.json``: Russian and Kazakh country names from Unicode CLDR (Unicode License V3);
- ``data/cause_names_ru.json``: common Russian cause names with English search words (compiled for this package).

WHO/Europe's own Russian country names (for example Кыргызстан, Российская Федерация) are read from the Data
Warehouse API with ``lang=RU`` when a name is not found in the shipped lists, and are not shipped.
"""

from __future__ import annotations

import difflib
import json
import re
from functools import cache
from importlib import resources
from typing import Any

from who_europe_mcp._http import SourceError

# Latin letters that look like Cyrillic ones. WHO/Europe's Russian labels hold such letters inside Cyrillic words
# ("чиcленноcть" with a Latin c), so a plain search in Russian would miss those labels.
_LOOKALIKES = str.maketrans("ABCEHKMOPTXYaceopxyk", "АВСЕНКМОРТХУасеорхук")
_CYRILLIC = re.compile(r"[\u0400-\u04ff]")
_WORD = re.compile(r"[^\W_]+(?:-[^\W_]+)*")
# Endings of Russian nouns and adjectives, longest first, so that "болезни" and "болезнь" share the stem "болезн".
_ENDINGS = sorted(
    "а я ы и у ю е о ь й ой ей ом ем ов ев ах ях ям ям ями ами ого его ому ему ая яя ое ее ые ие ых их ым им ую юю".split(),
    key=len,
    reverse=True,
)
CLDR_FILE = "data/country_names_cldr.json"
CAUSES_FILE = "data/cause_names_ru.json"


def fix_lookalikes(text: str) -> str:
    """Replace Latin look-alike letters inside words that also hold Cyrillic letters."""
    return _WORD.sub(lambda m: m.group(0).translate(_LOOKALIKES) if _CYRILLIC.search(m.group(0)) else m.group(0), text)


def has_cyrillic(text: str) -> bool:
    """Whether ``text`` holds a Cyrillic letter."""
    return bool(_CYRILLIC.search(text))


def normalise(text: str) -> str:
    """Lower case, ё as е, look-alike letters fixed, punctuation dropped and spaces collapsed."""
    text = fix_lookalikes(text).casefold().replace("ё", "е")
    return " ".join(_WORD.findall(text))


def stem(word: str) -> str:
    """A light stem of a Russian word: one ending removed, keeping at least four letters."""
    if not has_cyrillic(word):
        return word
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def word_matches(query_word: str, text_word: str) -> bool:
    """Whether a text word matches a query word: same word, or a word that starts with the query word's stem."""
    if text_word == query_word:
        return True
    root = stem(query_word)
    return len(root) >= 3 and text_word.startswith(root)


@cache
def _data(name: str) -> dict[str, Any]:
    return json.loads(resources.files("who_europe_mcp").joinpath(name).read_text(encoding="utf-8"))


def cldr_source() -> dict[str, str]:
    """Source and licence of the shipped country names."""
    data = _data(CLDR_FILE)
    return {"source": data["source"], "licence": data["licence"]}


def shipped_country_names(english: dict[str, str]) -> dict[str, dict[str, str]]:
    """Normalised name -> {ISO3: where the name comes from}, from CLDR (ru, kk) and the English names in ``english``."""
    found: dict[str, dict[str, str]] = {}
    source = _data(CLDR_FILE)["source"]
    for iso3, langs in _data(CLDR_FILE)["names"].items():
        for lang, names in langs.items():
            for name in names:
                found.setdefault(normalise(name), {})[iso3] = f"{name!r}, Unicode CLDR {lang} ({source.split(',')[0]})"
    for iso3, name in english.items():
        found.setdefault(normalise(name), {})[iso3] = f"{name!r}, the English name in the WHO Mortality Database files"
    return found


def who_europe_names(countries: list[dict[str, Any]], lang: str) -> dict[str, dict[str, str]]:
    """Normalised name -> {ISO3: where the name comes from}, from a WHO/Europe ``/countries`` answer."""
    found: dict[str, dict[str, str]] = {}
    for country in countries:
        code = country.get("code")
        if not code:
            continue
        for key in ("short_name", "full_name"):
            name = country.get(key)
            if name:
                label = f"{name!r}, WHO/Europe's {lang} name in the Data Warehouse (/countries?lang={lang})"
                found.setdefault(normalise(name), {})[code] = label
    return found


def resolve_name(text: str, tables: list[dict[str, dict[str, str]]]) -> dict[str, str] | None:
    """Resolve a country name with the first table that knows it; None when no table does.

    A name that one table gives to two countries is refused with both, since choosing one would be a guess.
    """
    key = normalise(text)
    for table in tables:
        codes = table.get(key)
        if not codes:
            continue
        if len(codes) > 1:
            listed = "; ".join(f"{code} ({where})" for code, where in sorted(codes.items()))
            raise SourceError(
                f"The name {text!r} fits more than one country: {listed}. Give the ISO3 code of the one you mean."
            )
        code, where = next(iter(codes.items()))
        return {"input": text, "code": code, "matched": where}
    return None


def unknown_name(text: str, tables: list[dict[str, dict[str, str]]]) -> SourceError:
    """The error for a name that no table knows, with close names as suggestions only."""
    names = sorted({name for table in tables for name in table})
    close = difflib.get_close_matches(normalise(text), names, n=3, cutoff=0.75)
    hint = ""
    if close:
        options = [f"{name} ({', '.join(sorted({c for t in tables for c in t.get(name, {})}))})" for name in close]
        hint = f" Close names: {'; '.join(options)}."
    return SourceError(
        f"Unknown country {text!r}. Use an ISO3 code (for example KAZ), or a country name in English, Russian or "
        f"Kazakh as WHO/Europe or Unicode CLDR writes it.{hint}"
    )


def cause_source() -> dict[str, str]:
    """Source and licence of the Russian cause names."""
    data = _data(CAUSES_FILE)
    return {"source": data["source"], "licence": data["licence"]}


def find_cause(query: str) -> dict[str, Any] | None:
    """The Russian cause name in ``query`` with its English search words, or None.

    The most specific name wins ("рак легкого" over "рак"). Two different names of the same length are refused
    with both, so that the server never picks one of two candidates.
    """
    query_words = normalise(query).split()
    if not query_words or not has_cyrillic(query):
        return None
    hits: list[tuple[int, str, str]] = []
    for entry in _data(CAUSES_FILE)["causes"]:
        for name in entry["ru"]:
            words = normalise(name).split()
            if all(any(word_matches(w, q) or word_matches(q, w) for q in query_words) for w in words):
                hits.append((len(words), name, entry["search"]))
    if not hits:
        return None
    longest = max(length for length, _, _ in hits)
    # Shorter names inside a longer one ("рак" inside "рак печени") give way to it; equal lengths are rivals.
    best = {search: name for length, name, search in hits if length == longest}
    if len(best) > 1:
        listed = "; ".join(f"{name!r} ({search})" for search, name in sorted(best.items()))
        raise SourceError(
            f"The query {query!r} holds Russian names of more than one cause: {listed}. Ask for one cause at a time, "
            "or give the English words."
        )
    search, name = next(iter(best.items()))
    return {"input": query, "russian_name": name, "searched_as": search, **cause_source()}
