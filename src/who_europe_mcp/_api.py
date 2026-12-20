"""Client for the WHO/Europe Data Warehouse API, version 5."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from who_europe_mcp import _cache
from who_europe_mcp._http import HttpClient, NotFoundError, SourceError
from who_europe_mcp._source import iso_time, utc_now

BASE_URL = "https://dw.euro.who.int/api/v5"
DAY = 24 * 3600
LANGUAGES = ("en", "ru")


def lang_params(lang: str = "en") -> dict[str, str]:
    """Query parameters for a language: English is the API's default, Russian is asked for with lang=RU."""
    return {"lang": "RU"} if lang == "ru" else {}


def lang_key(key: str, lang: str = "en") -> str:
    """Cache key of a catalogue answer in a language; English keeps the keys of earlier versions."""
    return f"{key}_RU" if lang == "ru" else key


class WhoEuropeApi:
    """Thin, cached access to the endpoints the tools need.

    Catalogue endpoints (data sets, measure lists, countries) are cached on disk; measure data is always fetched live.
    The client remembers when each catalogue answer left WHO, so a tool can report that time as ``retrieved_at``.
    """

    def __init__(self, http: HttpClient | None = None, base_url: str = BASE_URL) -> None:
        self.http = http or HttpClient()
        self.base_url = base_url.rstrip("/")
        self._version: str | None = None
        self._retrieved: dict[str, str] = {}

    def retrieved_at(self, *keys: str) -> str:
        """When the oldest of the catalogue answers ``keys`` was fetched from WHO; now for answers not cached."""
        return min((self._retrieved[key] for key in keys if key in self._retrieved), default=utc_now())

    def url(self, path: str, params: dict[str, str] | None = None) -> str:
        """Return the full URL for ``path`` and ``params`` as it is requested."""
        query = f"?{urlencode(params)}" if params else ""
        return f"{self.base_url}{path}{query}"

    async def get(self, path: str, params: dict[str, str] | None = None) -> Any:
        """GET a path below the API base URL and decode the JSON answer."""
        return await self.http.get_json(f"{self.base_url}{path}", params=params)

    async def version(self) -> str | None:
        """Return the API version string, for example "5.0.0.75", or None if the endpoint fails."""
        if self._version is None:
            try:
                answer = await self.get("/version")
            except SourceError:
                return None
            self._version = str(answer.get("version")) if isinstance(answer, dict) else None
        return self._version

    async def _cached(
        self, key: str, path: str, *, max_age: float | None = DAY, stamp: str | None = None, lang: str = "en"
    ) -> Any:
        key = lang_key(key, lang)
        entry = _cache.get_entry(key, max_age=max_age, stamp=stamp)
        if entry is not None:
            value, stored_at = entry
            self._retrieved[key] = iso_time(stored_at)
            return value
        value = await self.get(path, lang_params(lang) or None)
        self._retrieved[key] = utc_now()
        _cache.put(key, value, stamp=stamp)
        return value

    async def data_sets(self, lang: str = "en") -> list[dict[str, Any]]:
        """All data sets with their update stamps."""
        return await self._cached("data_sets", "/data_sets", lang=lang)

    async def data_set(self, code: str, lang: str = "en") -> dict[str, Any]:
        """One data set with its measure list, refreshed whenever the data set's ``updated_on`` changes."""
        code = code.upper()
        known = {d["code"]: d for d in await self.data_sets(lang)}
        if code not in known:
            raise NotFoundError(
                f"Data set {code!r} does not exist. Known data sets: {', '.join(sorted(known))}. "
                "Use list_datasets to see their names."
            )
        return await self._cached(
            f"data_set_{code}", f"/data_sets/{code}", max_age=7 * DAY, stamp=known[code].get("updated_on"), lang=lang
        )

    async def all_measures(self, lang: str = "en") -> list[dict[str, Any]]:
        """Every measure in the warehouse (about 2,700), without data set membership."""
        return await self._cached("measures_all", "/measures", lang=lang)

    async def countries(self, lang: str = "en") -> list[dict[str, Any]]:
        """All countries known to the warehouse."""
        return await self._cached("countries", "/countries", max_age=7 * DAY, lang=lang)

    async def country_groups(self, lang: str = "en") -> list[dict[str, Any]]:
        """All country groups (WHO European Region, EU, CIS, CARINFONET and others)."""
        return await self._cached("country_groups", "/country_groups", max_age=7 * DAY, lang=lang)

    async def country_group(self, code: str, lang: str = "en") -> dict[str, Any]:
        """One country group with its member countries."""
        code = code.upper()
        return await self._cached(f"country_group_{code}", f"/country_groups/{code}", max_age=7 * DAY, lang=lang)

    async def measure(
        self, code: str, *, output: str, filter_: str | None = None, lang: str = "en"
    ) -> tuple[dict[str, Any], str]:
        """Fetch one measure with the given ``output`` parts and optional ``filter``; return the answer and its URL."""
        code = code.strip().upper()
        unknown = NotFoundError(
            f"Measure {code!r} was not found in the WHO/Europe Data Warehouse. "
            "Use search_measures to find the right code (codes look like HFAMDB_98 or HFA_43)."
        )
        if not code:
            raise unknown
        params = {"output": output}
        if filter_:
            params["filter"] = filter_
        params |= lang_params(lang)
        path = f"/measures/{code}"
        try:
            answer = await self.get(path, params)
        except NotFoundError as exc:
            raise unknown from exc
        except SourceError as exc:
            # With a filter, the API answers an unknown measure code with HTTP 400 and a message about the first
            # attribute of the filter ("invalid attribute in filter string: COUNTRY"), which blames the wrong thing.
            if exc.status_code != 400:
                raise
            try:
                known = {str(m.get("code", "")).upper() for m in await self.all_measures()}
            except SourceError:
                raise exc from None
            if code not in known:
                raise unknown from exc
            raise SourceError(
                f"{exc} The measure {code} exists, so the filter is what the API refused. get_measure_metadata "
                "lists the dimensions of a measure and the codes they take."
            ) from exc
        return answer, self.url(path, params)


_api: WhoEuropeApi | None = None


def get_api() -> WhoEuropeApi:
    """Return the shared API client."""
    global _api
    if _api is None:
        _api = WhoEuropeApi()
    return _api


def use_api(api: WhoEuropeApi | None) -> None:
    """Replace the shared API client (used by tests); None resets it."""
    global _api
    _api = api
